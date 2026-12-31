"""Offline report fixture, filtering metadata and presentation boundaries."""

import re
from html import escape

from logondigest.cli import main
from logondigest.demo import demo
from logondigest.models import Observation, Reason, Report, Subject
from logondigest.reporting.html import render
from logondigest.validation import load_report


def test_default_demo_is_an_english_offline_report():
    body = render(demo())
    assert body == render(demo("en"), "en")
    assert '<html lang="en">' in body
    assert "Access review" in body and "Sample report" in body
    assert "Studio shared folder" in body and "Dossier partagé" not in body
    assert 'role="switch"' in body and 'aria-label="Dark mode"' in body
    assert 'for="dark"' in body and 'id="dark"' in body
    assert body.count('aria-controls="results"') == 5
    assert body.count('id="results"') == 1


def test_coverage_meter_counts_assessed_rows_only():
    sample = render(demo())
    assert "9/12 assessed" in sample
    assert 'stroke-dasharray="75.000000 100"' in sample
    assert sample.count('d="M60 2v14"') == 12
    assert 'stroke-dasharray="0.000000 100"' in render(Report(()))
    one = Report((Observation("Example", Subject.OBJECT, Reason.ALLOW),))
    assert 'stroke-dasharray="100.000000 100"' in render(one)


def test_french_demo_keeps_its_source_labels_on_reimport(tmp_path):
    data = tmp_path / "demo.json"
    french = tmp_path / "demo.html"
    english = tmp_path / "review.html"
    assert main(["demo", "--lang", "fr", "--json", str(data), "--html", str(french)]) == 0
    sample = load_report(data)
    assert sample == demo("fr")
    assert sample.items[0].label == "Dossier partagé du studio"
    assert [(o.scope, o.reason) for o in sample.items] == [
        (o.scope, o.reason) for o in demo().items
    ]
    assert french.read_text(encoding="utf-8") == render(sample, "fr")
    assert main(["report", str(data), "--lang", "en", "--html", str(english)]) == 0
    body = english.read_text(encoding="utf-8")
    assert "Access review" in body
    assert all(escape(item.label) in body for item in sample.items)
    assert "Studio shared folder" not in body


def test_demo_counts_by_subject_and_confidence():
    body = render(demo())
    # Each control has counts for all subjects, paths and objects, respectively.
    for category, expected in {
        "all": (12, 6, 6),
        "potential": (3, 1, 2),
        "indeterminate": (3, 3, 0),
        "confirmed": (6, 2, 4),
    }.items():
        label = body.split(f'<label for="{category}"')[1].split("</label>")[0]
        values = re.findall(r'<span class="count (\w+)">(\d+)</span>', label)
        assert values == list(zip(("both", "path", "object"), map(str, expected), strict=True))
    assert 'id="indeterminate" class="no-object"' in body
    assert body.count('class="gap"') == 3
    assert body.count(" open>") == 1


def test_unavailable_coverage_is_distinct_from_zero():
    empty = render(Report(()), "fr")
    assert "N/D" in empty and "0/0" not in empty and "0,0 %" not in empty
    assert "Ce rapport ne contient aucun constat" in empty
    skipped = render(Report((Observation("Example", Subject.PATH, Reason.SKIPPED),)), "fr")
    assert "0/1" in skipped and "0,0 %" in skipped and "N/D" in skipped
    assert "Rapport local" in skipped and " open>" not in skipped


def test_larger_sample_uses_a_bounded_bar():
    checks = tuple(Observation(str(i), Subject.PATH, Reason.ALLOW) for i in range(24))
    assert render(Report(checks)).count("<span></span>") == 24
    body = render(Report((*checks, Observation("Unreadable", Subject.PATH, Reason.UNREADABLE))))
    assert "24/25" in body and "96.0%" in body
    assert 'style="flex:24"' in body and 'style="flex:1"' in body
    assert 'd="M60 2v14"' not in body
    assert body.count("<details ") == 25


def test_offline_links_only_target_local_fragments():
    body = render(demo("fr"), "fr")
    targets = re.findall(r'href="([^"]+)"', body)
    assert targets and all(t.startswith("#") and f'id="{t[1:]}"' in body for t in targets)
    assert not re.search(r"<script|<iframe|\bsrc=|@import|url\(", body, re.IGNORECASE)
