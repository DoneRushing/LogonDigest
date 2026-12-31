"""Defensive checks on ambiguous records and the private local identity store."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from adapters import cli, graph, identity
from adapters.identity import identity_path as default_path
from logondigest.cli import main
from logondigest.comparison import summarize
from logondigest.exceptions import AuditError
from logondigest.models import Reason
from logondigest.validation import load_report


def review(rows):
    with patch.object(graph, "parse_dacl", return_value=[]):
        _, report = graph.build_payload(
            rows, "fixture", {}, {}, {}, paths=False, identity_key=b"fiction"
        )
    return report


@pytest.mark.parametrize(
    "other",
    [
        {"sid": None},
        {"sid": "  "},
        {"sid": "distinct"},
        {"domain": "unrelated"},
        {"dn": "second name"},
    ],
)
def test_ambiguous_names_or_identifiers_are_not_duplicates(other):
    first = {"sid": "A", "dn": "Démo", "domain": "fiction", "sd": b"sample"}
    second = {**first, "dn": " DE\u0301MO ", **other}
    good = {"sid": "unambiguous", "sd": b"complete"}
    missing = {"sid": "unknown"}
    records = [first, first, second, good, good, missing]
    for rows in (records, records[::-1]):
        report = review(rows)
        assert report.ambiguous_records == 3
        assert report.duplicates == 1
        assert set(report.items) == set(review([good, missing]).items)
        assert summarize(report).coverage == "50.0%"
        data = json.dumps(report.as_dict())
        assert all(word not in data for word in ("unrelated", "fiction", "distinct", "unambiguous"))


def test_unknown_does_not_upgrade_a_record_and_conflicts_propagate():
    assert review([{"dn": "a", "sid": "  ", "sd": b"sample"}]).items[0].reason is Reason.PARTIAL
    with pytest.raises(AuditError):
        review([{"sid": "  ", "dn": " "}])
    unnamed = review([{"dn": "Repeated"}, {"dn": " repeated "}])
    assert not unnamed.items and unnamed.ambiguous_records == 2 and unnamed.duplicates == 0
    known = {"dn": "name", "sid": "same", "sd": b"sample"}
    equivalent = review([known, {**known, "sid": " SAME ", "dn": " Name "}])
    assert len(equivalent.items) == equivalent.duplicates == 1
    assert equivalent.ambiguous_records == 0
    assert summarize(equivalent).coverage == "100.0%"
    rows = [
        known,
        {"dn": "name"},
        {"dn": "another", "sid": "same"},
        {"dn": "another", "sid": "different"},
    ]
    for order in (rows, rows[::-1]):
        report = review(order)
        assert not report.items and report.ambiguous_records == 4
        assert summarize(report).coverage == "N/A" and report.duplicates == 0


def test_ambiguous_records_survive_local_roundtrip(tmp_path, capsys):
    path = tmp_path / "audit.json"
    page = tmp_path / "sample.html"
    result = {
        "domain": "fixture",
        "objs": [{"sid": "first", "dn": "same"}, {"dn": "same"}],
        "ldif": "",
        "gpo": [],
        "attrmap": {},
        "rightsmap": {},
    }
    with patch.object(cli, "_collect_target", return_value=result):
        assert (
            cli.main(
                [
                    "--dc",
                    "directory.invalid",
                    "--user",
                    "fixture",
                    "--mode",
                    "objects",
                    "--audit",
                    str(path),
                ]
            )
            == 0
        )
    assert "2 records excluded" in capsys.readouterr().out
    assert load_report(path).ambiguous_records == 2
    assert main(["report", str(path), "--html", str(page)]) == 0
    assert "2 records excluded" in capsys.readouterr().out
    assert "2 records excluded" in page.read_text()
    assert "fixture" not in path.read_text()


def test_default_location_uses_account_home(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert default_path() == tmp_path / ".local" / "state" / "logondigest" / "identity.key"


def test_reject_directory_in_place_of_identity_key():
    path = identity.identity_path()
    path.mkdir(mode=0o700, parents=True)
    with pytest.raises(AuditError, match="Invalid identity store"):
        identity.load_identity_key()
    assert path.is_dir()


def test_non_posix_still_validates_length(monkeypatch):
    # Substitute only this module's OS boundary. pathlib must keep its native flavour.
    monkeypatch.setattr(identity, "os", SimpleNamespace(name="nt", fstat=identity.os.fstat))
    first = identity.load_identity_key()
    assert len(first) == 32 and identity.load_identity_key() == first
    identity.identity_path().write_bytes(first + b"x")
    with pytest.raises(AuditError, match="Invalid identity key"):
        identity.load_identity_key()


def test_source_reference_is_order_independent_and_private(tmp_path):
    def generate(name, domains):
        path = tmp_path / name
        sources = [
            {"domain": domain, "objs": [], "ldif": "", "attrmap": {}, "rightsmap": {}, "gpo": []}
            for domain in domains
        ]
        with patch.object(cli, "_collect_target", side_effect=sources):
            assert (
                cli.main(
                    [
                        "--dc",
                        ",".join(f"replica{i}.invalid" for i in range(len(domains))),
                        "--user",
                        "fixture",
                        "--no-acl",
                        "--audit",
                        str(path),
                    ]
                )
                == 0
            )
        assert "replica" not in path.read_text() and "invalid" not in path.read_text()
        context = load_report(path).context
        assert context.mode == "all" and not context.file_acls and not context.policies
        return context.source_id

    original = generate("a", ["first.invalid", "second.invalid"])
    assert generate("b", ["SECOND.invalid", "first.invalid", "first.invalid"]) == original
    assert generate("c", ["first.invalid"]) != original
