"""Follow-up decisions are private, validated, portable and never automatically closed."""

import json
import os
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from logondigest.cli import main
from logondigest.comparison import tracking
from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import Decision, Status, carry_forward, load_tracking
from logondigest.demo import demo, later_demo
from logondigest.exceptions import InvalidReport
from logondigest.models import Subject

UID = f"{1:032x}"


@pytest.fixture
def register():
    return carry_forward(compare(demo(), later_demo()))


def test_tracking_cli_preserves_history_and_never_resolves_by_itself(tmp_path, capsys):
    before, after, first, second, third, html, data = [
        str(tmp_path / name)
        for name in ("before", "after", "first", "second", "third", "review.html", "delta")
    ]
    assert main(["demo", "--json", before, "--after-json", after]) == 0
    pair = ["compare", before, after]
    assert main([*pair, "--save-tracking", first]) == 0
    original = load_tracking(Path(first))
    assert len(original.items) == 13 and all(
        d.status is Status.OPEN for d in original.items.values()
    )
    args = [
        "track",
        first,
        "--id",
        UID,
        "--owner",
        "Studio operations",
        "--status",
        "in_review",
        "--justification",
        "The allow entry is gone. Check effective access with the folder owner.",
        "--next-review",
        "2027-01-15",
        "--as-of",
        "2026-12-31",
    ]
    assert main([*args, "--out", second]) == 0
    assert main([*args, "--out", first]) == 1
    assert load_tracking(Path(first)) == original
    example = Path(__file__).resolve().parents[2] / "examples/tracking.json"
    assert load_tracking(Path(second)) == load_tracking(example)
    assert (
        main(
            [*pair, "--tracking", second, "--save-tracking", third, "--json", data, "--html", html]
        )
        == 0
    )
    assert "in_review: 1" in capsys.readouterr().out
    assert Path(third).read_bytes() == Path(second).read_bytes()
    body = Path(html).read_text(encoding="utf-8")
    assert "In review" in body and "Studio operations" in body and "2027-01-15" in body
    assert "Studio operations" not in Path(data).read_text(encoding="utf-8")
    if os.name == "posix":
        for path in (first, second, third, html, data):
            assert stat.S_IMODE(Path(path).stat().st_mode) == 0o600
    fourth = tmp_path / "fourth"
    assert main(["track", third, "--id", UID, "--status", "resolved", "--out", str(fourth)]) == 0
    current = load_tracking(fourth).items[UID]
    old = load_tracking(Path(second)).items[UID]
    assert current == replace(old, status=Status.RESOLVED, history=current.history)
    assert current.history[:-1] == old.history
    assert current.history[-1].status is Status.RESOLVED
    fifth = tmp_path / "fifth"
    assert main(["track", str(fourth), "--id", UID, "--next-review", "", "--out", str(fifth)]) == 0
    assert load_tracking(fifth).items[UID].next_review == ""


def test_display_escapes_manual_text(tmp_path, register, capsys, assert_offline):
    record = tmp_path / "prior"
    register.items[UID] = Decision(
        Subject.PATH, "<script>team</script>", Status.REVIEW, "<img src=x>", "2028-02-29"
    )
    record.write_text(register.to_json())
    audit = tmp_path / "audit"
    page = tmp_path / "page"
    assert main(["demo", "--json", str(audit)]) == 0
    assert (
        main(
            [
                "compare",
                str(audit),
                str(audit),
                "--lang",
                "fr",
                "--tracking",
                str(record),
                "--html",
                str(page),
            ]
        )
        == 0
    )
    text = page.read_text(encoding="utf-8")
    assert "&lt;script&gt;" in text and "&lt;img" in text
    assert "<img" not in text
    assert_offline(text)
    assert "Responsable" in text and "En cours" in text
    assert "team" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "row",
    [
        {"owner": None},
        {"next_review": False},
        {"owner": " " * 121},
        {"justification": "x" * 1001},
        {"justification": "\x00"},
        {"next_review": "2026-02-29"},
        {"next_review": "20270102"},
        {"status": "whatever"},
        {"status": "accepted"},
        {"status": "resolved", "owner": "team"},
        {"scope": "bad"},
        {"status": []},
        {"extra": True},
        {"id": "not an identifier"},
    ],
)
def test_bad_row(tmp_path, register, row):
    data = json.loads(register.to_json())
    data["items"][0].update(row)
    path = tmp_path / "input"
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidReport):
        load_tracking(path)


@pytest.mark.parametrize("rows", [None, [None], [{}], "duplicate", "missing", "unknown_format"])
def test_malformed_tracking(tmp_path, register, rows):
    data = json.loads(register.to_json())
    if rows == "duplicate":
        data["items"].append(data["items"][0])
    elif rows == "missing":
        del data["items"][0]["owner"]
    elif rows == "unknown_format":
        data["format"] = "other"
    else:
        data["items"] = rows
    path = tmp_path / "tracking"
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidReport):
        load_tracking(path)


def test_tracking_source_type_and_limits(register, tmp_path, monkeypatch):
    empty = replace(demo(), items=())
    same = compare(demo(), demo())
    outside = carry_forward(compare(empty, empty), register)
    assert outside.items == register.items
    assert outside.after_id != register.after_id
    for other in (replace(register, identity_space="e" * 32), replace(register, synthetic=False)):
        with pytest.raises(InvalidReport):
            carry_forward(same, other)
    register.items[UID] = Decision(Subject.OBJECT)
    with pytest.raises(InvalidReport):
        carry_forward(same, register)
    path = tmp_path / "register"
    path.write_text(register.to_json())
    monkeypatch.setattr(tracking, "LIMIT", 1)
    with pytest.raises(InvalidReport):
        register.to_json()
    with pytest.raises(InvalidReport):
        load_tracking(path)


@pytest.mark.parametrize(
    "args",
    [["--id", UID], ["--id", "f" * 32, "--owner", "team"], ["--id", UID, "--status", "resolved"]],
)
def test_invalid_edits_leave_no_output(tmp_path, register, args):
    source = tmp_path / "input"
    source.write_text(register.to_json())
    dest = tmp_path / "out"
    assert main(["track", str(source), *args, "--out", str(dest)]) == 1
    assert not dest.exists() and load_tracking(source) == register
