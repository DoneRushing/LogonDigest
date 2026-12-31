"""Offline HTML with native disclosure controls and script-free filters."""

from html import escape
from importlib.resources import files

from .. import __version__
from ..comparison import Counts, summarize
from ..models import Confidence, Observation, Report, Subject
from .labels import GUIDANCE, MESSAGES

# Keep the three verdicts in the same order in the filters and reading guide.
_LEVELS = (Confidence.POTENTIAL, Confidence.INDETERMINATE, Confidence.CONFIRMED)


def _row(item: Observation, number: int, locale: int, *, expanded: bool) -> str:
    evidence, action = GUIDANCE[item.reason][locale]
    confidence = item.confidence.value
    scope = item.scope.value
    return f"""<details class="{confidence} {scope}"{" open" if expanded else ""}>
    <summary class="grid">
      <span class="index">{number:02d}</span>
      <strong dir="auto">{escape(item.label)}</strong>
      <span class="scope"><svg aria-hidden="true"><use href="#icon-{scope}"/></svg>{MESSAGES[scope][locale]}</span>
      <span class="finding">{evidence}</span>
      <span class="status">{MESSAGES[confidence][locale]}</span>
      <span class="toggle" aria-hidden="true"></span>
    </summary>
    <div class="action"><b>{MESSAGES["next"][locale]}</b> {action}</div>
  </details>"""


def _measure(label: str, counts: Counts, unavailable: str) -> str:
    # Exact segments avoid subpixel rounding. Bound the markup on large audits.
    if counts.total <= 24:
        bar = "<span></span>" * counts.assessed + '<span class="gap"></span>' * counts.indeterminate
    else:
        bar = f'<span style="flex:{counts.assessed}"></span>'
        bar += f'<span class="gap" style="flex:{counts.indeterminate}"></span>'
    ratio = f"{counts.assessed}/{counts.total}" if counts.total else unavailable
    return f"""<div class="measure">
    <span>{label}</span>
    <span class="bar" aria-hidden="true">{bar}</span>
    <span class="ratio">{ratio}</span>
  </div>"""


def _filters(totals: dict[str, Counts], text: dict[str, str]) -> str:
    tabs = []
    for key in ("all", *(level.value for level in _LEVELS)):
        field = "total" if key == "all" else key
        values = {scope: getattr(counts, field) for scope, counts in totals.items()}
        empty = " ".join(f"no-{scope}" for scope, count in values.items() if not count)
        numbers = "".join(
            f'<span class="count {scope}">{count}</span>' for scope, count in values.items()
        )
        checked = " checked" if key == "all" else ""
        tabs.append(
            f'<input type="radio" name="filter" id="{key}" class="{empty}"{checked}>'
            f'<label for="{key}" class="tab">{text[key]} {numbers}</label>'
        )
    return "".join(tabs)


def render(report: Report, lang: str = "en") -> str:
    locale = {"en": 0, "fr": 1}[lang]
    text = {key: pair[locale] for key, pair in MESSAGES.items()}
    assets = files("logondigest.reporting")
    style = assets.joinpath("report.css").read_text(encoding="utf-8")
    mark = assets.joinpath("logo.svg").read_text(encoding="utf-8")
    counts = summarize(report)
    subtotals = {scope.value: summarize(report, scope) for scope in Subject}
    measures = "".join(
        _measure(text[key + "s"], value, text["unavailable"]) for key, value in subtotals.items()
    )
    filters = _filters({"both": counts, **subtotals}, text)
    rows = "".join(
        _row(item, i, locale, expanded=report.synthetic and i == 1)
        for i, item in enumerate(report.items, 1)
    )
    guide = "".join(
        f'<div class="{level.value}"><dt class="status">{text[level.value]}</dt>'
        f"<dd>{text[level.value + '_note']}</dd></div>"
        for level in _LEVELS
    )
    ratio = f"{counts.assessed}/{counts.total}" if counts.total else ""
    coverage = counts.coverage if counts.total else text["unavailable"]
    if lang == "fr":
        coverage = coverage.replace(".", ",").replace("%", " %")
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LogonDigest · {text["title"]}</title>
<style>{style}</style>
</head>
<body id="top">
<svg class="icons" aria-hidden="true" xmlns="http://www.w3.org/2000/svg" width="0" height="0">
  <symbol id="icon-path" viewBox="0 0 20 20">
    <path d="M2 5a1 1 0 0 1 1-1h5l2 2h7a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1zM2 8.5h16"/>
  </symbol>
  <symbol id="icon-object" viewBox="0 0 20 20">
    <path d="M2.5 6 10 2l7.5 4v8L10 18l-7.5-4zM2.5 6 10 10l7.5-4M10 10v8"/>
  </symbol>
</svg>
<header>
  <div class="brand">{mark}LogonDigest <span>v{__version__}</span></div>
  <span class="source">{text["demo" if report.synthetic else "local"]}</span>
  <a href="#guide">{text["guide"]} <span aria-hidden="true">↓</span></a>
</header>
<main>
  <div class="intro">
    <div>
      <h1>{text["title"]}</h1>
      <p>{text["note"]}</p>
    </div>
    <section class="coverage">
      <h2>{text["coverage"]} <span class="ratio">{ratio}</span>
        <strong>{coverage}</strong></h2>
      {measures}
    </section>
  </div>
  <section class="review" aria-label="{text["items"]}">
    <fieldset>
      <legend>{text["filter"]}</legend>
      {filters}
      <label class="type-filter">
        <select aria-label="{text["scope"]}">
          <option value="both">{text["both"]}</option>
          <option value="path">{text["paths"]}</option>
          <option value="object">{text["objects"]}</option>
        </select>
      </label>
      <div class="ledger" style="--digits:{len(str(counts.total))}">
        <div class="grid columns" aria-hidden="true">
          <span>№</span><span>{text["subject"]}</span><span>{text["type"]}</span>
          <span>{text["finding"]}</span><span>{text["confidence"]}</span>
        </div>
        {rows}
        <p class="empty" role="status">{text["empty" if counts.total else "no_data"]}</p>
      </div>
    </fieldset>
  </section>
</main>
<footer id="guide">
  <div class="guide-head"><h2>{text["guide"]}</h2><a href="#top">{text["back"]} <span aria-hidden="true">↑</span></a></div>
  <dl>{guide}</dl>
  <p>{text["coverage_note"]}</p>
</footer>
</body></html>
"""
