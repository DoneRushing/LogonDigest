import json
import os
import re
from dataclasses import replace
from datetime import date
from html import unescape
from urllib.parse import unquote
from zipfile import ZipFile

import pytest

from logondigest.cli import main
from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import Status, carry_forward
from logondigest.demo import demo
from logondigest.exceptions import AuditError
from logondigest.models import Collection, Reason
from logondigest.reporting import pages
from logondigest.reporting.changes import write_comparison
from logondigest.reporting.large import write_html
from logondigest.validation import encode_report


def batch(n):
    sample = demo()
    rows = tuple(
        replace(sample.items[i % len(sample.items)], label=f"Row <{i}>", resource_id=f"{i:032x}")
        for i in range(n)
    )
    return replace(sample, items=rows)


def test_ten_thousand_rows_are_still_standalone(tmp_path):
    out = tmp_path / "review.html"
    write_html(out, batch(10_000))
    text = out.read_text()
    assert text.count("<details ") == 10_000
    assert 'type="radio"' in text
    assert list(tmp_path.iterdir()) == [out]


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_large_pages_exactly_once_and_all_links_are_local(tmp_path, lang, assert_offline):
    out = tmp_path / "Équipe & #1.html"
    report = replace(
        batch(10_001), collection=Collection.PARTIAL, duplicates=2, ambiguous_records=3
    )
    write_html(out, report, lang)
    html = out.read_text(encoding="utf-8")
    assert html.count("<details ") == 0
    assert "10001" in html
    assert ("incomplète" if lang == "fr" else "Incomplete") in html
    assert ("en double" if lang == "fr" else "Duplicate") in html
    assert ("identité ambiguë" if lang == "fr" else "identities conflict") in html
    assert ("Filtrer par motif" if lang == "fr" else "Filter by reason") in html
    assert len(html.encode()) < 70_000
    folder = out.with_name(out.name + ".pages")
    files = sorted(folder.iterdir())
    assert len(files) >= 41
    with ZipFile(tmp_path / (out.name + ".zip")) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == sorted(
            f.relative_to(tmp_path).as_posix() for f in [out, *files]
        )
        for member in archive.namelist():
            assert archive.read(member) == (tmp_path / member).read_bytes()
    if os.name == "posix":
        assert (tmp_path / (out.name + ".zip")).stat().st_mode & 0o777 == 0o600
        assert folder.stat().st_mode & 0o777 == 0o700
    (index,) = folder.glob("search-*.html")
    catalog = read_catalog(index)
    assert len(catalog) == 10001
    assert {row[0] for row in catalog} == {item.resource_id for item in report.items}
    assert sorted(row[1] for row in catalog) == sorted(item.label for item in report.items)
    assert len({row[3] for row in catalog}) == len(list(folder.glob("page-*.html")))
    assert any('rel="next"' in f.read_text(encoding="utf-8") for f in files)
    ids = []
    for f in [out, *files]:
        body = f.read_text(encoding="utf-8")
        assert "Row <" not in body
        assert_offline(body)
        numbers = re.findall(r'<span class="index">(\d+)</span>', body)
        assert len(numbers) <= pages.PAGE_SIZE
        ids.extend(int(i) for i in numbers)
        for link in re.findall(r'href="([^"]+)"', body):
            if link.startswith("#"):
                assert f'id="{link[1:]}"' in body
            else:
                name, _, fragment = link.partition("#")
                target = (f.parent / unquote(name)).resolve()
                if fragment:
                    assert f'id="{fragment}"' in target.read_text(encoding="utf-8")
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
    assert not folder.exists() and not entry.exists() and not (tmp_path / "index.html.zip").exists()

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


def read_catalog(path):
    body = path.read_text(encoding="utf-8")
    data = json.loads(unescape(body.split('<template id="catalog">')[1].split("</template>")[0]))
    rows = []
    for uid, name, evidence, file, *review in data["rows"]:
        row = [uid, name, data["evidence"][evidence], data["files"][file]]
        if review:
            row.extend(data["reviews"][review[0]])
        rows.append(row)
    return rows


