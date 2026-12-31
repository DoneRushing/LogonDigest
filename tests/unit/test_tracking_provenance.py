"""Private decision history, exact replay and collection boundaries."""

import json
from dataclasses import replace
from datetime import date

import pytest

from logondigest.cli import main
from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import (
    FORMAT,
    LEGACY,
    PREVIOUS,
    Status,
    carry_forward,
    load_tracking,
)
from logondigest.demo import demo
from logondigest.exceptions import InvalidReport
from logondigest.models import AuditContext, Reason
from logondigest.validation import encode_report

UID = f"{1:032x}"
JANUARY = date(2026, 1, 5)
MARCH = date(2026, 3, 5)


def audit(on, reason, *, source="a", policies=False):
    base = demo()
    context = AuditContext(on, source * 32, "paths", True, policies)
    return replace(base, items=(replace(base.items[0], reason=reason),), context=context)


def pair(month="01", **kwargs):
    return compare(
        audit(f"2026-{month}-02", Reason.ALLOW, **kwargs),
        audit(f"2026-{month}-05", Reason.NO_MATCH, **kwargs),
    )


def closed():
    register = carry_forward(pair())
    register.update(
        UID,
        owner="Team January",
        status="resolved",
        justification="January verification",
        next_review=None,
        on=JANUARY,
    )
    return register


def load(tmp_path, data):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(data))
    return load_tracking(path)


def test_same_transition_on_new_dates_is_not_a_replay(tmp_path):
    register = load(tmp_path, json.loads(closed().to_json()))
    first, second = pair(), pair("03")
    register.validate_for(first)
    with pytest.raises(InvalidReport, match="reconciled"):
        register.validate_for(second)
    assert carry_forward(first, register).to_json() == register.to_json()

    # The allow entry returned in March, and was removed again before the final audit.
    pending = carry_forward(second, register, as_of=MARCH)
    assert pending.items[UID].status is Status.REVALIDATE
    assert pending.items[UID].previous_status is Status.RESOLVED
    assert carry_forward(second, pending) == pending
    assert register.items[UID].status is Status.RESOLVED
    pending.update(
        UID, owner="March team", status=None, justification=None, next_review=None, on=MARCH
    )
    pending.update(
        UID,
        owner=None,
        status="accepted",
        justification="March decision",
        next_review="2026-03-20",
        on=MARCH,
    )
    # Repeating the same edit shouldn't duplicate it or resurrect the automatic alert.
    pending.update(UID, owner="March team", status=None, justification=None, next_review=None)
    accepted = load(tmp_path, json.loads(pending.to_json()))
    assert carry_forward(second, accepted) == accepted
    assert [entry.status for entry in accepted.items[UID].history] == [
        Status.RESOLVED,
        Status.REVALIDATE,
        Status.REVALIDATE,
        Status.ACCEPTED,
    ]
    first_edit, reopened, assigned, final = accepted.items[UID].history
    assert first_edit.on == JANUARY.isoformat() and first_edit.after_id == first.after_id
    assert reopened.on == MARCH.isoformat() and reopened.before_id == second.before_id
    assert reopened.action == "needs_review" and reopened.owner == "Team January"
    assert assigned.action == "updated" and assigned.owner == "March team"
    assert final.justification == "March decision" and final.next_review == "2026-03-20"
    assert first_edit.justification == "January verification"
    assert "January verification" not in second.to_json()
    assert "history" not in second.to_json()


def test_stable_evidence_advances_without_reopening(tmp_path):
    initial = closed()
    earlier = audit("2026-01-05", Reason.NO_MATCH)
    later = audit("2026-02-01", Reason.NO_MATCH)
    updated = carry_forward(compare(earlier, later), initial)
    assert updated.items[UID].status is Status.RESOLVED
    assert updated.items[UID].history == initial.items[UID].history
    assert load(tmp_path, json.loads(updated.to_json())) == updated
    with pytest.raises(InvalidReport):
        carry_forward(pair(), updated)  # Do not silently roll the register back in time.


def test_direct_html_export_rejects_a_register_with_missing_rows(tmp_path):
    from logondigest.reporting.changes import write_comparison

    register = closed()
    register.items.clear()
    output = tmp_path / "incomplete.html"
    with pytest.raises(InvalidReport, match="cover"):
        write_comparison(output, pair(), tracking=register)
    assert not output.exists()


@pytest.mark.parametrize("source, policies", [("b", False), ("a", True)])
def test_prior_notes_cannot_cross_the_collection_boundary(tmp_path, capsys, source, policies):
    prior = tmp_path / "prior.json"
    prior.write_text(closed().to_json())
    args = ["compare"]
    for day in ("2026-02-02", "2026-02-03"):
        report = audit(day, Reason.NO_MATCH, source=source, policies=policies)
        path = tmp_path / day
        path.write_text(encode_report(report))
        args.append(str(path))
    outputs = [tmp_path / name for name in ("notes.html", "next.json", "changes.json")]
    # The two current audits are internally compatible. Only the prior register differs.
    assert main(args) == 0
    assert (
        main(
            [
                *args,
                "--tracking",
                str(prior),
                "--html",
                str(outputs[0]),
                "--save-tracking",
                str(outputs[1]),
                "--json",
                str(outputs[2]),
            ]
        )
        == 1
    )
    assert all(not output.exists() for output in outputs)
    message = capsys.readouterr()
    assert "Compare without tracking" in message.err
    assert "January verification" not in message.out + message.err


