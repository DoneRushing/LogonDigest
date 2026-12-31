import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from logondigest import validation
from logondigest.comparison import Counts
from logondigest.demo import demo
from logondigest.exceptions import InvalidReport
from logondigest.models import AuditContext, Collection, Observation, Reason, Report, Subject
from logondigest.reporting.html import render
from logondigest.validation import encode_report, load_report


@pytest.fixture(scope="module")
def schema():
    path = Path(__file__).resolve().parents[2] / "schema" / "audit.schema.json"
    contract = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(contract)
    return Draft202012Validator(contract)


@pytest.mark.parametrize("scope", list(Subject))
@pytest.mark.parametrize("reason", list(Reason))
def test_both_versions_follow_schema(scope, reason, schema, tmp_path):
    item = Observation("Fiction", scope, reason)
    for report in [Report((item,)), replace(demo(), items=(replace(item, resource_id="0" * 32),))]:
        good = reason in validation.VALID_REASONS[scope]
        assert schema.is_valid(report.as_dict()) == good
        path = tmp_path / "audit.json"
        path.write_text(json.dumps(report.as_dict()), encoding="utf-8")
        if good:
            assert load_report(path) == report
        else:
            with pytest.raises(InvalidReport, match=r"items\[0\]"):
                load_report(path)


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("collection", "ok"),
        ("duplicates", -1),
        ("duplicates", True),
        ("identity_space", "wrong"),
        ("ambiguous_records", True),
        ("ambiguous_records", -1),
    ],
)
def test_bad_metadata(tmp_path, schema, field, bad):
    obj = demo().as_dict()
    obj[field] = bad
    assert not schema.is_valid(obj)
    path = tmp_path / "audit.json"
    path.write_text(json.dumps(obj))
    with pytest.raises(InvalidReport):
        load_report(path)


def test_wrong_assessment_and_duplicate_keys(schema, tmp_path):
    report = Report((Observation("Fiction", Subject.OBJECT, Reason.ALLOW),))
    obj = report.as_dict()
    obj["items"][0]["confidence"] = "confirmed"
    assert not schema.is_valid(obj)
    path = tmp_path / "audit.json"
    path.write_text(json.dumps(obj))
    with pytest.raises(InvalidReport, match=r"items\[0\].confidence"):
        load_report(path)
    path.write_text('{"format": "abc","format":"def"}')
    with pytest.raises(InvalidReport, match="Duplicate JSON key"):
        load_report(path)


def test_canonical_unicode_and_duplicate_ids():
    first, second = demo().items[:2]
    with pytest.raises(InvalidReport, match="Duplicate observation"):
        encode_report(
            replace(
                demo(),
                items=(replace(first, label="Équipe"), replace(second, label="E\u0301quipe")),
            )
        )
    with pytest.raises(InvalidReport, match="Duplicate resource ID"):
        encode_report(
            replace(demo(), items=(first, replace(second, resource_id=first.resource_id)))
        )
    with pytest.raises(InvalidReport, match="metadata"):
        encode_report(Report((), collection=Collection.COMPLETE))


def test_same_utf8_budget_applies_in_both_directions(tmp_path, monkeypatch):
    data = encode_report(demo("fr"))
    count = len(data.encode())
    monkeypatch.setattr(validation, "MAX_BYTES", count)
    output = tmp_path / "report.json"
    output.write_bytes(encode_report(demo("fr")).encode())
    assert load_report(output) == demo("fr")
    monkeypatch.setattr(validation, "MAX_BYTES", count - 1)
    with pytest.raises(InvalidReport):
        encode_report(demo("fr"))
    with pytest.raises(InvalidReport):
        load_report(output)


def test_only_exact_completion_can_round_to_full_coverage():
    assert Counts(1999, 0, 1).coverage == "99.95%"
    assert Counts(99_999, 0, 1).coverage == ">99.99%"
    assert Counts(0, 2000, 0).coverage == "100.0%"
    assert Counts(1, 0, 9999).coverage == "0.01%"
    assert Counts(1, 0, 99_999).coverage == "<0.01%"
    assert Counts(0, 0, 1).coverage == "0.0%"
    assert "Legacy audit" in render(Report(()))
    assert "Incomplete collection" in render(replace(demo(), collection=Collection.PARTIAL))
    assert "excluded from coverage: 8" in render(replace(demo(), duplicates=8))


def test_100k_export_roundtrip(tmp_path):
    rows = tuple(
        Observation(f"Object {n:016x}", Subject.OBJECT, Reason.MISSING, f"{n:032x}")
        for n in range(100_000)
    )
    report = replace(demo(), items=rows)
    file = tmp_path / "large.json"
    file.write_bytes(encode_report(report).encode())
    assert file.stat().st_size <= validation.MAX_BYTES
    assert load_report(file) == report


def test_near_complete_percentage_in_terminal_and_both_languages(tmp_path, capsys):
    from logondigest.cli import main

    rows = tuple(
        Observation(
            f"Row {i}", Subject.OBJECT, Reason.NO_MATCH if i else Reason.MISSING, f"{i:032x}"
        )
        for i in range(2000)
    )
    report = replace(demo(), items=rows)
    path = tmp_path / "audit.json"
    path.write_text(encode_report(report))
    assert main(["report", str(path)]) == 0
    assert "1999/2000 (99.95%)" in capsys.readouterr().out
    for lang, percentage in (("en", "99.95%"), ("fr", "99,95 %")):
        html = render(report, lang)
        assert f"<strong>{percentage}</strong>" in html and "1999/2000" in html
        assert "<strong>100" not in html


def test_legacy_warning_and_distinct_resource_limit(tmp_path, capsys):
    from logondigest.cli import main

    path = tmp_path / "old.json"
    path.write_text(encode_report(Report(())))
    assert main(["report", str(path)]) == 0
    assert "Distinct resource count unknown" in capsys.readouterr().out


CONTEXT = AuditContext("2026-12-31", "e" * 32, "all", True, False)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"mode": "unknown"},
        {"file_acls": 1},
        {"policies": 0},
        {"policies": True, "file_acls": False},
        {"mode": "objects", "file_acls": True},
        {"source_id": "name"},
        {"observed_on": "2026-12-1"},
        {"host": "example.invalid"},
    ],
)
def test_bad_provenance(schema, bad, tmp_path):
    data = demo().as_dict()
    data["context"] = {**CONTEXT.as_dict(), **bad} if bad else bad
    assert not schema.is_valid(data)
    path = tmp_path / "audit"
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidReport):
        load_report(path)


def test_source_scope_agrees_with_observations(schema, tmp_path):
    data = replace(demo(), context=CONTEXT)
    assert schema.is_valid(data.as_dict())
    path = tmp_path / "audit"
    path.write_text(encode_report(data))
    assert load_report(path) == data
    for context in (replace(CONTEXT, mode="paths"), replace(CONTEXT, file_acls=False)):
        with pytest.raises(InvalidReport):
            encode_report(replace(data, context=context))
    skipped = replace(data.items[0], reason=Reason.SKIPPED)
    with pytest.raises(InvalidReport):
        encode_report(replace(data, items=(skipped,)))
    encode_report(replace(data, items=(skipped,), context=replace(CONTEXT, file_acls=False)))
    with pytest.raises(InvalidReport):
        encode_report(replace(data, context=replace(CONTEXT, observed_on="2026-02-29")))
