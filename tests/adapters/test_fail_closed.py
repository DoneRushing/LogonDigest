from unittest.mock import Mock, patch

import pytest

from adapters import cli, ingestion, legacy, transport
from logondigest.exceptions import IngestionError
from logondigest.models import Reason
from logondigest.validation import load_report


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--dc", ",,", "-u", "test"],
        ["--dc", "ldap://directory.invalid", "-u", "test"],
        ["--dc", "directory.invalid", "-u", "test", "--bloodhound", "http://example.invalid"],
        ["--dc", "directory.invalid", "-u", "test", "--bloodhound", "https://example.invalid"],
        ["--dc", "directory.invalid", "-u", "test", "--ldif", r"\\example.invalid\data\private"],
    ],
)
def test_bad_options_stop_before_io(argv):
    with patch.object(cli, "_collect_target") as collect:
        assert cli.main(argv) == 1
        collect.assert_not_called()


@pytest.mark.parametrize("failure", [OSError("private"), ImportError("private")])
def test_failures_hide_server_details_and_close_sessions(failure, capsys):
    with (
        patch.object(legacy, "ldap_bind") as bind,
        patch.object(legacy, "discover_contexts", side_effect=failure),
    ):
        assert cli.main(["--domain", "fixture", "--dc", "directory.invalid", "-u", "test"]) == 1
        bind.return_value.unbind.assert_called_once()
        captured = capsys.readouterr()
        assert "private" not in captured.err + captured.out


def test_directory_and_web_transport_fail_closed():
    with patch("ldap3.Server", return_value=Mock(ssl=False, port=389)), pytest.raises(ValueError):
        transport.directory_server("directory.invalid")
    with patch("urllib.request.build_opener") as build:
        response = build.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b"fixture"
        response.status = 200
        assert transport.http("https://example.invalid") == (200, b"fixture")
    with patch.object(legacy, "discover_domain", return_value=None):
        assert cli.main(["--dc", "directory.invalid", "-u", "test"]) == 1


def test_sidecar_has_no_identifiers(tmp_path):
    out, ldif, audit = (tmp_path / name for name in ("data.json", "private.ldif", "audit.json"))
    row = {
        "sid": "private-id",
        "sam": "private-name",
        "paths": {"profilePath": r"\\private\profile"},
    }
    fixture = {
        "objs": [row],
        "domain": "private.example",
        "gpo": [],
        "ldif": "private",
        "attrmap": {},
        "rightsmap": {},
    }
    with patch.object(cli, "_collect_target", return_value=fixture):
        assert (
            cli.main(
                [
                    "--dc",
                    "directory.invalid",
                    "-u",
                    "demo",
                    "--out",
                    str(out),
                    "--no-acl",
                    "--audit",
                    str(audit),
                    "--ldif",
                    str(ldif),
                    "--zip",
                ]
            )
            == 0
        )
    assert ldif.read_text() == "private"
    assert (tmp_path / "data.zip").is_file()
    assert "private" not in audit.read_text()
    assert [item.reason for item in load_report(audit).items] == [Reason.SKIPPED, Reason.MISSING]


def test_ambiguous_jobs_are_refused():
    with (
        patch.object(ingestion.time, "sleep"),
        patch.object(
            ingestion,
            "http",
            side_effect=[
                (200, b'{"data":{"id":1}}'),
                (200, b""),
                (200, b""),
                (200, b'{"data":[{"id":1,"status":2},{"id":1,"status":8}]}'),
            ],
        ),
        pytest.raises(IngestionError, match="Ambiguous"),
    ):
        ingestion.bh_upload("https://example.invalid", "test", "report.json", b"{}")


def test_bad_filename_stops_before_request():
    with patch.object(ingestion, "http") as http, pytest.raises(IngestionError):
        ingestion.bh_upload("https://example.invalid", "test", "bad\nname", b"")
    http.assert_not_called()


def test_valid_token_not_echoed(capsys):
    with patch.object(
        ingestion, "http", return_value=(200, b'{"data":{"session_token":"fixture"}}')
    ):
        assert ingestion.bh_login("https://example.invalid", "demo", "") == "fixture"
    captured = capsys.readouterr()
    assert not (captured.err or captured.out)
