"""One report, three views. Exercise the CLI and the local HTML privacy boundary."""

from dataclasses import replace
from datetime import date

import pytest

from logondigest.cli import main
from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import carry_forward, load_tracking
from logondigest.demo import demo, later_demo
from logondigest.exceptions import InvalidReport
from logondigest.models import AuditContext, Reason
from logondigest.reporting.html import render
from logondigest.reporting.views import Review
from logondigest.validation import encode_report

CONTEXT = AuditContext("2026-03-10", "a" * 32, "all", True, False)
TODAY = date(2026, 3, 12)


def dated():
    return replace(demo(), synthetic=False, context=CONTEXT)


def test_single_source_and_date_identify_otherwise_identical_html():
    sample = dated()
    first = render(sample)
    second = render(replace(sample, context=replace(CONTEXT, observed_on="2026-03-11")))
    third = render(replace(sample, context=replace(CONTEXT, source_id="a" * 31 + "b")))
    assert len({first, second, third}) == 3
    assert "Collected · <time>2026-03-10</time>" in first
    assert "File ACLs · on" in first and "GPO scripts · off" in first
    assert f"<code>{CONTEXT.source_id}</code>" in first
    assert "Chemins et objets AD" in render(sample, "fr")
    assert '<div class="provenance">' not in render(demo())


@pytest.mark.parametrize("source", [demo(), later_demo()])
def test_single_renderer_rejects_another_snapshot_or_a_pair(source):
    pair = compare(source, later_demo())
    review = Review(carry_forward(pair), TODAY, pair)
    with pytest.raises(InvalidReport, match="this audit"):
        render(demo(), review=review)


def test_fresh_tracker_has_no_warnings_or_history():
    sample = dated()
    single = compare(sample, sample)
    review = Review(carry_forward(single), TODAY, single)
    text = render(sample, review=review)
    assert '<p class="collection-note">' not in text
    assert text.count("No decision history recorded.") == len(sample.items)
    assert "Deadlines as of 2026-03-12" in text
    assert text.count('data-status="open"') == len(sample.items)


def test_single_audit_decision_history_and_privacy(tmp_path, capsys, assert_offline):
    audit, blank, prior, latest, output = (
        tmp_path / name for name in ("audit.json", "empty.json", "one.json", "two.json", "a.html")
    )
    audit.write_text(encode_report(dated()), encoding="utf-8")
    assert main(["report", str(audit), "--save-tracking", str(blank)]) == 0
    uid = dated().items[0].resource_id
    for source, target, day, status, note in [
        (blank, prior, "2026-03-10", "in_review", 'Private <img src="local">'),
        (prior, latest, "2026-03-11", "resolved", "The owner verified this entry."),
    ]:
        assert (
            main(
                [
                    "track",
                    str(source),
                    "--id",
                    uid,
                    "--owner",
                    'Team <A> & "B"',
                    "--status",
                    status,
                    "--justification",
                    note,
                    "--as-of",
                    day,
                    "--next-review",
                    "2026-03-11",
                    "--out",
                    str(target),
                ]
            )
            == 0
        )
    args = ["report", str(audit), "--tracking", str(latest), "--as-of", "2026-03-12"]
    assert main([*args, "--html", str(output)]) == 0
    text = output.read_text(encoding="utf-8")
    assert_offline(text)
    for title in ("Executive Summary", "Technical Review", "Remediation Tracker"):
        assert title in text
    assert 'data-status="resolved" data-due="overdue"' in text
    assert "Decision history" in text
    assert text.index("Manual update · 2026-03-11") < text.index("Manual update · 2026-03-10")
    assert "Team &lt;A&gt; &amp; &quot;B&quot;" in text
    assert "Private &lt;img" in text and '<img src="local">' not in text
    summary = text.split('<section class="summary-view">')[1].split(
        '<section class="tracker-view">'
    )[0]
    assert "Deadlines as of 2026-03-12" in summary and "Finding trends" not in summary
    for private in ("Team", "Private", "verified", uid, dated().items[0].label):
        assert private not in summary
    messages = capsys.readouterr().out
    assert "Overdue · 1" in messages and "Private" not in messages and "Team" not in messages
    other = replace(dated(), context=replace(CONTEXT, source_id="b" * 32))
    audit.write_text(encode_report(other), encoding="utf-8")
    unsafe = tmp_path / "unsafe.html"
    assert main([*args, "--html", str(unsafe)]) == 1
    assert not unsafe.exists() and "Private" not in capsys.readouterr().err


def test_paginated_single_tracker_binds_every_page(tmp_path, assert_offline):
    sample = dated()
    row = sample.items[0]
    rows = tuple(replace(row, resource_id=f"{i:032x}", label=f"Item {i}") for i in range(10001))
    audit = tmp_path / "audit.json"
    audit.write_text(encode_report(replace(sample, items=rows)), encoding="utf-8")
    blank, closed, updated = (tmp_path / name for name in ("blank", "closed", "updated"))
    entry = tmp_path / "audit.html"
    assert main(["report", str(audit), "--save-tracking", str(blank)]) == 0
    assert (
        main(
            [
                "track",
                str(blank),
                "--id",
                rows[0].resource_id,
                "--as-of",
                "2026-03-10",
                "--owner",
                "Analyst",
                "--status",
                "accepted",
                "--justification",
                "Private note",
                "--out",
                str(closed),
            ]
        )
        == 0
    )
    changed = (replace(rows[0], reason=Reason.NO_MATCH), *rows[1:])
    audit.write_text(encode_report(replace(sample, items=changed)), encoding="utf-8")
    cmd = [
        "report",
        str(audit),
        "--tracking",
        str(closed),
        "--html",
        str(entry),
        "--lang",
        "fr",
        "--as-of",
        TODAY.isoformat(),
        "--save-tracking",
    ]
    assert main([*cmd, str(entry) + ".zip"]) == 1
    assert not entry.exists()
    assert main([*cmd, str(updated)]) == 0
    assert load_tracking(updated).items[rows[0].resource_id].history[-1].on == TODAY.isoformat()
    directory = tmp_path / "audit.html.pages"
    found = []
    for path in [entry, *directory.glob("*.html")]:
        text = path.read_text(encoding="utf-8")
        assert "2026-03-10" in text and CONTEXT.source_id in text
        assert "Synthèse de direction" in text and "Suivi des corrections" in text
        if path.name.startswith("search-"):
            assert 'id="status"' in text and "Analyst" in text
        if "Private note" in text:
            found.append(path)
            assert 'data-status="needs_review"' in text
            assert "Historique des décisions" in text
            assert "Décision précédente" in text
            assert_offline(text)
    assert len(found) == 1 and found[0].name.startswith("page-")
