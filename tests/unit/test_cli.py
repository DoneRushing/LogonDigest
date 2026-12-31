import json
import runpy
import sys
from pathlib import Path

import pytest

from logondigest import __version__, validation
from logondigest.cli import main
from logondigest.config import Scope
from logondigest.demo import demo
from logondigest.exceptions import AuditError, InvalidReport
from logondigest.models import Observation, Reason, Report, Subject
from logondigest.reporting.html import render
from logondigest.validation import load_report


def test_demo_roundtrip_and_committed_data(tmp_path, capsys):
    data = tmp_path / "example.json"
    english = tmp_path / "report.html"
    french = tmp_path / "rapport.html"
    assert main(["demo", "--json", str(data), "--html", str(english)]) == 0
    assert "9/12 (75.0%)" in capsys.readouterr().out
    assert load_report(data) == demo()
    examples = Path(__file__).resolve().parents[2] / "examples"
    assert load_report(examples / "audit.json") == demo()
    assert english.read_text(encoding="utf-8") == render(demo())
    assert main(["report", str(data), "--lang", "fr", "--html", str(french)]) == 0
    body = french.read_text(encoding="utf-8")
    assert "75,0 %" in body and "Revue des accès" in body
    assert body.count("<details ") == 12
    assert body.count('type="radio" name="filter"') == 4
    assert body.count('type="radio" name="view"') == 3
    assert main(["demo", "--html", str(english)]) == 1
    assert main(["report", str(tmp_path / "absent")]) == 1


def test_empty_review_and_all_reasons():
    assert "N/A" in render(Report(()))
    for reason in Reason:
        report = Report((Observation("Example", Subject.OBJECT, reason),))
        for lang in ("fr", "en"):
            text = render(report, lang)
            assert "Example" in text
            assert 'class="action"' in text


def test_report_escapes_all_labels(assert_offline):
    label = '</summary><script>alert("test")</script>'
    html = render(Report((Observation(label, Subject.PATH, Reason.MISSING),)))
    assert_offline(html)
    assert "&lt;script&gt;" in html
    assert "default-src 'none'" in html and "form-action 'none'" in html
    assert "src=" not in html


def test_module_entry_point(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["logondigest", "--version"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("logondigest", run_name="__main__")
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_invalid_scope_and_unreadable_inputs(tmp_path, monkeypatch):
    with pytest.raises(AuditError):
        Scope.from_flags("unknown", no_acl=False, no_gpo=False)
    path = tmp_path / "test.json"
    path.write_text("{}")
    monkeypatch.setattr(validation, "MAX_BYTES", 1)
    with pytest.raises(InvalidReport):
        load_report(path)
    monkeypatch.setattr(Path, "open", lambda *a, **kw: (_ for _ in ()).throw(OSError()))
    assert main(["report", str(path)]) == 1


def test_bad_row_and_repeated_label(tmp_path):
    path = tmp_path / "test.json"
    data = demo().as_dict()
    data["items"].append(data["items"][0])
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidReport):
        load_report(path)
    data["items"] = [None]
    path.write_text(json.dumps(data))
    with pytest.raises(InvalidReport):
        load_report(path)


def test_summary_alone_needs_no_files(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["demo"]) == 0
    assert "12 observations" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())
