"""Common offline navigation for large reviews and comparisons."""

from functools import lru_cache
from html import escape
from importlib.resources import files

from .. import __version__
from . import controls
from .html import _icon
from .labels import MESSAGES
from .pages import Navigation


@lru_cache(maxsize=2)
def _assets(comparison: bool) -> tuple[str, str, str]:
    assets = files("logondigest.reporting")
    sheets = ["report.css", "folio.css"]
    if comparison:
        sheets.append("changes.css")
    style = "\n".join(assets.joinpath(f).read_text(encoding="utf-8") for f in sheets)
    return (
        style,
        assets.joinpath("logo.svg").read_text(encoding="utf-8"),
        assets.joinpath("icons.svg").read_text(encoding="utf-8"),
    )


def totals(values: list[tuple[str, str]]) -> str:
    fields = "".join(
        f"<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>" for label, value in values
    )
    return f'<dl class="totals">{fields}</dl>'


def _pager(nav: Navigation, fr: bool) -> str:
    active = nav.active
    if not active:
        return ""
    n = nav.number
    last = active.pages
    parts = []
    if n > 1:
        parts.append(
            f'<a rel="prev" href="{nav.link(active, n - 1)}">← {"Précédente" if fr else "Previous"}</a>'
        )
    for i in sorted({1, last, *range(max(1, n - 2), min(last, n + 2) + 1)}):
        if i == n:
            parts.append(f'<strong aria-current="page">{i}</strong>')
        else:
            parts.append(f'<a href="{nav.link(active, i)}">{i}</a>')
    if n < last:
        parts.append(
            f'<a rel="next" href="{nav.link(active, n + 1)}">{"Suivante" if fr else "Next"} →</a>'
        )
    return f'<nav class="pager" aria-label="Pagination">{"".join(parts)}</nav>'


def document(
    nav: Navigation,
    lang: str,
    synthetic: bool,
    *,
    panels: str,
    title: str,
    subtitle: str,
    filter_title: str,
    metrics: str,
    content: str,
    guide: str,
    notice: str = "",
    comparison: bool = False,
) -> str:
    fr = lang == "fr"
    t = {k: v[int(fr)] for k, v in MESSAGES.items()}
    style, mark, icons = _assets(comparison)
    extra_style, policy, script = controls.assets()
    total = sum(group.count for group in nav.groups)
    home = "Vue d’ensemble" if fr else "Overview"
    links = []
    active = ' aria-current="page"' if nav.active is None and not nav.search else ""
    links.append(f'<a href="{nav.home}"{active}>{home}<span>{total}</span></a>')
    for group in nav.groups:
        active = ' aria-current="page"' if nav.active == group else ""
        links.append(
            f'<a href="{nav.link(group)}"{active}>{escape(group.label)}<span>{group.count}</span></a>'
        )
    page_title = title
    print_scope = ""
    reference = ""
    navigation = ""
    if nav.entry:
        reference = f'<p class="export-ref">Export · {nav.export_id}</p>'
        if not nav.search:
            navigation = controls.search_links(nav, fr)
            if not nav.active:
                guide += (
                    " Pour transférer le rapport, copiez le ZIP et extrayez-le en entier."
                    if fr
                    else " To move this report, copy the ZIP and extract it in full."
                )
        if nav.search:
            page_title = "Recherche globale" if fr else "Search all resources"
            subtitle = (
                "La recherche couvre toutes les pages. Sélectionnez une ligne pour ouvrir le détail."
                if fr
                else "Search across every page. Select a result to open the corresponding row."
            )
            print_scope = (
                "L’impression se limite à cette page de résultats."
                if fr
                else "Only this page of search results is printed."
            )
        elif nav.active:
            page_title = f"{nav.active.label} · {nav.number}/{nav.active.pages}"
            print_scope = (
                "L’impression comprend cette page de détail uniquement."
                if fr
                else "Printing includes this detail page only."
            )
        else:
            print_scope = (
                "L’impression comprend la synthèse uniquement."
                if fr
                else "Printing includes the summary only."
            )
    notice_html = f'<p class="collection-note">{escape(notice)}</p>' if notice else ""
    if print_scope:
        notice_html += f'<p class="print-scope">{escape(print_scope)}</p>'
    return f"""<!doctype html>
<html lang="{lang}"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>LogonDigest · {escape(page_title)}</title><style>{style}{extra_style}</style></head>
<body class="folio" data-export="{nav.export_id}"><main id="top">
{icons}
<input type="checkbox" role="switch" id="dark" aria-label="{t["theme"]}" aria-controls="report">
<div class="report" id="report">
<header>
<div class="brand">{mark}LogonDigest</div>
<div class="toolbar">
 <span class="directory">{_icon("directory")}{escape(title)}</span>
 <span class="source">{t["demo" if synthetic else "local"]}</span>
 <a href="#guide">{_icon("guide")}<span>{t["guide"]}</span></a>
 <label class="theme" for="dark" title="{t["theme"]}">{_icon("moon")}{_icon("sun")}</label>
</div></header>
<div class="layout">
<aside><div class="menu"><h2>{escape(filter_title)}</h2>
<nav aria-label="{escape(filter_title)}">{"".join(links)}</nav>
<div class="version">LogonDigest <span>v{__version__}</span></div></div></aside>
<article>
{panels}
<h1 class="page-title">{escape(page_title)}</h1>
<p class="subtitle">{escape(subtitle)}</p>
{metrics}{notice_html}{navigation}{content}{_pager(nav, fr)}
<footer id="guide"><div class="guide-head"><h2>{t["guide"]}</h2><a href="#top">{t["back"]}{_icon("up")}</a></div>
<p>{escape(guide)}</p>{reference}</footer>
</article></div></div></main>{script}</body></html>
"""
