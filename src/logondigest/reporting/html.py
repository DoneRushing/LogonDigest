"""Offline HTML with native disclosure controls and optional local search."""

from html import escape
from importlib.resources import files

from .. import __version__
from ..comparison import Counts, summarize
from ..models import Collection, Confidence, Observation, Report, Subject
from . import controls, views
from .labels import GUIDANCE, MESSAGES

# Keep the three verdicts in the same order in the filters and reading guide.
_LEVELS = (Confidence.POTENTIAL, Confidence.INDETERMINATE, Confidence.CONFIRMED)
_SEGMENT_LIMIT = 24


def _icon(name: str) -> str:
    return f'<svg class="icon {name}-icon" aria-hidden="true"><use href="#icon-{name}"/></svg>'


def row_id(item: Observation, number: int) -> str:
    """Only legacy rows need a reference local to this report."""
    return item.resource_id or f"legacy-{number:05d}"


def _row(
    item: Observation,
    number: int,
    locale: int,
    *,
    expanded: bool,
    review: views.Review | None = None,
) -> str:
    evidence, action = GUIDANCE[item.reason][locale]
    confidence = item.confidence.value
    scope = item.scope.value
    uid = row_id(item, number)
    reference = controls.copy_id(uid, bool(locale))
    if not item.resource_id:
        note = "Référence locale à ce rapport" if locale else "Local reference for this report only"
        reference += f"<small>{note}</small>"
    attrs = summary = record = ""
    if review:
        fr = bool(locale)
        decision = review.get(uid)
        attrs = views.row_attributes(decision, review.today)
        summary = views.assignment(decision, fr) + views.badge(decision, review.today, fr)
        record = f'<dl class="single-record">{views.fields(decision, fr)}</dl>' + views.history(
            decision, fr
        )
    return f"""<details class="{confidence} {scope}" id="row-{escape(uid)}" data-row="{escape(uid)}"{attrs}{" open" if expanded else ""}>
    <summary class="grid">
      <span class="index">{number:02d}</span>
      <strong dir="auto">{escape(item.label)}</strong>
      <span class="scope">{_icon(scope)}{MESSAGES[scope][locale]}</span>
      <span class="finding">{evidence}</span>
      <span class="status">{_icon(confidence)}{MESSAGES[confidence][locale]}</span>
      {summary}{_icon("chevron")}
    </summary>
    <div class="action">{_icon("return")}<b>{MESSAGES["next"][locale]}</b> {action}{reference}</div>{record}
  </details>"""


def _measure(label: str, counts: Counts, unavailable: str) -> str:
    # Exact segments avoid subpixel rounding. Bound the markup on large audits.
    if counts.total <= _SEGMENT_LIMIT:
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


def _meter(counts: Counts, coverage: str, assessed: str) -> str:
    # Each divider corresponds to one observation, including inconclusive checks.
    progress = 100 * counts.assessed / counts.total if counts.total else 0
    ticks = ""
    if 1 < counts.total <= _SEGMENT_LIMIT:
        ticks = "".join(
            f'<path d="M60 2v14" transform="rotate({360 * i / counts.total:.4f} 60 60)"/>'
            for i in range(counts.total)
        )
    ratio = f"{counts.assessed}/{counts.total} {assessed}" if counts.total else ""
    return f"""<div class="meter">
    <svg viewBox="0 0 120 120" aria-hidden="true">
      <circle cx="60" cy="60" r="52"/>
      <circle cx="60" cy="60" r="52" pathLength="100"
        stroke-dasharray="{progress:.6f} 100" transform="rotate(-90 60 60)"/>
      {ticks}
    </svg>
    <strong>{coverage}</strong><span>{ratio}</span>
  </div>"""


def _filters(totals: dict[str, Counts], text: dict[str, str]) -> tuple[str, str]:
    # Inputs precede both columns so plain CSS can filter rows even without :has().
    inputs, tabs = [], []
    for key in ("all", *(level.value for level in _LEVELS)):
        field = "total" if key == "all" else key
        values = {scope: getattr(counts, field) for scope, counts in totals.items()}
        empty = " ".join(f"no-{scope}" for scope, count in values.items() if not count)
        numbers = "".join(
            f'<span class="count {scope}">{count}</span>' for scope, count in values.items()
        )
        checked = " checked" if key == "all" else ""
        inputs.append(
            f'<input type="radio" name="filter" id="{key}" class="{empty}"'
            f' aria-controls="results"{checked}>'
        )
        tabs.append(
            f'<label for="{key}" class="tab {key}">{_icon(key)}{text[key]} {numbers}</label>'
        )
    return "".join(inputs), "".join(tabs)


