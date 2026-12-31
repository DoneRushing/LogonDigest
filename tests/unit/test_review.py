"""Regression tests for the evidence timeline, real dates and independent scope changes."""

import json
from dataclasses import replace
from datetime import date

import pytest

from logondigest.cli import main
from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import (
    FORMAT,
    LEGACY,
    Decision,
    Due,
    Status,
    carry_forward,
    load_tracking,
)
from logondigest.demo import demo, later_demo
from logondigest.exceptions import InvalidReport
from logondigest.models import AuditContext, Reason, Subject
from logondigest.reporting.changes import write_comparison
from logondigest.validation import encode_report

UID = f"{1:032x}"
TODAY = date(2026, 12, 31)


def reviewed(status=Status.RESOLVED):
    register = carry_forward(compare(demo(), later_demo()))
    register.items[UID] = replace(
        register.items[UID],
        owner="Studio",
        status=status,
        justification="Owner confirmed the change.",
        next_review="2026-01-15",
    )
    return register


@pytest.mark.parametrize("closed", [Status.RESOLVED, Status.ACCEPTED])
@pytest.mark.parametrize("lang", ["fr", "en"])
def test_returning_permission_stays_flagged_until_a_manual_decision(tmp_path, capsys, closed, lang):
    register = reviewed(closed)
    a, b = tmp_path / "before", tmp_path / "after"
    a.write_text(encode_report(later_demo()))
    b.write_text(encode_report(demo()))
    source = tmp_path / "prior"
    source.write_text(register.to_json())
    saved, html, data = tmp_path / "next", tmp_path / "comparison", tmp_path / "json"
    assert (
        main(
            [
                "compare",
                str(a),
                str(b),
                "--tracking",
                str(source),
                "--save-tracking",
                str(saved),
                "--as-of",
                TODAY.isoformat(),
                "--html",
                str(html),
                "--lang",
                lang,
                "--json",
                str(data),
            ]
        )
        == 0
    )
    printed = capsys.readouterr().out
    page = html.read_text(encoding="utf-8")
    fr = lang == "fr"
    for text in [printed, page]:
        assert ("À revalider · 1" if fr else "Needs review · 1") in text
        assert ("En retard · 1" if fr else "Overdue · 1") in text
        assert TODAY.isoformat() in text
    assert "Studio" not in printed
    assert "Owner confirmed" not in data.read_text()
    assert "needs_review" not in data.read_text()
    assert 'data-status="needs_review" data-due="overdue"' in page
    assert ("Décision précédente" if fr else "Previous decision") in page
    assert '<span class="decision attention">' in page
    pending = load_tracking(saved)
    assert source.read_text() == register.to_json()
    history = pending.items[UID].history
    assert [(event.action, event.on) for event in history] == [
        ("baseline", ""),
        ("needs_review", TODAY.isoformat()),
    ]
    assert history[0].status is closed
    assert history[-1].previous_status is closed
    assert history[-1].status is Status.REVALIDATE
    assert pending.items[UID] == replace(
        register.items[UID],
        history=history,
        previous_status=closed,
        status=Status.REVALIDATE,
        compared_from=Reason.NO_MATCH.value,
        evidence=Reason.ALLOW.value,
    )

    identical = compare(demo(), demo())
    next_register = carry_forward(identical, pending)
    assert next_register.items[UID].status is Status.REVALIDATE
    assert next_register.items[UID].previous_status is closed
    assert carry_forward(identical, register).items[UID].status is Status.REVALIDATE
    # Editing a date alone does not clear a flag. Explicit validation does.
    next_register.update(UID, owner=None, status=None, justification=None, next_review="2027-01-15")
    assert next_register.items[UID].status is Status.REVALIDATE
    next_register.update(UID, owner=None, status="resolved", justification=None, next_review=None)
    validated = carry_forward(identical, next_register)
    assert validated.items[UID].status is Status.RESOLVED
    assert validated.items[UID].previous_status is None
    assert validated.alerts(identical, TODAY, fr) == ""


def test_a_repeated_transition_and_a_skipped_snapshot_are_distinct():
    previous = reviewed()
    assert carry_forward(compare(demo(), later_demo()), previous) == previous
    previous.items[UID] = replace(
        previous.items[UID], compared_from=Reason.ALLOW.value, evidence=Reason.ALLOW.value
    )
    assert (
        carry_forward(compare(later_demo(), demo()), previous).items[UID].status
        is Status.REVALIDATE
    )
    assert carry_forward(compare(demo(), demo()), previous).items[UID].status is Status.RESOLVED


def test_unreadable_or_removed_is_not_a_resolution():
    current = later_demo()
    for change in (None, Reason.UNREADABLE):
        rows = (replace(demo().items[0], reason=change),) if change else ()
        new = replace(current, items=rows)
        updated = carry_forward(compare(current, new), reviewed())
        assert updated.items[UID].status is Status.REVALIDATE
        assert updated.items[UID].previous_status is Status.RESOLVED


def test_migrate_a_legacy_closed_decision_without_overwriting_its_source(tmp_path):
    old = json.loads(reviewed().to_json())
    old["format"] = LEGACY
    for field in ("before_id", "after_id", "context"):
        del old[field]
    path = tmp_path / "old.json"
    path.write_text(json.dumps(old))
    with pytest.raises(InvalidReport, match="legacy"):
        load_tracking(path)
    for row in old["items"]:
        for name in ("previous_status", "evidence", "compared_from"):
            del row[name]
    path.write_text(json.dumps(old))
    original = load_tracking(path)
    migrated = carry_forward(compare(later_demo(), demo()), original)
    assert original.items[UID].status is Status.RESOLVED
    assert migrated.items[UID].status is Status.REVALIDATE
    assert json.loads(migrated.to_json())["format"] == FORMAT
    assert json.loads(path.read_text()) == old


