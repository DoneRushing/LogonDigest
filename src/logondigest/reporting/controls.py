"""Shared controls for offline search, page jumps and selectable evidence IDs."""

import base64
import hashlib
import json
from collections.abc import Iterator
from functools import lru_cache
from html import escape
from importlib.resources import files

from ..comparison.tracking import Due, Status
from .pages import Navigation

STATUSES = {
    Status.OPEN: ("Open", "Ouvert"),
    Status.REVIEW: ("In review", "En cours"),
    Status.RESOLVED: ("Resolved", "Résolu"),
    Status.ACCEPTED: ("Accepted", "Accepté"),
    Status.REVALIDATE: ("Needs review", "À revalider"),
}
DEADLINES = {
    Due.OVERDUE: ("Overdue", "En retard"),
    Due.TODAY: ("Due today", "Aujourd’hui"),
    Due.UPCOMING: ("Upcoming", "À venir"),
    Due.UNSCHEDULED: ("No date", "Sans date"),
}
# Within each group, every PAGE_SIZE rows map to the next numbered file.
SearchRow = tuple[str, ...]


@lru_cache(maxsize=1)
def assets() -> tuple[str, str, str]:
    package = files("logondigest.reporting")
    style = package.joinpath("controls.css").read_text(encoding="utf-8")
    style += package.joinpath("views.css").read_text(encoding="utf-8")
    script = package.joinpath("controls.js").read_text(encoding="utf-8")
    # Only the shipped program can execute. No report data is interpolated into it.
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    policy = (
        "default-src 'none'; style-src 'unsafe-inline'; "
        f"script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    )
    return style, policy, f"<script>{script}</script>"


def copy_id(uid: str, fr: bool) -> str:
    label = "Copier l’identifiant" if fr else "Copy ID"
    return (
        f'<span class="copy-id"><code dir="ltr">{escape(uid)}</code>'
        f'<button type="button" class="copy" hidden>{label}</button></span>'
    )


def filters(fr: bool, tracked: bool) -> str:
    locale = int(fr)
    placeholder = "Ressource ou identifiant" if fr else "Resource or ID"
    search = "Rechercher" if fr else "Search"
    reset = "Effacer" if fr else "Reset"
    selectors = ""
    if tracked:
        any_label = "Tous" if fr else "All"
        owner = "Responsable" if fr else "Owner"
        selectors = f'<label>{owner}<select id="owner"><option value="">{any_label}</option></select></label>'
        for key, title, labels in (
            ("status", "Statut" if fr else "Status", STATUSES),
            ("due", "Échéance" if fr else "Deadline", DEADLINES),
        ):
            options = "".join(
                f'<option value="{code.value}">{names[locale]}</option>'
                for code, names in labels.items()
            )
            selectors += f'<label>{title}<select id="{key}"><option value="">{any_label}</option>{options}</select></label>'
    return f"""<div class="tools" id="tools" hidden>
<label class="query">{search}<input type="search" id="query" placeholder="{placeholder}" autocomplete="off" spellcheck="false"></label>
{selectors}<button type="button" id="clear">{reset}</button>
<output id="matches" aria-live="polite"></output></div>"""


def jump(nav: Navigation, fr: bool) -> str:
    group = nav.active
    if not group or group.pages < 2:
        return ""
    label = "Aller à la page" if fr else "Go to page"
    return f"""<div class="jump" data-start="{group.start}" hidden>
<label for="page-number">{label}</label>
<input id="page-number" type="number" min="1" max="{group.pages}" required value="{nav.number}">
<span>/ {group.pages}</span><button type="button">{"Aller" if fr else "Go"}</button></div>"""


def search_links(nav: Navigation, fr: bool) -> str:
    find = "Rechercher dans tout le rapport" if fr else "Search all resources"
    pages = "Toutes les pages" if fr else "All pages"
    return f"""<div class="page-tools">
<a class="search-link" href="{nav.index}"><svg class="icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="10" cy="10" r="6.8"/><path d="M15 15l6 6"/></svg>{find}</a><a href="{nav.index}#pages">{pages}</a>{jump(nav, fr)}</div>"""


def _catalog(rows: Iterator[SearchRow]) -> str:
    """Store each repeated filename, description and review tuple only once."""
    descriptions: dict[str, int] = {}
    pages: dict[str, int] = {}
    reviews: dict[tuple[str, ...], int] = {}
    records: list[list[str | int]] = []
    for uid, name, evidence, file, *fields in rows:
        record: list[str | int] = [
            uid,
            name,
            descriptions.setdefault(evidence, len(descriptions)),
            pages.setdefault(file, len(pages)),
        ]
        if fields:
            record.append(reviews.setdefault(tuple(fields), len(reviews)))
        records.append(record)
    data = {
        "rows": records,
        "evidence": list(descriptions),
        "files": list(pages),
        "reviews": list(reviews),
    }
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def search_index(nav: Navigation, rows: Iterator[SearchRow], fr: bool, tracked: bool) -> str:
    """A separate inert index keeps the summary small and works on file://."""
    title = "Toutes les pages" if fr else "All pages"
    text = (
        "La recherche locale nécessite JavaScript. Les pages sont accessibles ci-dessous."
        if fr
        else "Local search needs JavaScript. Browse the pages below."
    )
    pages = []
    for group in nav.groups:
        links = "".join(
            f'<a href="{nav.link(group, page)}">{page}</a>' for page in range(1, group.pages + 1)
        )
        pages.append(
            f'<section><h3>{escape(group.label)}</h3><div class="all-pages">{links}</div></section>'
        )
    data = _catalog(rows)
    return f"""{filters(fr, tracked)}
<noscript><p>{text}</p></noscript>
<template id="catalog">{escape(data, quote=False)}</template>
<div id="hits" hidden></div>
<nav id="more" class="pager" aria-label="Pagination" hidden></nav>
<section id="pages"><h2>{title}</h2>{"".join(pages)}</section>"""
