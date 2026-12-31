"""Optional Playwright checks. Only generated, fictional HTML is ever served."""

import argparse
import re
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, unquote, urlsplit
from zipfile import ZipFile

from playwright.sync_api import Browser, Page, Route, expect, sync_playwright

from logondigest.comparison.changes import compare
from logondigest.comparison.tracking import Status, carry_forward
from logondigest.demo import demo, later_demo
from logondigest.reporting.changes import write_comparison
from logondigest.reporting.large import write_html
from logondigest.reporting.pages import PAGE_SIZE
from logondigest.reporting.views import Review

TODAY = date(2026, 12, 31)
ORIGIN = "https://review.invalid/"
OWNER = 'Studio & "Ops" <sample>'
LAST = "Équipe </template><script>alert(1)</script>"
NOTE = "Previously confirmed"


def fixtures(root: Path, size: int) -> None:
    initial = demo()
    write_html(root / "review.html", initial)
    changes = compare(initial, later_demo())
    tracking = carry_forward(changes)
    uid = f"{1:032x}"
    tracking.update(
        uid,
        owner=OWNER,
        status=Status.RESOLVED.value,
        justification=NOTE,
        next_review="2026-01-15",
        on=date(2026, 1, 2),
    )
    regression = compare(later_demo(), initial)
    write_comparison(
        root / "follow.html",
        regression,
        "fr",
        carry_forward(regression, tracking, as_of=TODAY),
        as_of=TODAY,
    )
    single = compare(initial, initial)
    review = Review(carry_forward(single, tracking, as_of=TODAY), TODAY, single)
    write_html(root / "tracked.html", initial, review=review)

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

    # A separate, low-cardinality register exercises the owner dropdown. Alternate
    # owners so a stale, unfiltered list is visible even on page one.
    subset = replace(initial, items=rows[:10_001])
    comparison = compare(subset, subset)
    register = carry_forward(comparison)
    for i in range(1, 10_002, 2):
        key = f"{i:032x}"
        register.items[key] = replace(
            register.items[key], owner=OWNER, status=Status.REVIEW, next_review="2026-12-30"
        )
    write_comparison(root / "navigation.html", comparison, tracking=register, as_of=TODAY)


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
    assert "STUDIO" not in page.evaluate("JSON.stringify(history.state)")
    page.locator("#clear").click()
    last = f"{size:032x}"
    page.locator("#query").fill(last)
    expect(page.locator("#matches")).to_have_text(f"1 / {size}")
    expect(page.locator("#hits a")).to_contain_text(LAST)
    assert last not in page.evaluate("JSON.stringify(history.state)")
    page.locator("#hits a").click()
    expect(page.locator("details[open]")).to_have_attribute("data-row", last)
    expect(page.locator("details[open] code")).to_have_text(last)
    page.locator(".return-home").click()
    expect(page).to_have_url(re.compile("/overview-"))


