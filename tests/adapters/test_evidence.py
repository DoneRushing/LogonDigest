import json
from unittest.mock import Mock

import pytest

from adapters import graph
from adapters.cli import SCHEMA_PATH
from logondigest.models import Reason

ALLOW = ("fiction", True, 2, "", False)
DENY = ("fiction", False, 2, "", False)


@pytest.mark.parametrize(
    ("response", "permission", "confidence", "count"),
    [
        ((None, "sensitive details"), "unknown", "indeterminate", None),
        (([], None), "absent", "confirmed", 0),
        (([DENY], None), "absent", "confirmed", 0),
        (([ALLOW, ALLOW], None), "present", "potential", 1),
        (([ALLOW, DENY], None), "unknown", "indeterminate", None),
        (([ALLOW], "incomplete"), "unknown", "indeterminate", None),
    ],
)
def test_evidence_does_not_overclaim(monkeypatch, response, permission, confidence, count):
    monkeypatch.setattr(graph, "SmbPool", Mock())
    monkeypatch.setattr(graph, "read_file_aces", Mock(return_value=response))
    rows = [{"sid": "synthetic", "paths": {"homeDirectory": r"\\example.invalid\test"}}]
    payload, report = graph.build_payload(rows, "demo", {}, {}, {}, objects=False)
    assert len(report.items) == 1
    assert report.items[0].permission.value == permission
    assert report.items[0].confidence.value == confidence
    props = payload["graph"]["nodes"][0]["properties"]
    assert props["permission"] == permission
    assert props["confidence"] == confidence
    assert props.get("observed_allow_count") == count
    assert "sensitive details" not in json.dumps(payload)
    assert "example.invalid" not in json.dumps(report.as_dict())
    edges = payload["graph"]["edges"]
    assert len(edges) == 1 + (count or 0)
    assert edges[0]["properties"]["confidence"] == "confirmed"
    if count:
        assert edges[-1]["properties"]["confidence"] == "potential"


def test_skipped_and_local_are_unknown():
    rows = [
        {
            "sid": "synthetic",
            "paths": {"profilePath": r"C:\local", "homeDirectory": r"\\demo.invalid\share"},
        }
    ]
    _, report = graph.build_payload(rows, "demo", {}, {}, {}, objects=False, read_acls=False)
    assert {row.reason for row in report.items} == {Reason.LOCAL, Reason.SKIPPED}


def test_missing_invalid_and_empty_are_separate(monkeypatch):
    entries = [{"sid": "x"}, {"sid": "y", "sd": b"invalid"}, {"sid": "z", "sd": b"mocked"}]
    monkeypatch.setattr(graph, "parse_dacl", Mock(side_effect=[ValueError(), []]))
    payload, report = graph.build_payload(entries, "demo", {}, {}, {}, paths=False)
    assert [i.reason for i in report.items] == [Reason.MISSING, Reason.PARSE_ERROR, Reason.NO_MATCH]
    assert not payload["graph"]["edges"]


def test_schema_does_not_assert_effective_control():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    relationships = schema["relationship_kinds"]
    assert len(relationships) == 5
    assert all(not rel["is_traversable"] for rel in relationships)
    assert all("abuse" not in rel["info"] for rel in relationships)


def test_missing_parser_cannot_be_reported_as_a_success(monkeypatch):
    monkeypatch.setattr(graph, "parse_dacl", Mock(side_effect=ImportError()))
    with pytest.raises(ImportError):
        graph.build_payload(
            [{"sid": "sample", "sd": b"fixture"}], "fiction", {}, {}, {}, paths=False
        )


def test_synthetic_annotation_labels_never_assert_effective_access(monkeypatch):
    # The input is a fake parser result. Distinguish declared annotations from
    # ignored entries, preserving the original inheritance and no raw identifiers.
    records = [
        ("a", True, graph.ADS_WRITE_PROP, "field", True),
        ("b", True, graph.ADS_CONTROL_ACCESS, "operation", False),
        ("c", True, graph.ADS_WRITE_PROP, "", False),
        ("d", False, 0, "", False),
        ("e", True, 0, "field", False),
        ("f", True, 0, "operation", False),
        ("g", True, 0, "unknown", False),
        ("h", True, 0, "", False),
    ]
    monkeypatch.setattr(graph, "parse_dacl", Mock(return_value=records))
    payload, report = graph.build_payload(
        [{"sid": "fixture", "sd": b"synthetic"}],
        "fiction",
        {},
        {"field": "label"},
        {"operation": "example"},
        paths=False,
    )
    annotations = [e["properties"] for e in payload["graph"]["edges"]]
    assert len(annotations) == 3
    assert all(
        a["confidence"] == "potential" and a["evidence"] == "allow_entry" for a in annotations
    )
    assert [a["inherited"] for a in annotations] == [True, False, False]
    assert report.items[0].reason is Reason.ALLOW
    assert "fixture" not in json.dumps(report.as_dict())


def test_duplicate_declarations_do_not_duplicate_reviews(monkeypatch):
    fake_pool = Mock()
    monkeypatch.setattr(graph, "SmbPool", Mock(return_value=fake_pool))
    read = Mock(return_value=(None, "unreadable"))
    monkeypatch.setattr(graph, "read_file_aces", read)
    declaration = {"unc": "local fixture", "gpo_name": "demo", "gpo_guid": "example"}
    result, report = graph.build_payload(
        [{"dn": "no path"}],
        "fiction",
        {},
        {},
        {},
        objects=False,
        gpo_scripts=[declaration, declaration, {"unc": "local fixture"}],
    )
    fake_pool.close.assert_called_once()
    read.assert_called_once()
    assert len(result["graph"]["nodes"]) == len(result["graph"]["edges"]) == len(report.items) == 1
    assert report.items[0].reason is Reason.UNREADABLE
