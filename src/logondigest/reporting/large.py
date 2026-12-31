"""Choose inline HTML through 10,000 rows, then a summary and private static pages."""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from html import escape
from pathlib import Path

from ..comparison import summarize
from ..models import Collection, Observation, Reason, Report, Subject
from . import controls, views
from .files import write_text
from .folio import document, totals
from .html import _icon, _row, render, row_id
from .labels import GUIDANCE, MESSAGES
from .pages import INLINE_LIMIT, PAGE_SIZE, Navigation, publish

Indexed = tuple[int, Observation]


def write_html(
    path: Path, report: Report, lang: str = "en", review: views.Review | None = None
) -> None:
    if len(report.items) <= INLINE_LIMIT:
        write_text(path, render(report, lang, review))
        return
    fr = lang == "fr"
    locale = int(fr)
    t = {k: v[locale] for k, v in MESSAGES.items()}
    rows: dict[str, list[Indexed]] = defaultdict(list)
    for i, item in enumerate(report.items, 1):
        rows[item.reason.value].append((i, item))
    counts = summarize(report)
    panels = views.single_panels(report, counts, fr, review)
    measures = [
        (t["items"], str(counts.total)),
        (
            t["coverage"],
            counts.coverage.replace(".", ",").replace("%", " %") if fr else counts.coverage,
        ),
    ]
    for scope in Subject:
        subtotal = summarize(report, scope)
        ratio = f"{subtotal.assessed}/{subtotal.total}" if subtotal.total else t["unavailable"]
        measures.append((t[scope.value + "s"], ratio))
    metrics = totals(measures)
    notes = []
    if report.collection is not Collection.COMPLETE:
        notes.append(t[report.collection.value])
    if report.duplicates:
        notes.append(t["duplicates"].format(count=report.duplicates))
    if report.ambiguous_records:
        notes.append(t["ambiguous"].format(count=report.ambiguous_records))
    order = [
        Reason.ALLOW,
        *[r for r in Reason if r not in {Reason.ALLOW, Reason.NO_MATCH}],
        Reason.NO_MATCH,
    ]
    labels = {r.value: GUIDANCE[r][locale][0] for r in order}
    filter_title = "Filtrer par motif" if fr else "Filter by reason"
    all_label = "Tous les motifs" if fr else "All reasons"
    columns = "".join(
        f"<span>{x}</span>" for x in ("#", t["subject"], t["type"], t["finding"], t["confidence"])
    )

    def catalog(nav: Navigation) -> Iterator[controls.SearchRow]:
        for group in nav.groups:
            for index, (number, item) in enumerate(rows[group.code]):
                evidence = " · ".join((t[item.scope.value], group.label, t[item.confidence.value]))
                entry = (
                    row_id(item, number),
                    item.label,
                    evidence,
                    nav.link(group, index // PAGE_SIZE + 1),
                )
                if review:
                    decision = review.get(entry[0])
                    yield (
                        *entry,
                        decision.owner,
                        decision.status.value,
                        decision.due(review.today).value,
                        decision.next_review,
                    )
                else:
                    yield entry

    def screen(nav: Navigation, selected: Sequence[Indexed]) -> str:
        if nav.search:
            subtitle = ""
            content = controls.search_index(nav, catalog(nav), fr, review is not None)
        elif nav.active:
            subtitle = (
                "Couverture du rapport complet. Résultats filtrés par motif."
                if fr
                else "Coverage is for the full report. Findings are filtered by reason."
            )
            content = f'<a class="return-home" href="{nav.home}">← {all_label}</a>'
            content += f'<section class="ledger" style="--digits:{len(str(counts.total))}" aria-label="{t["items"]}">'
            content += f'<div class="grid columns" aria-hidden="true">{columns}</div>'
            content += "".join(
                _row(item, i, locale, expanded=False, review=review) for i, item in selected
            )
            content += "</section>"
        else:
            subtitle = (
                "Choisissez un motif pour consulter les constats et les vérifications conseillées."
                if fr
                else "Choose a reason to review the findings and suggested next steps."
            )
            content = f'<section class="reasons"><h2>{all_label}</h2>'
            for group in nav.groups:
                entry = rows[group.code][0][1]
                category = entry.confidence.value
                action = GUIDANCE[entry.reason][locale][1]
                content += f"""<a class="reason-row {category}" href="{nav.link(group)}">
<span class="status">{_icon(category)}{t[category]}</span>
<span><strong>{escape(group.label)}</strong><small>{escape(action)}</small></span>
<b>{group.count}</b>{_icon("chevron")}</a>"""
            content += "</section>"
        return document(
            nav,
            lang,
            report.synthetic,
            panels=panels,
            title=t["title"],
            subtitle=subtitle,
            filter_title=filter_title,
            metrics=metrics,
            content=content,
            guide=t["coverage_note"] + " " + t["note"],
            notice=" ".join(notes),
        )

    publish(path, rows, labels, screen)
