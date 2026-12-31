"""Static, localized comparison reports. Manual review notes are opt-in."""

from collections import defaultdict
from collections.abc import Sequence
from html import escape
from pathlib import Path

from ..comparison.changes import Change, Comparison, Kind
from ..comparison.tracking import Decision, Status, Tracking
from ..models import Reason
from .files import write_text
from .folio import document, totals
from .html import _icon
from .labels import GUIDANCE, MESSAGES
from .pages import INLINE_LIMIT, Group, Navigation, groups, publish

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
        "The same evidence was recorded. Unverified checks can remain unchanged.",
        "Le constat est identique. Un contrôle peut rester impossible à vérifier.",
    ),
}
STATUSES = {
    Status.OPEN: ("Open", "Ouvert"),
    Status.REVIEW: ("In review", "En cours"),
    Status.RESOLVED: ("Resolved", "Résolu"),
    Status.ACCEPTED: ("Accepted", "Accepté"),
}


def _row(change: Change, decision: Decision | None, locale: int, expanded: bool) -> str:
    fr = bool(locale)

    def finding(reason: Reason | None) -> str:
        if reason is None:
            return "Hors de cet audit" if fr else "Outside this audit"
        return GUIDANCE[reason][locale][0]

    fields = [("ID", change.resource_id)]
    badge = ""
    if decision:
        badge = STATUSES[decision.status][locale]
        fields.extend(
            [
                ("Responsable" if fr else "Owner", decision.owner),
                ("Prochaine revue" if fr else "Next review", decision.next_review),
                ("Justification", decision.justification),
            ]
        )
    info = "".join(
        f'<div><dt>{label}</dt><dd dir="auto">{escape(value) or "—"}</dd></div>'
        for label, value in fields
    )
    scope = change.scope.value
    earlier = "Avant" if fr else "Before"
    later = "Après" if fr else "After"
    return f"""<details class="change"{" open" if expanded else ""}>
<summary>
<span class="resource"><strong dir="auto">{escape(change.label)}</strong>
<span class="scope">{_icon(scope)}{MESSAGES[scope][locale]}</span></span>
<span class="before"><small>{earlier}</small>{finding(change.before)}</span>
<span class="direction" aria-hidden="true">→</span>
<span class="after"><small>{later}</small>{finding(change.after)}</span>
<span class="decision">{badge}</span>{_icon("chevron")}
</summary><dl class="record">{info}</dl></details>"""


def write_comparison(
    path: Path,
    result: Comparison,
    lang: str = "en",
    tracking: Tracking | None = None,
) -> None:
    fr = lang == "fr"
    locale = int(fr)
    labels = {kind.value: LABELS[kind][locale] for kind in Kind}
    grouped: dict[str, list[Change]] = defaultdict(list)
    for item in result.items:
        grouped[item.kind.value].append(item)
    counts = result.counts
    scope = counts[Kind.NEW] + counts[Kind.SCOPE]
    changed = len(result.items) - scope - counts[Kind.UNCHANGED]
    metrics = totals(
        [
            ("Ressources" if fr else "Resources", str(len(result.items))),
            ("Constats modifiés" if fr else "Changed findings", str(changed)),
            ("Écarts de périmètre" if fr else "Scope differences", str(scope)),
            (LABELS[Kind.UNCHANGED][locale], str(counts[Kind.UNCHANGED])),
        ]
    )
    subtitle = (
        "Les ressources sont rapprochées par identifiant stable. Ouvrez une ligne pour voir son identifiant."
        if fr
        else "Resources are matched by stable ID. Open a row to see its identifier."
    )
    if tracking:
        subtitle = (
            "Le statut de suivi est saisi manuellement. Ouvrez une ligne pour consulter la décision."
            if fr
            else "Review statuses are recorded manually. Open a row to see the decision."
        )
    guide = (
        "Le périmètre regroupe les ressources apparues ou disparues. Un changement d’ACL ne prouve pas une correction. Vérifiez les accès effectifs séparément."
        if fr
        else "Scope differences count resources seen in one audit only. An ACL change alone cannot confirm a fix. Verify effective access separately."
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
            )
            for i, item in enumerate(rows)
        )
        return f"""<section class="changes" id="{group.code}">
{head}<p>{step}</p><div class="change-list">{details}</div></section>"""

    def screen(nav: Navigation, selected: Sequence[Change]) -> str:
        if nav.active:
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
            content = "".join(section(g, grouped[g.code], True) for g in nav.groups)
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
            comparison=True,
        )

    table = groups(grouped, labels)
    if len(result.items) > INLINE_LIMIT:
        publish(path, grouped, labels, screen)
    else:
        write_text(path, screen(Navigation(table, ""), ()))