@pytest.mark.parametrize(
    "start, end",
    [
        (audit("2026-01-01", Reason.ALLOW), demo()),
        (demo(), audit("2026-01-02", Reason.ALLOW)),
        (audit("2026-01-02", Reason.ALLOW), audit("2026-01-01", Reason.ALLOW)),
        (audit("2026-01-01", Reason.ALLOW), audit("2026-01-02", Reason.ALLOW, source="b")),
        (audit("2026-01-01", Reason.ALLOW), audit("2026-01-02", Reason.ALLOW, policies=True)),
    ],
)
def test_inconsistent_audit_pairs_still_compare_but_cannot_bind_private_notes(start, end):
    result = compare(start, end)
    with pytest.raises(InvalidReport, match="without tracking"):
        carry_forward(result)
    with pytest.raises(InvalidReport, match="without tracking"):
        carry_forward(result, closed())


@pytest.mark.parametrize("version", [LEGACY, PREVIOUS])
def test_unbound_notes_can_be_edited_but_cannot_be_applied_to_an_unknown_source(tmp_path, version):
    data = json.loads(closed().to_json())
    data["format"] = version
    data["synthetic"] = False  # Simulate the legacy production marker on invented rows.
    for field in ("before_id", "after_id", "context"):
        del data[field]
    with pytest.raises(InvalidReport, match="legacy tracking history"):
        load(tmp_path, data)
    row = data["items"][0]
    del row["history"]
    if version == LEGACY:
        for field in ("compared_from", "evidence", "previous_status"):
            del row[field]
    register = load(tmp_path, data)
    register.update(
        UID, owner="Another team", status=None, justification=None, next_review=None, on=MARCH
    )
    saved = json.loads(register.to_json())
    assert saved["format"] == FORMAT
    migrated = load(tmp_path, saved)
    baseline, edit = migrated.items[UID].history
    assert baseline.on == "" and baseline.action == "baseline" and baseline.owner == "Team January"
    assert edit.owner == "Another team" and edit.before_id == ""
    contextual = replace(pair(), synthetic=False)
    unbound = replace(compare(demo(), demo()), synthetic=False)
    with pytest.raises(InvalidReport):
        carry_forward(unbound)
    for result in (contextual, unbound):
        with pytest.raises(InvalidReport):
            carry_forward(result, migrated)
    assert carry_forward(contextual).context == contextual.after_context


@pytest.mark.parametrize("fr", [True, False])
def test_historical_pending_without_deadline_remains_visible(tmp_path, capsys, fr):
    pending = carry_forward(pair("03"), closed(), as_of=MARCH)
    tracked = tmp_path / "pending.json"
    tracked.write_text(pending.to_json())
    new = audit("2026-04-04", Reason.NO_MATCH)
    remaining = replace(new, items=(replace(new.items[0], resource_id="9" * 32),))
    report = tmp_path / "april.json"
    report.write_text(encode_report(remaining))
    page = tmp_path / "summary.html"
    assert (
        main(
            [
                "compare",
                str(report),
                str(report),
                "--tracking",
                str(tracked),
                "--html",
                str(page),
                "--lang",
                "fr" if fr else "en",
            ]
        )
        == 0
    )
    alert = "À revalider hors périmètre · 1" if fr else "Needs review outside this comparison · 1"
    for text in (capsys.readouterr().out, page.read_text()):
        assert alert in text
        assert "January verification" not in text
        assert "1/1" in text


@pytest.mark.parametrize(
    "changes",
    [
        {"before_id": ""},
        {"after_id": None},
        {"before_id": "", "after_id": ""},
        {"context": {}},
    ],
)
def test_malformed_snapshot_metadata_is_rejected(tmp_path, changes):
    data = json.loads(closed().to_json())
    with pytest.raises(InvalidReport):
        load(tmp_path, {**data, **changes})


def test_tracking_cannot_import_decisions_from_another_resource_type(tmp_path):
    data = json.loads(carry_forward(pair()).to_json())
    data["items"][0]["scope"] = "object"
    with pytest.raises(InvalidReport, match="scope"):
        load(tmp_path, data)


@pytest.mark.parametrize(
    "changes",
    [
        {"action": "baseline"},
        {"action": "baseline", "on": ""},
        {"action": "baseline", "on": "", "before_id": "", "after_id": ""},
        {"action": "automatic"},
        {"action": "updated"},
        {"action": "needs_review", "status": "in_review", "previous_status": None},
        {"on": "2027-02-29"},
        {"scope": "object"},
        {"owner": "new owner"},
        {"before_id": "123"},
        {"before_id": "", "after_id": ""},
        {"extra": True},
    ],
)
def test_history_is_validated_even_if_the_current_decision_looks_valid(tmp_path, changes):
    data = json.loads(carry_forward(pair("03"), closed()).to_json())
    data["items"][0]["history"][-1].update(changes)
    with pytest.raises(InvalidReport):
        load(tmp_path, data)


@pytest.mark.parametrize("history", [None, "?", [None], [{}]])
def test_broken_history_lists_fail_safely(tmp_path, history):
    data = json.loads(closed().to_json())
    data["items"][0]["history"] = history
    with pytest.raises(InvalidReport):
        load(tmp_path, data)


def test_manual_fields_and_last_history_entry_must_agree(tmp_path):
    data = json.loads(closed().to_json())
    data["items"][0]["owner"] = "Another team"
    with pytest.raises(InvalidReport, match="last tracking event"):
        load(tmp_path, data)
