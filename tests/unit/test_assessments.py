import json

import pytest

from logondigest.comparison import summarize
from logondigest.exceptions import InvalidReport
from logondigest.models import (
    Confidence,
    Observation,
    Permission,
    Reason,
    Report,
    Subject,
)
from logondigest.validation import assessment, inherited, load_report


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (0, False),
        (0x02, False),
        (0x10, True),
        (0x12, True),
    ],
)
def test_inherited_does_not_mean_inheritable(flags, expected):
    assert inherited(flags) is expected


def test_no_allow_is_different_from_incomplete():
    assert assessment(has_allow=False, has_deny=True) == Reason.NO_MATCH
    assert assessment(has_allow=True, has_deny=True) == Reason.CONFLICT
    assert assessment(has_allow=False, has_deny=False, incomplete=True) == Reason.PARTIAL
    for reason in set(Reason) - {Reason.NO_MATCH, Reason.ALLOW}:
        item = Observation("Example", Subject.OBJECT, reason)
        assert item.permission == Permission.UNKNOWN
        assert item.confidence == Confidence.INDETERMINATE


def test_coverage_denominator_and_roundtrip(tmp_path):
    report = Report(
        (
            Observation("A", Subject.OBJECT, Reason.MISSING),
            Observation("B", Subject.OBJECT, Reason.NO_MATCH),
            Observation("C", Subject.PATH, Reason.ALLOW),
        )
    )
    path = tmp_path / "test.json"
    path.write_text(json.dumps(report.as_dict()))
    assert load_report(path) == report
    assert summarize(report).coverage == "66.7%"
    assert summarize(report, Subject.PATH).coverage == "100.0%"
    assert summarize(report, Subject.OBJECT).coverage == "50.0%"
    assert summarize(Report(())).coverage == "N/A"


@pytest.mark.parametrize(
    "bad_data",
    [
        b"not-json",
        b'{"a":1,"a":2}',
        b'{"synthetic":true}',
        b"\xff",
        b"[]",
    ],
)
def test_invalid_reports_are_refused(tmp_path, bad_data):
    path = tmp_path / "test.json"
    path.write_bytes(bad_data)
    with pytest.raises(InvalidReport):
        load_report(path)


@pytest.mark.parametrize(
    "changes",
    [
        {"confidence": "confirmed"},
        {"permission": "absent"},
        {"scope": "?"},
        {"label": ""},
        {"label": "\\r\n"},
        {"label": "x" * 141},
        {"extra": "discard?"},
        {"reason": None},
    ],
)
def test_inconsistent_or_invalid_row_is_rejected(tmp_path, changes):
    data = Report((Observation("Example", Subject.OBJECT, Reason.UNREADABLE),)).as_dict()
    data["items"][0].update(changes)
    path = tmp_path / "test.json"
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidReport):
        load_report(path)
