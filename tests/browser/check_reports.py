"""Optional Playwright checks. Only generated, fictional HTML is ever served."""

import argparse
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import Status, carry_forward
from logondigest.demo import demo, later_demo
from logondigest.reporting.changes import write_comparison
from logondigest.reporting.large import write_html
from logondigest.reporting.pages import PAGE_SIZE

TODAY = date(2026, 12, 31)
ORIGIN = "https://review.invalid/"
OWNER = 'Studio & "Ops" <sample>'
LAST = "Équipe </template><script>alert(1)</script>"


def fixtures(root: Path, size: int) -> None:
    initial = demo()
    write_html(root / "review.html", initial)
    changes = compare(initial, later_demo())
    tracking = carry_forward(changes)
    uid = f"{1:032x}"
    tracking.items[uid] = replace(
        tracking.items[uid],
        owner=OWNER,
        status=Status.RESOLVED,
        justification="Previously confirmed",
        next_review="2026-01-15",
    )
    regression = compare(later_demo(), initial)
    write_comparison(
        root / "follow.html", regression, "fr", carry_forward(regression, tracking), as_of=TODAY
    )

    # All rows belong to one group. Test the final page even if it is not full.
    sample = initial.items[0]
    rows = tuple(
        replace(sample, resource_id=f"{i:032x}", label=LAST if i == size else f"Studio {i}")
        for i in range(1, size + 1)
    )
    audit = replace(initial, items=rows)
    changes = compare(audit, audit)
    tracking = carry_forward(changes)
    last = f"{size:032x}"
    tracking.items[last] = replace(
        tracking.items[last], owner=OWNER, status=Status.REVIEW, next_review="2026-12-30"
    )
    # Exercise the free-text owner control for high-cardinality registers.
    for i in range(1, 502):
        tracking.items[f"{i:032x}"] = replace(tracking.items[f"{i:032x}"], owner=f"Team {i}")
    with TemporaryDirectory(dir=root) as work:
        write_comparison(Path(work) / "large.html", changes, tracking=tracking, as_of=TODAY)
        with ZipFile(Path(work) / "large.html.zip") as archive:
            archive.extractall(root)


def inline(page: Page, base: str) -> None:
    page.goto(base + "review.html")
    expect(page.locator("#matches")).to_have_text("12 / 12")
    page.locator("label[for=indeterminate]").click()
    page.locator(".type-filter select").select_option("object")
    expect(page.locator("#matches")).to_have_text("No matches")
    page.locator("#clear").click()
    page.locator("#query").fill("studio")
    expect(page.locator("#matches")).to_have_text("3 / 12")
    expect(page.locator(".meter")).to_contain_text("9/12")
    page.locator("details[open] .copy").click()
    expect(page.locator("details[open] .copy")).to_have_text("Copied")
    assert page.evaluate("window.copied") == f"{1:032x}"
    page.evaluate(
        "() => { navigator.clipboard.writeText = async () => { throw Error('unavailable'); }; }"
    )
    page.locator("details[open] .copy").click()
    expect(page.locator("details[open] .copy")).to_have_text("Selected · Ctrl/Cmd+C")
    assert page.evaluate("window.getSelection().toString()") == f"{1:032x}"
    page.goto(base + "follow.html")
    page.locator("#owner").select_option(label=OWNER)
    page.locator("#status").select_option("needs_review")
    page.locator("#due").select_option("overdue")
    expect(page.locator("#matches")).to_have_text("1 / 13")
    expect(page.locator("details:visible")).to_have_count(1)
    page.locator("details:visible summary").click()
    expect(page.locator("details:visible .record")).to_contain_text("Résolu")
    page.locator("#due").select_option("today")
    expect(page.locator("#matches")).to_have_text("Aucun résultat")
    page.locator("#clear").click()
    expect(page.locator("details:visible")).to_have_count(13)


