from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest

from adapters import cli, ingestion
from adapters.archive import write_zips
from logondigest.exceptions import AuditError, IngestionError

OK = (200, b"")
START = (201, b'{"data":{"id":7}}')
FINISHED = (200, b'{"data":[{"id":7,"status":2,"status_message":"Completed"}]}')


@pytest.mark.parametrize(
    "record",
    [
        {"status": 3},
        {"status": 5},
        {"status": 8},
        {"status": -1},
        {"status": 4},
        {"status": 3, "status_message": "Complete"},
        {"status": 2, "failed_files": 1},
        {"status": 2, "status_message": "Partially Completed"},
        {"status": 999},
        {},
    ],
)
def test_cannot_treat_incomplete_jobs_as_success(record):
    with pytest.raises(IngestionError):
        ingestion.completed(record)


@pytest.mark.parametrize(
    "record", [{"status": 2}, {"status_message": "Complete"}, {"status": "done"}]
)
def test_terminal_success_is_explicit(record):
    assert ingestion.completed(record)


@pytest.mark.parametrize(
    "responses",
    [
        [(400, b"private")],
        [OK, (403, b"private")],
        [OK, OK],
        [OK, (201, b'{"data":{}}')],
        [OK, START, (0, b"private")],
        [OK, START, OK, (500, b"private")],
        [OK, START, OK, OK, (401, b"private")],
        [OK, START, OK, OK, (200, b'{"data":[{"id":7,"status":3}]}')],
        [OK, START, OK, OK, (200, b'{"data":[{"id":7,"status":8}]}')],
        [OK, START, OK, OK, (200, b'{"data":{}}')],
        [OK, START, OK, OK] + [(200, b'{"data":[{"id":7,"status":1}]}')] * 10,
        [OK, START, OK, OK] + [(200, b'{"data":[{"id":8,"status":2}]}')] * 10,
        [OK, START, OK, OK, FINISHED],
    ],
)
def test_cli_exit_code_and_redaction(tmp_path, monkeypatch, capsys, responses):
    output = tmp_path / "synthetic.json"
    target = {
        "domain": "fiction",
        "objs": [],
        "ldif": "",
        "attrmap": {},
        "rightsmap": {},
        "gpo": [],
    }
    monkeypatch.setattr(cli, "_collect_target", Mock(return_value=target))
    monkeypatch.setattr(ingestion.time, "sleep", Mock())
    send = Mock(side_effect=responses)
    monkeypatch.setattr(ingestion, "http", send)
    code = cli.main(
        [
            "--dc",
            "directory.invalid",
            "-u",
            "fiction",
            "--out",
            str(output),
            "--bloodhound",
            "https://api.invalid",
            "--bh-token",
            "token-private",
        ]
    )
    success = responses[-1] == FINISHED
    captured = capsys.readouterr()
    assert code == (0 if success else 1)
    assert ("Ingestion complete" in captured.out) == success
    assert "private" not in captured.err + captured.out
    assert output.exists()
    assert send.call_count == len(responses)


def test_api_secret_redaction_and_schema_failure(tmp_path):
    with patch.object(ingestion, "http", return_value=(200, b'{"data":{"secret":"oops"}}')):
        with pytest.raises(IngestionError) as failure:
            ingestion.bh_login("https://example.invalid", "test", "oops")
        assert "oops" not in str(failure.value)
    with pytest.raises(IngestionError):
        ingestion.bh_install_schema("https://example.invalid", "test", tmp_path / "missing")


def test_local_zip_exports_are_exclusive(tmp_path):
    schema = tmp_path / "s.json"
    schema.write_text("{}")
    write_zips(tmp_path / "data.json", "[]", schema)
    with ZipFile(tmp_path / "data.zip") as archive:
        assert archive.read("data.json") == b"[]"
    with ZipFile(tmp_path / "data-extension.zip") as archive:
        assert archive.read("schema.json") == b"{}"
    with pytest.raises(AuditError):
        write_zips(tmp_path / "data.json", "[]", schema)
