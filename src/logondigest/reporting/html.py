"""Offline HTML with native disclosure controls and script-free filters."""

from html import escape
from importlib.resources import files

from .. import __version__
from ..comparison import summarize
from ..models import Confidence, Observation, Report, Subject
from .labels import GUIDANCE, MESSAGES


def _row(item: Observation, number: int, locale: int) -> str:
    evidence, action = GUIDANCE[item.reason][locale]
    confidence = item.confidence.value
    scope = item.scope.value
    return f"""<details class="{confidence}">
    <summary class="grid">
      <span class="index">{number:02d}</span>
      <strong>{escape(item.label)}</strong>
      <span class="scope">{MESSAGES[scope][locale]}</span>
      <span class="finding">{evidence}</span>
      <span class="status">{MESSAGES[confidence][locale]}</span>
      <span class="arrow" aria-hidden="true"></span>
    </summary>
    <div class="action"><b>{MESSAGES["next"][locale]}</b> {action}</div>
    </details>"""


def render(report: Report, lang: str = "en") -> str:
    locale = {"en": 0, "fr": 1}[lang]
    text = {key: pair[locale] for key, pair in MESSAGES.items()}
    assets = files("logondigest.reporting")
    style = assets.joinpath("report.css").read_text(encoding="utf-8")
    mark = assets.joinpath("mark.svg").read_text(encoding="utf-8")
    counts = summarize(report)
    categories = {
        Confidence.CONFIRMED.value: counts.confirmed,
        Confidence.POTENTIAL.value: counts.potential,
        Confidence.INDETERMINATE.value: counts.indeterminate,
    }
    stats = "".join(
        f'<div class="stat {name}"><span class="category">{text[name]}</span>'
        f"<strong>{count}</strong><span>{text[name + '_note']}</span></div>"
        for name, count in categories.items()
    )
    filters = "".join(
        f'<input type="radio" name="filter" id="{key}"'
        + (" checked" if key == "all" else "")
        + f'><label for="{key}">{text[key]} <span>{count}</span></label>'
        for key, count in {"all": counts.total, **categories}.items()
    )
    rows = "".join(_row(item, i, locale) for i, item in enumerate(report.items, 1))
    scope_totals = ""
    for scope in Subject:
        subtotal = summarize(report, scope)
        scope_totals += (
            f"<span>{text[scope.value + 's']} <b>{subtotal.assessed}/{subtotal.total}</b></span>"
        )
    coverage = counts.coverage
    if lang == "fr":
        coverage = coverage.replace(".", ",").replace("%", " %").replace("N/A", "N/D")
    bar = (
        f'<progress value="{counts.assessed}" max="{counts.total}"></progress>'
        if counts.total
        else ""
    )
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LogonDigest · {text["title"]}</title>
<style>{style}</style>
</head>
<body>
<header><div class="wrap line">
  <div class="brand">{mark}LogonDigest</div>
  <div class="stamp">{text["demo" if report.synthetic else "local"]}</div>
</div></header>
<main class="wrap">
  <div class="intro"><span class="eyebrow">{text["scope"]}</span>
    <h1>{text["title"]}</h1>
    <p>{text["note"]}</p>
  </div>
  <section class="summary" aria-label="{text["coverage"]}">
    <div class="coverage"><span class="category">{text["coverage"]}</span>
      <div class="rate">{coverage}<small>{counts.assessed}/{counts.total}</small></div>
      <div aria-hidden="true">{bar}</div>
      <div class="scope-totals">{scope_totals}</div>
    </div>{stats}
  </section>
  <section class="review">
    <h2>{text["items"]}</h2>
    <fieldset><legend>{text["filter"]}</legend>
      {filters}
      <div class="table">
        <div class="grid columns" aria-hidden="true">
          <span>#</span><span>{text["subject"]}</span><span>{text["type"]}</span>
          <span>{text["finding"]}</span><span>{text["confidence"]}</span>
        </div>
        {rows}
        <p class="empty">{text["empty"]}</p>
      </div>
    </fieldset>
  </section>
</main>
<footer class="wrap line"><span>LogonDigest · v{__version__}</span><span>{text["footer"]}</span></footer>
</body></html>
"""