@pytest.mark.parametrize(
    "fields",
    [
        {"status": "needs_review"},
        {"previous_status": "resolved"},
        {"status": "needs_review", "previous_status": "open"},
        {"evidence": False},
        {"evidence": "invalid_descriptor"},
        {"compared_from": "arbitrary"},
        {"evidence": "outside_audit", "compared_from": "outside_audit"},
        {"evidence": ""},
    ],
)
def test_reject_inconsistent_review_history(tmp_path, fields):
    old = json.loads(reviewed().to_json())
    old["items"][0].update(fields)
    path = tmp_path / "prior.json"
    path.write_text(json.dumps(old))
    with pytest.raises(InvalidReport):
        load_tracking(path)


@pytest.mark.parametrize(
    ("review_date", "expected"),
    [
        ("", Due.UNSCHEDULED),
        ("2026-12-30", Due.OVERDUE),
        ("2026-12-31", Due.TODAY),
        ("2027-01-01", Due.UPCOMING),
    ],
)
def test_deadline_boundaries_and_dates_outside_the_current_pair(review_date, expected):
    decision = Decision(Subject.PATH, next_review=review_date)
    assert decision.due(TODAY) is expected
    empty = replace(demo(), items=())
    pair = compare(empty, empty)
    assert "Overdue outside this comparison · 1" in reviewed().alerts(pair, TODAY, False)
    assert "En retard hors périmètre · 1" in reviewed().alerts(pair, TODAY, True)


def test_too_late_and_invalid_dates_are_visible_locally(tmp_path, capsys):
    register = tmp_path / "register"
    register.write_text(reviewed().to_json())
    dest = tmp_path / "updated"
    assert (
        main(
            ["track", str(register), "--id", UID, "--next-review", "2000-01-01", "--out", str(dest)]
        )
        == 0
    )
    assert "overdue" in capsys.readouterr().out
    assert main(["compare", "x", "y", "--as-of", "2026-02-29"]) == 1
    assert "YYYY-MM-DD" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["track", str(register), "--id", UID, "--status", "needs_review", "--out", str(dest)])


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_disjoint_audits_have_an_explicit_warning_in_every_output(tmp_path, capsys, lang):
    before = replace(
        demo(), items=tuple(r for r in demo().items if r.scope is Subject.PATH), ambiguous_records=3
    )
    after = replace(demo(), items=tuple(r for r in demo().items if r.scope is Subject.OBJECT))
    a, b, html, data = [tmp_path / p for p in ("old", "new", "result.html", "delta.json")]
    a.write_text(encode_report(before))
    b.write_text(encode_report(after))
    assert (
        main(["compare", str(a), str(b), "--html", str(html), "--json", str(data), "--lang", lang])
        == 0
    )
    fr = lang == "fr"
    output = json.loads(data.read_text())
    assert output["overlap"] == {
        "before": 6,
        "after": 6,
        "shared": 0,
        "union": 12,
        "ratio": 0.0,
        "no_shared_resources": True,
    }
    assert output["ambiguous_records"] == {"before": 3, "after": 0}
    for text in (capsys.readouterr().out, html.read_text()):
        assert ("Aucune ressource commune" if fr else "No shared resources") in text
        assert ("Identités ambiguës" if fr else "Ambiguous records") in text
        assert ("0,0 %" if fr else "0.0%") in text
        assert "0/12" in text
        assert ("Avant · 6" if fr else "Before · 6") in text
        assert ("Après · 6" if fr else "After · 6") in text


def test_overlap_uses_union_and_handles_empty_inputs(tmp_path):
    pair = compare(demo(), later_demo())
    assert pair.common == 11 and pair.overlap == "84.6%"
    assert json.loads(pair.to_json())["overlap"]["ratio"] == 11 / 13
    empty = replace(demo(), items=())
    assert compare(empty, demo()).common == compare(demo(), empty).common == 0
    blank = compare(empty, empty)
    assert json.loads(blank.to_json())["overlap"]["ratio"] is None
    write_comparison(tmp_path / "empty", blank, "fr")
    assert "Aucune ressource à comparer" in (tmp_path / "empty").read_text()


@pytest.mark.parametrize("fr", [True, False])
def test_scope_and_source_can_change_despite_complete_id_overlap(fr):
    a = AuditContext("2026-12-31", "a" * 32, "all", True, True)
    b = replace(a, observed_on="2026-12-30", source_id="b" * 32, policies=False)
    first, second = replace(demo(), context=a), replace(demo(), context=b)
    pair = compare(first, second)
    assert pair.overlap == "100.0%"
    text = pair.scope_note(fr)
    assert ("Sources différentes" if fr else "Different source sets") in text
    assert ("Dates inversées" if fr else "Dates are reversed") in text
    assert ("Paramètres de collecte" if fr else "Collection settings") in text
    assert "2026-12-31" in pair.scope_summary(fr)[0]
    assert "2026-12-30" in pair.scope_summary(fr)[1]
    result = json.loads(pair.to_json())
    assert result["context"] == {"before": a.as_dict(), "after": b.as_dict()}
    repeated = compare(first, first)
    assert repeated.jointly_assessed == 9
    assert ("indéterminées" if fr else "sufficient evidence") in repeated.scope_note(fr)
    known = replace(first, items=first.items[:1])
    assert compare(known, known).scope_note(fr) == ""
    missing = "Contexte de collecte manquant" if fr else "Collection context is missing"
    assert missing in compare(first, demo()).scope_note(fr)
    assert missing in compare(demo(), second).scope_note(fr)
