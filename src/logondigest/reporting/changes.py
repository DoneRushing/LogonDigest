"""Static, localized comparison reports. Manual review notes are opt-in."""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from datetime import date
from html import escape
from pathlib import Path

from ..comparison.changes import Change, Comparison, Kind
from ..comparison.tracking import Decision, Due, Status, Tracking
from ..models import Reason
from . import controls
from .files import write_text
from .folio import document, totals
from .html import _icon
from .labels import GUIDANCE, MESSAGES
from .pages import INLINE_LIMIT, PAGE_SIZE, Group, Navigation, groups, publish

LABELS = {
    Kind.VERIFY: ("Correction to confirm", "Correction à confirmer"),
    Kind.UNVERIFIABLE: ("Verification impossible", "Vérification impossible"),
    Kind.SCOPE: ("Scope to review", "Périmètre à vérifier"),
    Kind.NEW: ("New resource", "Nouvelle ressource"),
    Kind.CHANGED: ("Evidence changed", "Constat modifié"),
    Kind.UNCHANGED: ("Unchanged", "Aucun changement"),
}
STEPS = {
    Kind.VERIFY: (
        "Confirm the change with the owner before closing the review.",
        "Confirmez la modification avec le responsable avant de clôturer le suivi.",
    ),
    Kind.UNVERIFIABLE: (
        "Obtain readable evidence before drawing a conclusion.",
        "Obtenez des preuves exploitables avant de conclure.",
    ),
    Kind.SCOPE: (
        "Check why the resource is missing from the later audit.",
        "Vérifiez pourquoi la ressource ne figure plus dans le second audit.",
    ),
    Kind.NEW: (
        "Check whether the review scope expanded.",
        "Vérifiez si le périmètre a été élargi.",
    ),
    Kind.CHANGED: (
        "Review the new observation with the owner.",
        "Vérifiez le nouveau constat avec le responsable.",
    ),
    Kind.UNCHANGED: (
        "The same finding was recorded. The underlying ACL may still have changed.",
        "Le constat est identique. L’ACL sous-jacente peut avoir changé.",
    ),
}


def _finding(reason: Reason | None, locale: int) -> str:
    if reason is None:
        return "Hors de cet audit" if locale else "Outside this audit"
    return GUIDANCE[reason][locale][0]


def _row(
    change: Change, decision: Decision | None, locale: int, expanded: bool, today: date
) -> str:
    fr = bool(locale)
    uid = escape(change.resource_id)
    info = f"<div><dt>ID</dt><dd>{controls.copy_id(change.resource_id, fr)}</dd></div>"
    badge = ""
    attrs = ""
    attention = ""
    if decision:
        due = decision.due(today)
        attrs = (
            f' data-owner="{escape(decision.owner)}" data-status="{decision.status.value}"'
            f' data-due="{due.value}" data-date="{decision.next_review}"'
        )
        badge = controls.STATUSES[decision.status][locale]
        fields = [
            ("Responsable" if fr else "Owner", decision.owner),
            ("Prochaine revue" if fr else "Next review", decision.next_review),
            ("Justification", decision.justification),
        ]
        if decision.previous_status:
            fields.append(
                (
                    "Décision précédente" if fr else "Previous decision",
                    controls.STATUSES[decision.previous_status][locale],
                )
            )
        if due in (Due.OVERDUE, Due.TODAY):
            badge += f"<small>{controls.DEADLINES[due][locale]}</small>"
        if decision.status is Status.REVALIDATE or due is Due.OVERDUE:
            attention = " attention"
        info += "".join(
            f'<div><dt>{label}</dt><dd dir="auto">{escape(value) or "—"}</dd></div>'
            for label, value in fields
        )
    scope = change.scope.value
    earlier = "Avant" if fr else "Before"
    later = "Après" if fr else "After"
    return f"""<details class="change" id="row-{uid}" data-row="{uid}"{attrs}{" open" if expanded else ""}>
<summary>
<span class="resource"><strong dir="auto">{escape(change.label)}</strong>
<span class="scope">{_icon(scope)}{MESSAGES[scope][locale]}</span></span>
<span class="before"><small>{earlier}</small>{_finding(change.before, locale)}</span>
<span class="direction" aria-hidden="true">→</span>
<span class="after"><small>{later}</small>{_finding(change.after, locale)}</span>
<span class="decision{attention}">{badge}</span>{_icon("chevron")}
</summary><dl class="record">{info}</dl></details>"""


