"""Changes are evidence transitions, never automatic resolutions."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from logondigest.cli import main
from logondigest.comparison.changes import Kind, compare
from logondigest.demo import demo, later_demo
from logondigest.exceptions import InvalidReport
from logondigest.models import Collection, Reason, Report, Subject
from logondigest.reporting.changes import write_comparison
from logondigest.validation import encode_report, load_report


def test_reorder_relabel_and_localize_without_changing_identity():
    original = demo()
    reverse = replace(original, items=original.items[::-1])
    assert compare(original, reverse) == compare(reverse, original)
    assert compare(original, demo("fr")).counts == {Kind.UNCHANGED: 12}
    swapped = list(original.items)
    first, second = swapped[:2]
    swapped[0] = replace(first, label=second.label)
    swapped[1] = replace(second, label=first.label)
    assert compare(original, replace(original, items=tuple(swapped))).counts == {Kind.UNCHANGED: 12}


def test_all_outcomes_and_reversed_direction():
    earlier, later = demo(), later_demo()
    result = compare(earlier, later)
    assert result.counts == {kind: 8 if kind is Kind.UNCHANGED else 1 for kind in Kind}
    assert [row.resource_id for row in result.items] == [f"{i:032x}" for i in range(1, 14)]
    assert result.items[0].kind is Kind.VERIFY
    assert result.items[3].kind is Kind.UNVERIFIABLE
    assert result.items[6].kind is Kind.SCOPE and result.items[6].after is None
    assert result.items[-1].kind is Kind.NEW and result.items[-1].before is None
    assert compare(later, earlier).items[0].kind is Kind.CHANGED
    assert compare(later, earlier).items[6].kind is Kind.NEW
    assert compare(later, earlier).items[-1].kind is Kind.SCOPE
    # A new ID using the exact same label is a scope change.
    moved = replace(earlier.items[0], resource_id="a" * 32)
    result = compare(earlier, replace(earlier, items=(moved, *earlier.items[1:])))
    assert result.counts == {Kind.SCOPE: 1, Kind.NEW: 1, Kind.UNCHANGED: 11}


@pytest.mark.parametrize(
    "reason", [reason for reason in Reason if reason not in (Reason.ALLOW, Reason.NO_MATCH)]
)
def test_missing_evidence_never_means_a_fix(reason):
    original = demo()
    row = replace(original.items[0], reason=reason)
    changed = replace(original, items=(row,))
    assert compare(original, changed).items[0].kind is Kind.UNVERIFIABLE
    assert compare(changed, changed).items[0].kind is Kind.UNCHANGED
    assert compare(changed, original).items[0].kind is Kind.CHANGED


@pytest.mark.parametrize(
    "other",
    [
        Report(()),
        replace(demo(), collection=Collection.PARTIAL),
        replace(demo(), synthetic=False),
        replace(demo(), identity_space="0" * 32),
        replace(demo(), items=(replace(demo().items[0], scope=Subject.OBJECT),)),
        replace(demo(), items=(replace(demo().items[0], resource_id=None),)),
        replace(demo(), items=demo().items * 2),
    ],
)
def test_reject_incomparable_audits(other):
    with pytest.raises(InvalidReport):
        compare(demo(), other)
    with pytest.raises(InvalidReport):
        compare(other, demo())


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_offline_roundtrip_and_examples(lang, tmp_path, capsys, assert_offline):
    earlier, later, html, data = [
        str(tmp_path / name) for name in ("before", "after", "out.html", "delta.json")
    ]
    assert main(["demo", "--json", earlier, "--after-json", later, "--lang", lang]) == 0
    assert load_report(Path(later)) == later_demo(lang)
    if lang == "en":
        example = Path(__file__).resolve().parents[2] / "examples/audit-after.json"
        assert load_report(example) == later_demo()
    assert main(["compare", earlier, later, "--html", html, "--json", data, "--lang", lang]) == 0
    body = Path(html).read_text(encoding="utf-8")
    assert ("Correction à confirmer" if lang == "fr" else "Correction to confirm") in body
    assert ("Vérification impossible" if lang == "fr" else "Verification impossible") in body
    assert ("Aucun changement: 8" if lang == "fr" else "Unchanged: 8") in capsys.readouterr().out
    assert body.count('<details class="change"') == 13
    assert 'href="#scope_to_review"' in body
    assert_offline(body)
    assert "default-src 'none'" in body
    exported = json.loads(Path(data).read_text(encoding="utf-8"))
    assert exported["format"] == "logondigest.comparison/1" and exported["synthetic"]
    assert sum(exported["counts"].values()) == len(exported["items"]) == 13
    assert exported["items"][0]["before"] == "allow_observed"
    assert exported["items"][0]["after"] == "no_matching_allow"
    assert exported["items"][0]["change"] == "correction_to_confirm"
    assert exported["items"][6]["after"] is None
    assert main(["compare", earlier, later, "--html", html]) == 1
    assert main(["compare", earlier, later]) == 0


def test_no_output_on_legacy_partial_or_collisions(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    out = tmp_path / "out"
    a.write_text(encode_report(demo()))
    for report in [Report(()), replace(demo(), collection=Collection.PARTIAL)]:
        b.write_text(encode_report(report))
        assert main(["compare", str(a), str(b), "--json", str(out)]) == 1
        assert not out.exists()
    b.write_text(encode_report(later_demo()))
    assert main(["compare", str(a), str(b), "--json", str(out), "--save-tracking", str(out)]) == 1
    assert not out.exists()
    assert main(["demo", "--json", str(out), "--after-json", str(out)]) == 1
    assert not out.exists()


def test_empty_and_untrusted_labels(tmp_path, assert_offline):
    empty = replace(demo(), items=())
    write_comparison(tmp_path / "empty", compare(empty, empty))
    assert "no observations" in (tmp_path / "empty").read_text()
    row = replace(demo().items[0], label="</strong><script>1</script>")
    write_comparison(tmp_path / "out", compare(empty, replace(demo(), items=(row,))))
    html = (tmp_path / "out").read_text()
    assert_offline(html)
    assert "&lt;script&gt;" in html


def test_paginate_by_unique_union_size(tmp_path):
    row = demo().items[0]
    rows = tuple(replace(row, label=f"Example {i}", resource_id=f"{i:032x}") for i in range(10001))
    before = replace(demo(), items=rows[:6000])
    after = replace(demo(), items=rows[5000:])
    write_comparison(
        tmp_path / "equal.html", compare(before, replace(after, items=after.items[:-1]))
    )
    assert not (tmp_path / "equal.html.pages").exists()
    assert (tmp_path / "equal.html").read_text().count('<details class="change"') == 10000
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text(encode_report(before))
    b.write_text(encode_report(after))
    out = tmp_path / "over.html"
    args = ["compare", str(a), str(b), "--html", str(out), "--lang", "fr"]
    assert main([*args, "--json", str(out) + ".pages"]) == 1
    assert not out.exists()
    assert main(args) == 0
    summary = out.read_text()
    assert "10001" in summary and "change-link" in summary and "<details" not in summary
    folder = tmp_path / "over.html.pages"
    pages = list(folder.glob("page-*.html"))
    assert len(list(folder.glob("search-*.html"))) == 1
    assert len(list(folder.glob("overview-*.html"))) == 1
    assert len(pages) == 41
    assert sum(page.read_text().count('<details class="change"') for page in pages) == 10001
    assert all("Vue d’ensemble" in page.read_text() for page in pages)


@pytest.mark.parametrize("command", ["demo", "compare", "track", "report"])
def test_do_not_echo_mistyped_secrets(command, capsys):
    with pytest.raises(SystemExit) as exc:
        main([command, "--password", "fixture-do-not-print"])
    assert exc.value.code == 2
    assert "fixture-do-not-print" not in capsys.readouterr().err