def render(report: Report, lang: str = "en", review: views.Review | None = None) -> str:
    locale = {"en": 0, "fr": 1}[lang]
    text = {key: pair[locale] for key, pair in MESSAGES.items()}
    assets = files("logondigest.reporting")
    style = assets.joinpath("report.css").read_text(encoding="utf-8")
    extra_style, policy, script = controls.assets()
    mark = assets.joinpath("logo.svg").read_text(encoding="utf-8")
    icons = assets.joinpath("icons.svg").read_text(encoding="utf-8")
    counts = summarize(report)
    panels = views.single_panels(report, counts, lang == "fr", review)
    subtotals = {scope.value: summarize(report, scope) for scope in Subject}
    measures = "".join(
        _measure(text[key + "s"], value, text["unavailable"]) for key, value in subtotals.items()
    )
    inputs, filters = _filters({"both": counts, **subtotals}, text)
    rows = "".join(
        _row(item, i, locale, expanded=report.synthetic and i == 1, review=review)
        for i, item in enumerate(report.items, 1)
    )
    guide = "".join(
        f'<div class="{level.value}"><dt class="status">{_icon(level.value)}{text[level.value]}</dt>'
        f"<dd>{text[level.value + '_note']}</dd></div>"
        for level in _LEVELS
    )
    coverage = counts.coverage if counts.total else text["unavailable"]
    if lang == "fr":
        coverage = coverage.replace(".", ",").replace("%", " %")
    notices = []
    if report.collection is not Collection.COMPLETE:
        notices.append(text[report.collection.value])
    if report.duplicates:
        notices.append(text["duplicates"].format(count=report.duplicates))
    if report.ambiguous_records:
        notices.append(text["ambiguous"].format(count=report.ambiguous_records))
    notice = "".join(f'<p class="collection-note">{entry}</p>' for entry in notices)
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LogonDigest · {text["title"]}</title>
<style>{style}{extra_style}</style>
</head>
<body>
<main id="top">
{icons}
<input type="checkbox" role="switch" id="dark" aria-label="{text["theme"]}" aria-controls="report">
<div class="report" id="report">
  <header>
    <div class="brand">{mark}LogonDigest</div>
    <div class="toolbar">
      <span class="directory">{_icon("directory")}Active Directory</span>
      <span class="source">{text["demo" if report.synthetic else "local"]}</span>
      <a href="#guide">{_icon("guide")}<span>{text["guide"]}</span></a>
      <label class="theme" for="dark" title="{text["theme"]}">{_icon("moon")}{_icon("sun")}</label>
    </div>
  </header>
  <div class="layout">
    {inputs}
    <aside aria-label="{text["filter"]}">
      <div class="rail">
        <div class="filters"><h2>{text["items"]}</h2>{filters}</div>
        <section class="coverage">
          <h2>{text["coverage"]}</h2>
          {_meter(counts, escape(coverage), text["assessed"])}
          {measures}
        </section>
        <div class="version">LogonDigest <span>v{__version__}</span></div>
      </div>
    </aside>
    <article>
      {panels}
      <div class="intro">
        <div>
          <h1>{text["title"]}</h1>
          <p>{text["note"]}</p>
        </div>
        <label class="type-filter">
          {_icon("filter")}
          <select aria-label="{text["scope"]}" aria-controls="results">
            <option value="both">{text["both"]}</option>
            <option value="path">{text["paths"]}</option>
            <option value="object">{text["objects"]}</option>
          </select>
          {_icon("chevron")}
        </label>
      </div>
      {notice}{controls.filters(lang == "fr", review is not None)}
      <section id="results" class="ledger" aria-label="{text["items"]}" style="--digits:{len(str(counts.total))}">
        <div class="grid columns" aria-hidden="true">
          <span>#</span><span>{text["subject"]}</span><span>{text["type"]}</span>
          <span>{text["finding"]}</span><span>{text["confidence"]}</span>
        </div>
        {rows}
        <p class="empty" role="status">{text["empty" if counts.total else "no_data"]}</p>
      </section>
      <footer id="guide">
        <div class="guide-head"><h2>{text["guide"]}</h2><a href="#top">{text["back"]}{_icon("up")}</a></div>
        <dl>{guide}</dl>
        <p>{text["coverage_note"]}</p>
      </footer>
    </article>
  </div>
</div>
</main>
{script}
</body></html>
"""