def test_identically_named_exports_cannot_mix_pages(tmp_path):
    # Exercise the actual CLI with two different datasets and identical counts.
    data = batch(10_001)
    audit = tmp_path / "input.json"
    copies = []
    for name in ("left", "right"):
        folder = tmp_path / name
        folder.mkdir()
        out = folder / "review.html"
        changed = tuple(replace(r, label=name + r.label) for r in data.items)
        audit.write_text(encode_report(replace(data, items=changed)))
        assert main(["report", str(audit), "--html", str(out)]) == 0
        pages_dir = folder / "review.html.pages"
        token = re.search(r'data-export="([a-f0-9]{32})"', out.read_text())[1]
        assert token != data.identity_space
        assert all(
            p.name.endswith(f"-{token}.html") and f"Export · {token}" in p.read_text()
            for p in pages_dir.iterdir()
        )
        copies.append((out, pages_dir, token))
    (a, folder_a, key_a), (b, folder_b, key_b) = copies
    assert key_a != key_b and a.read_bytes() != b.read_bytes()
    moved = folder_a.rename(tmp_path / "temp")
    folder_b.rename(folder_a)
    moved.rename(folder_b)
    for entry, folder, _ in copies:
        paths = [
            href
            for href in re.findall(r'href="([^"#]+)"', entry.read_text())
            if not href.startswith("#")
        ]
        assert paths and all(not (entry.parent / name).exists() for name in paths)
        # Even the return link of an orphaned detail must stay within its own export.
        detail = next(folder.glob("page-*.html")).read_text()
        home = re.search(r'class="return-home" href="([^"]+)"', detail)[1]
        assert (folder / home).is_file() and (folder / home).resolve().parent == folder.resolve()


@pytest.mark.parametrize("size", [10_000, 10_001])
def test_bad_destination_is_a_clean_error_on_either_side_of_threshold(
    size, tmp_path, capsys, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    audit = tmp_path / "a"
    audit.write_text(encode_report(batch(size)))
    assert main(["compare", "a", "a", "--html", ".", "--json", "out"]) == 1
    assert main(["report", "a", "--html", "."]) == 1
    err = capsys.readouterr().err
    assert err.count("Choose a local file path.") == 2 and "Traceback" not in err
    assert list(tmp_path.iterdir()) == [audit]


def test_zip_is_reserved_before_output(tmp_path):
    audit = tmp_path / "a"
    audit.write_text(encode_report(batch(10_001)))
    dest = tmp_path / "check.html"
    bundle = tmp_path / "check.html.zip"
    args = ["compare", str(audit), str(audit), "--html", str(dest)]
    assert main([*args, "--save-tracking", str(bundle)]) == 1
    assert not bundle.exists()
    bundle.write_text("existing")
    assert main(args) == 1
    assert bundle.read_text() == "existing" and not dest.exists()
    assert not (tmp_path / "check.html.pages").exists()
    assert main(["demo", "--html", str(tmp_path / "absent" / "report.html")]) == 1
    if os.name == "posix":
        with pytest.raises(AuditError, match="portable"):
            pages.bundle_paths(tmp_path / r"..\wrong.html")


def test_final_write_failure_rolls_back_only_files_this_export_created(tmp_path, monkeypatch):
    dest = tmp_path / "race.html"
    original = pages.write_text

    def race(path, text):
        if path == dest:
            path.write_text("someone else's file")
        original(path, text)

    monkeypatch.setattr(pages, "write_text", race)
    with pytest.raises(AuditError):
        pages.publish(dest, {"group": [1]}, {"group": "Test"}, lambda *_: "html")
    assert dest.read_text() == "someone else's file"
    assert list(tmp_path.iterdir()) == [dest]


def test_large_tracking_index_uses_safe_text_and_points_to_exact_rows(tmp_path, assert_offline):
    # Keep one group of 41 pages, including the final one-row page. A mix of
    # indeterminate and assessed items would split into two separate groups.
    sample = batch(10_001)
    data = replace(sample, items=tuple(replace(row, reason=Reason.ALLOW) for row in sample.items))
    changes = compare(data, data)
    register = carry_forward(changes)
    uid = changes.items[-1].resource_id
    owner = '</template><script>alert("owner")</script> & "Research"'
    register.items[uid] = replace(
        register.items[uid],
        owner=owner,
        status=Status.REVIEW,
        next_review="2026-02-13",
        justification="Do not duplicate this note in the index.",
    )
    out = tmp_path / "changes.html"
    write_comparison(out, changes, tracking=register, as_of=date(2026, 3, 1))
    folder = tmp_path / "changes.html.pages"
    (search,) = folder.glob("search-*.html")
    body = search.read_text()
    assert_offline(body)
    assert "Do not duplicate" not in body and "Overdue · 1" in body
    assert owner not in body
    catalog = read_catalog(search)
    assert len(catalog) == 10_001
    assert catalog[-1][0] == uid
    assert catalog[-1][4:] == [owner, "in_review", "overdue", "2026-02-13"]
    for i in (0, 249, 250, 9999, 10000):
        row = catalog[i]
        detail = (folder / row[3]).read_text()
        assert f'id="row-{row[0]}"' in detail
        assert f'<code dir="ltr">{row[0]}</code>' in detail
        assert_offline(detail)
    assert "Do not duplicate" in detail
    assert 'id="page-number" type="number" min="1" max="41"' in detail
    assert 'id="owner"' in body and 'id="due"' in body and 'id="status"' in body
    assert "2026-03-01" in out.read_text()