def navigation(page: Page, base: str) -> None:
    page.goto(base + "navigation.html")
    page.locator("label[for=view-tracker]").click()
    page.locator(".theme").click()
    page.locator(".change-link").click()
    page.locator("#page-number").fill("3")
    page.locator("#page-number").press("Enter")
    expect(page).to_have_url(re.compile("/page-00003-"))
    expect(page.locator("#view-tracker")).to_be_checked()
    expect(page.locator("#dark")).to_be_checked()
    page.locator(".search-link").click()
    page.locator("#owner").select_option(label=OWNER)
    page.locator("#status").select_option("in_review")
    page.locator("#due").select_option("overdue")
    page.locator("#more input").fill("40")
    page.locator("#more input").press("Enter")
    first = f"{3901:032x}"

    def check_results() -> None:
        expect(page.locator("#dark")).to_be_checked()
        expect(page.locator("#view-tracker")).to_be_checked()
        expect(page.locator("#owner")).to_have_value("o:" + OWNER)
        expect(page.locator("#status")).to_have_value("in_review")
        expect(page.locator("#due")).to_have_value("overdue")
        expect(page.locator("#matches")).to_have_text("5001 / 10001")
        expect(page.locator("#more input")).to_have_value("40")
        expect(page.locator("#more [aria-current]")).to_have_text("40")
        expect(page.locator("#hits a").first).to_contain_text(first)
        expect(page.locator("#hits a").nth(1)).to_contain_text(f"{3903:032x}")
        assert parse_qs(urlsplit(page.url).query) == {"view": ["tracker"], "dark": ["1"]}
        assert OWNER not in str(page.evaluate("history.state"))

    check_results()
    page.locator("label[for=view-summary]").click()
    page.emulate_media(media="print")
    expect(page.locator("#hits")).not_to_be_visible()
    assert OWNER not in page.locator("body").inner_text()
    page.emulate_media(media="screen")
    page.locator("label[for=view-tracker]").click()
    check_results()
    page.locator("#hits a").first.click()
    expect(page.locator("#view-tracker")).to_be_checked()
    expect(page.locator("#dark")).to_be_checked()
    expect(page.locator("details[open]")).to_have_attribute("data-row", first)
    expect(page.locator("details[open]")).to_be_visible()
    page.go_back()
    check_results()
    page.reload()
    check_results()
    # Playwright may disable the back/forward cache. Exercise its pageshow path
    # explicitly, including silent form restoration with no change events.
    page.evaluate("""() => {
        document.querySelector('#owner').selectedIndex = 0;
        document.querySelector('#more input').value = '1';
        window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}));
    }""")
    check_results()
    page.locator("#clear").click()
    page.reload()
    expect(page.locator("#matches")).to_have_text("10001 / 10001")
    expect(page.locator("#more [aria-current]")).to_have_text("1")
    page.locator(".theme").click()


def views(page: Page, base: str) -> None:
    for file in ("tracked.html", "follow.html"):
        page.goto(base + file)
        expect(page.locator("#view-technical")).to_be_checked()
        expect(page.locator(".summary-view")).not_to_be_visible()
        scope = page.locator(".type-filter select")
        if file == "tracked.html":
            scope.select_option("path")
        page.locator("label[for=view-tracker]").click()
        expect(page.locator(".tracker-view")).to_be_visible()
        if file == "tracked.html":
            expect(scope).to_be_visible()
            expect(scope).to_have_value("path")
            expect(page.locator("details:visible")).to_have_count(6)
            scope.select_option("both")
            expect(page.locator("details:visible")).to_have_count(12)
        row = page.locator(f'details[data-row="{1:032x}"]')
        if row.get_attribute("open") is None:
            row.locator("summary").click()
        history = row.locator(".history")
        expect(history).to_be_visible()
        expect(history).to_contain_text(OWNER)
        expect(history).to_contain_text(NOTE)
        expect(history).to_contain_text("2026-01-02")
        expect(history).to_contain_text(TODAY.isoformat())
        for width in (320, 768, 1366):
            page.set_viewport_size({"width": width, "height": 864})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.locator("label[for=view-summary]").click()
        for medium in ("screen", "print"):
            page.emulate_media(media=medium)
            expect(page.locator(".summary-view")).to_be_visible()
            expect(page.locator(".summary-view table")).to_be_visible()
            expect(page.locator("details:visible")).to_have_count(0)
            text = page.locator("body").inner_text()
            for private in (NOTE, OWNER, "Studio shared folder", f"{1:032x}"):
                assert private not in text, (file, medium)
        page.emulate_media(media="screen")
        page.locator("label[for=view-technical]").click()
        expect(row).to_be_visible()
    page.goto(base + "review.html")
    page.locator("label[for=view-tracker]").click()
    expect(page.locator(".tracker-view")).to_contain_text("No tracking file attached")
    page.locator("label[for=view-technical]").click()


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
        navigation(page, base)
    else:
        page.goto(base + "large.html")
        page.locator(".search-link").click()
        expect(page.locator("#query")).not_to_be_visible()
        # A partial document already has a "last" link or row while Chromium
        # is still parsing. Wait for the advertised final page and resource.
        links = page.locator(".all-pages a")
        expect(links).to_have_count((size + PAGE_SIZE - 1) // PAGE_SIZE)
        links.last.click()
        last = page.locator("details").last
        expect(last).to_have_attribute("data-row", f"{size:032x}")
        last.locator("summary").click()
        expect(page.locator("details[open] code")).to_have_text(f"{size:032x}")
        page.goto(base + "review.html")
        page.locator("label[for=potential]").click()
        expect(page.locator("details:visible")).to_have_count(3)

    views(page, base)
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
