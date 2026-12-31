import re
from dataclasses import replace
from urllib.parse import unquote

import pytest

from logondigest.cli import main
from logondigest.demo import demo
from logondigest.exceptions import AuditError
from logondigest.models import Collection
from logondigest.reporting import pages
from logondigest.reporting.large import write_html
from logondigest.validation import encode_report


def batch(n):
    rows = tuple(
        replace(demo().items[i % 12], label=f"Row <{i}>", resource_id=f"{i:032x}") for i in range(n)
    )
    return replace(demo(), items=rows)


def test_ten_thousand_rows_are_still_standalone(tmp_path):
    out = tmp_path / "review.html"
    write_html(out, batch(10_000))
    text = out.read_text()
    assert text.count("<details ") == 10_000
    assert 'type="radio"' in text
    assert list(tmp_path.iterdir()) == [out]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_large_pages_exactly_once_and_all_links_are_local(tmp_path, lang):
    out = tmp_path / "Équipe & #1.html"
    report = replace(batch(10_001), collection=Collection.PARTIAL, duplicates=2)
    write_html(out, report, lang)
    html = out.read_text(encoding="utf-8")
    assert html.count("<details ") == 0
    assert "10001" in html
    assert ("incomplète" if lang == "fr" else "Incomplete") in html
    assert ("en double" if lang == "fr" else "Duplicate") in html
    assert ("Filtrer par motif" if lang == "fr" else "Filter by reason") in html
    assert len(html.encode()) < 70_000
    folder = out.with_name(out.name + ".pages")
    files = sorted(folder.iterdir())
    assert len(files) >= 41
    assert any('rel="next"' in f.read_text(encoding="utf-8") for f in files)
    ids = []
    for f in [out, *files]:
        body = f.read_text(encoding="utf-8")
        assert "Row <" not in body
        assert "<script" not in body and "src=" not in body
        numbers = re.findall(r'<span class="index">(\d+)</span>', body)
        assert len(numbers) <= pages.PAGE_SIZE
        ids.extend(int(i) for i in numbers)
        for link in re.findall(r'href="([^"]+)"', body):
            if link.startswith("#"):
                assert f'id="{link[1:]}"' in body
            else:
                target = (f.parent / unquote(link)).resolve()
                assert target.is_relative_to(tmp_path.resolve()) and target.is_file()
    assert sorted(ids) == list(range(1, 10_002))


def test_publish_failure_leaves_previous_files_and_no_broken_index(tmp_path, monkeypatch):
    entry = tmp_path / "index.html"
    folder = tmp_path / "index.html.pages"
    folder.mkdir()
    with pytest.raises(AuditError):
        pages.publish(entry, {}, {}, lambda *_: "")
    folder.rmdir()

    def fail_after_one(nav, rows):
        if nav.number == 2:
            raise OSError
        return "fixture"

    with pytest.raises(OSError):
        pages.publish(entry, {"r": list(range(501))}, {"r": "example"}, fail_after_one)
    assert not folder.exists() and not entry.exists()

    def refuse(*a, **kw):
        raise PermissionError

    monkeypatch.setattr(type(entry), "mkdir", refuse)
    with pytest.raises(AuditError):
        pages.publish(entry, {}, {}, lambda *_: "")


def test_partial_is_visible_and_returns_failure(tmp_path, capsys):
    path = tmp_path / "audit.json"
    path.write_text(encode_report(replace(demo(), duplicates=3, collection=Collection.PARTIAL)))
    assert main(["report", str(path)]) == 1
    output = capsys.readouterr().out
    assert "partial" in output and "records: 3" in output