def large(page: Page, base: str, size: int) -> None:
    page.goto(base + "large.html")
    expect(page.locator("details")).to_have_count(0)
    page.locator(".change-link").click()
    number = min(200, (size + PAGE_SIZE - 1) // PAGE_SIZE)
    jump = page.locator("#page-number")
    jump.fill("0")
    jump.press("Enter")
    assert not jump.evaluate("field=>field.validity.valid")
    jump.fill(str(number))
    jump.press("Enter")
    expect(page).to_have_url(re.compile(f"/page-{number:05d}-"))
    expect(page.locator("details").first).to_have_attribute(
        "data-row", f"{(number - 1) * PAGE_SIZE + 1:032x}"
    )
    page.locator(".search-link").click()
    expect(page.locator("#matches")).to_have_text(f"{size} / {size}")
    expect(page.locator("#hits a")).to_have_count(50)
    page.locator("#more input").fill(str((size + 49) // 50))
    page.locator("#more input").press("Enter")
    expect(page.locator("#hits a").last).to_contain_text(LAST)
    page.locator("input#owner").fill("STUDIO")
    page.locator("#due").select_option("overdue")
    page.locator("#status").select_option("in_review")
    expect(page.locator("#matches")).to_have_text(f"1 / {size}")
    page.locator("#clear").click()
    last = f"{size:032x}"
    page.locator("#query").fill(last)
    expect(page.locator("#matches")).to_have_text(f"1 / {size}")
    expect(page.locator("#hits a")).to_contain_text(LAST)
    page.locator("#hits a").click()
    expect(page.locator("details[open]")).to_have_attribute("data-row", last)
    expect(page.locator("details[open] code")).to_have_text(last)
    page.locator(".return-home").click()
    expect(page).to_have_url(re.compile("/overview-"))


def exercise(browser: Browser, root: Path, size: int, direct: bool, js: bool) -> None:
    # WebKit's offline emulation also rejects local file URLs. All network
    # requests are intercepted below, independently of browser emulation.
    page = browser.new_page(offline=browser.browser_type.name != "webkit", java_script_enabled=js)
    page.set_default_timeout(15000)
    failures = []
    page.on("pageerror", lambda error: failures.append(str(error)))
    page.on("console", lambda msg: failures.append(msg.text) if msg.type == "error" else None)
    page.on("dialog", lambda dialog: (failures.append(dialog.message), dialog.dismiss()))

    def local(route: Route) -> None:
        url = route.request.url
        target = (root / unquote(urlsplit(url).path.lstrip("/"))).resolve()
        if (
            url.startswith(ORIGIN)
            and target.is_relative_to(root)
            and target.is_file()
            and target.suffix == ".html"
        ):
            route.fulfill(path=target, content_type="text/html; charset=utf-8")
        else:
            failures.append(url)
            route.abort()

    if direct:
        base = root.as_uri() + "/"
        page.on("request", lambda r: failures.append(r.url) if not r.url.startswith(base) else None)
        page.route(re.compile("^https?://"), lambda route: route.abort())
    else:
        page.route("**/*", local)
        base = ORIGIN
    if js:
        # Keep test IDs off the operating system clipboard.
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',
            {value:{writeText: async value => {window.copied=value;}}});""")
        inline(page, base)
        large(page, base, size)
    else:
        page.goto(base + "large.html")
        page.locator(".search-link").click()
        expect(page.locator("#query")).not_to_be_visible()
        page.locator(".all-pages a").last.click()
        page.locator("summary").last.click()
        expect(page.locator("details[open] code")).to_have_text(f"{size:032x}")
        page.goto(base + "review.html")
        page.locator("label[for=potential]").click()
        expect(page.locator("details:visible")).to_have_count(3)

    page.locator(".theme").click()
    for width in (320, 390, 768, 1025, 1366):
        page.set_viewport_size({"width": width, "height": 864})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.close()
    assert not failures, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit"], default="chromium")
    parser.add_argument("--executable", help="Optional system browser executable")
    parser.add_argument("--rows", type=int, default=10_001)
    parser.add_argument(
        "--file",
        action="store_true",
        help="Open file URLs directly instead of intercepting all requests",
    )
    options = parser.parse_args()
    if not 10_000 < options.rows <= 100_000:
        parser.error("--rows must be between 10001 and 100000")
    with TemporaryDirectory() as work, sync_playwright() as pw:
        root = Path(work).resolve()
        fixtures(root, options.rows)
        browser = getattr(pw, options.browser).launch(executable_path=options.executable)
        for enabled in (True, False):
            exercise(browser, root, options.rows, options.file, enabled)
            print(
                f"{options.browser} {browser.version} · {options.rows} rows · JavaScript {enabled} · OK",
                flush=True,
            )
        browser.close()


if __name__ == "__main__":
    main()