def write_comparison(
    path: Path,
    result: Comparison,
    lang: str = "en",
    tracking: Tracking | None = None,
    *,
    as_of: date | None = None,
) -> None:
    today = as_of or date.today()
    fr = lang == "fr"
    locale = int(fr)
    labels = {kind.value: LABELS[kind][locale] for kind in Kind}
    grouped: dict[str, list[Change]] = defaultdict(list)
    for item in result.items:
        grouped[item.kind.value].append(item)
    counts = result.counts
    scope = counts[Kind.NEW] + counts[Kind.SCOPE]
    changed = len(result.items) - scope - counts[Kind.UNCHANGED]
    overlap = result.overlap.replace(".", ",").replace("%", " %") if fr else result.overlap
    shared = "Recouvrement" if fr else "Overlap"
    notes = [result.scope_note(fr)]
    metrics = totals(
        [
            ("Ressources" if fr else "Resources", str(len(result.items))),
            ("Constats modifiés" if fr else "Changed findings", str(changed)),
            ("Écarts de périmètre" if fr else "Scope differences", str(scope)),
            (shared, overlap),
        ]
    )
    timeline = result.scope_summary(fr)
    subtitle = (
        "Les ressources sont rapprochées par identifiant stable. Ouvrez une ligne pour voir son identifiant."
        if fr
        else "Resources are matched by stable ID. Open a row to see its identifier."
    )
    if tracking:
        subtitle = (
            "Une décision clôturée est à revalider si le constat change. Ouvrez une ligne pour voir la décision."
            if fr
            else "Closed decisions need review when the evidence changes. Open a row to see the decision."
        )
        date_label = "Date de référence" if fr else "Review date"
        timeline.append(f"{date_label} · {today.isoformat()}")
        notes.append(tracking.alerts(result, today, fr))
    metrics += (
        '<div class="timeline">'
        + "".join(f"<span>{escape(part)}</span>" for part in timeline)
        + "</div>"
    )
    guide = (
        "Le recouvrement est la part de ressources communes parmi toutes les ressources distinctes des deux audits. Un changement d’ACL ne prouve pas une correction. Vérifiez les accès effectifs séparément."
        if fr
        else "Overlap is the share of distinct resources found in both audits. Scope differences count those seen only once. An ACL change alone cannot confirm a fix. Verify effective access separately."
    )

    def section(group: Group, rows: Sequence[Change], expand: bool) -> str:
        step = STEPS[Kind(group.code)][locale]
        head = f"<h2>{group.label} <span>{group.count}</span></h2>" if expand else ""
        details = "".join(
            _row(
                item,
                tracking.items[item.resource_id] if tracking else None,
                locale,
                expand and i == 0 and group == table[0],
                today,
            )
            for i, item in enumerate(rows)
        )
        return f"""<section class="changes" id="{group.code}">
{head}<p>{step}</p><div class="change-list">{details}</div></section>"""

    def catalog(nav: Navigation) -> Iterator[controls.SearchRow]:
        for group in nav.groups:
            for index, row in enumerate(grouped[group.code]):
                before = _finding(row.before, locale)
                after = _finding(row.after, locale)
                scope_name = MESSAGES[row.scope.value][locale]
                evidence = f"{scope_name} · {group.label} · {before} → {after}"
                file = nav.link(group, index // PAGE_SIZE + 1)
                entry = (row.resource_id, row.label, evidence, file)
                if tracking:
                    d = tracking.items[row.resource_id]
                    yield (*entry, d.owner, d.status.value, d.due(today).value, d.next_review)
                else:
                    yield entry

    def screen(nav: Navigation, selected: Sequence[Change]) -> str:
        if nav.search:
            content = controls.search_index(nav, catalog(nav), fr, tracking is not None)
        elif nav.active:
            back = "Vue d’ensemble" if fr else "Overview"
            content = f'<a class="return-home" href="{nav.home}">← {back}</a>'
            content += section(nav.active, selected, False)
        elif nav.entry:
            content = '<section class="changes">'
            for group in nav.groups:
                step = STEPS[Kind(group.code)][locale]
                content += f"""<a class="change-link" href="{nav.link(group)}">
<span><strong>{group.label}</strong><small>{step}</small></span>
<b>{group.count}</b>{_icon("chevron")}</a>"""
            content += "</section>"
        elif nav.groups:
            content = controls.filters(fr, tracking is not None)
            content += "".join(section(g, grouped[g.code], True) for g in nav.groups)
        else:
            content = f"<p>{MESSAGES['no_data'][locale]}</p>"
        return document(
            nav,
            lang,
            result.synthetic,
            title="Comparaison des audits" if fr else "Audit comparison",
            filter_title="Évolutions" if fr else "Changes",
            subtitle=subtitle,
            metrics=metrics,
            content=content,
            guide=guide,
            notice=" ".join(filter(None, notes)),
            comparison=True,
        )

    table = groups(grouped, labels)
    if len(result.items) > INLINE_LIMIT:
        publish(path, grouped, labels, screen)
    else:
        write_text(path, screen(Navigation(table, ""), ()))
