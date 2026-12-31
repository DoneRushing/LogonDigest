"""Report navigation and aggregate-only executive summaries for either export size."""

from collections import Counter
from dataclasses import dataclass
from datetime import date
from html import escape

from ..comparison import Counts, percentage, snapshot_id
from ..comparison.changes import Comparison, Kind
from ..comparison.tracking import Decision, Due, Status, Tracking
from ..exceptions import InvalidReport
from ..models import AuditContext, Report
from .controls import DEADLINES, STATUSES

_TABS = {
    "summary": ("Executive Summary", "Synthèse de direction"),
    "technical": ("Technical Review", "Revue technique"),
    "tracker": ("Remediation Tracker", "Suivi des corrections"),
}


def switches(fr: bool) -> str:
    fields = "".join(
        f'<input type="radio" name="view" id="view-{key}" value="{key}"'
        f"{' checked' if key == 'technical' else ''}>"
        f'<label for="view-{key}">{label[int(fr)]}</label>'
        for key, label in _TABS.items()
    )
    legend = "Vue du rapport" if fr else "Report view"
    return f'<fieldset class="view-switch"><legend>{legend}</legend>{fields}</fieldset>'


def provenance(context: AuditContext | None, fr: bool, side: str = "") -> str:
    if context is None:
        return ""
    mode = {
        "all": ("Paths and AD objects", "Chemins et objets AD"),
        "paths": ("Paths only", "Chemins seuls"),
        "objects": ("AD objects only", "Objets AD seuls"),
    }[context.mode][int(fr)]
    flags = ("désactivé", "activé") if fr else ("off", "on")
    files = "Contrôle des ACL de fichiers" if fr else "File ACLs"
    policies = "Contrôle des GPO" if fr else "GPO scripts"
    observed = side or ("Collecte" if fr else "Collected")
    return f"""<div class="provenance">
<b>{escape(observed)} · <time>{escape(context.observed_on)}</time></b><span>{mode}</span>
<span>{files} · {flags[context.file_acls]}</span>
<span>{policies} · {flags[context.policies]}</span>
<span>Source · <code>{escape(context.source_id)}</code></span></div>"""


def percent(value: str, fr: bool) -> str:
    return value.replace(".", ",").replace("%", " %").replace("N/A", "N/D") if fr else value


def fraction(n: int, total: int, fr: bool) -> str:
    value = escape(percent(percentage(n, total), fr))
    return f"{n}/{total} · {value}" if total else value


def _facts(pairs: list[tuple[str, str | int]]) -> str:
    cells = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in pairs)
    return f'<dl class="facts">{cells}</dl>'


@dataclass(frozen=True)
class Review:
    """A register already reconciled with the displayed observations."""

    register: Tracking
    today: date
    result: Comparison

    def __post_init__(self) -> None:
        self.register.validate_for(self.result)

    def get(self, uid: str) -> Decision:
        return self.register.items[uid]

    def metrics(self, fr: bool) -> tuple[str, str]:
        due: Counter[Due] = Counter()
        statuses: Counter[Status] = Counter()
        for row in self.result.items:
            decision = self.get(row.resource_id)
            due[decision.due(self.today)] += 1
            statuses[decision.status] += 1
        status_list = _facts([(STATUSES[s][int(fr)], statuses[s]) for s in Status])
        due_list = _facts([(DEADLINES[d][int(fr)], due[d]) for d in Due])
        return status_list, due_list


def _bar(name: str, counts: Counts, fr: bool) -> str:
    parts = "".join(
        f'<i class="seg-{code}" style="flex:{n}"></i>'
        for code, n in (
            ("allowed", counts.potential),
            ("unknown", counts.indeterminate),
            ("clear", counts.confirmed),
        )
    )
    return f"""<div class="snapshot-bar">
<b>{name}</b><span aria-hidden="true">{parts}</span>
<strong>{fraction(counts.assessed, counts.total, fr)}</strong></div>"""


def _breakdown(current: Counts, previous: Counts | None, fr: bool) -> str:
    label = "Couverture" if fr else "Coverage"
    after = "Après" if fr else "After"
    before = "Avant" if fr else "Before"
    bars = _bar(before, previous, fr) if previous else ""
    bars += _bar(after if previous else label, current, fr)
    measurements = [
        ("allowed", "Autorisation relevée" if fr else "Allow entry found", "potential"),
        ("unknown", "Indéterminé" if fr else "Indeterminate", "indeterminate"),
        (
            "clear",
            "Aucune autorisation correspondante" if fr else "No matching allow entry",
            "confirmed",
        ),
    ]
    heading = "Évolution des constats" if fr else "Finding trends"
    if not previous:
        heading = "Résultats de l’audit" if fr else "Audit findings"
    head = f"<th>{before}</th><th>{after}</th><th>Δ</th>" if previous else "<th>Total</th>"
    rows = []
    for code, name, key in measurements:
        n = getattr(current, key)
        cells = f"<td>{n}</td>"
        if previous:
            old = getattr(previous, key)
            delta = f"{n - old:+d}" if n != old else "0"
            cells = f"<td>{old}</td>{cells}<td>{delta}</td>"
        rows.append(f'<tr><th scope="row"><i class="seg-{code}"></i>{name}</th>{cells}</tr>')
    key_label = "Preuve dans l’ACL" if fr else "ACL evidence"
    return f"""<section class="breakdown"><h2>{heading}</h2>
{bars}<table><thead><tr><th>{key_label}</th>{head}</tr></thead>
<tbody>{"".join(rows)}</tbody></table></section>"""


def panels(
    current: Counts,
    fr: bool,
    *,
    pair: Comparison | None = None,
    review: Review | None = None,
) -> str:
    """Render once per export. Keep the executive panel free of individual decisions."""
    locale = int(fr)
    previous = pair.before_counts if pair else None
    if pair:
        counts = pair.counts
        primary = _facts(
            [
                ("Recouvrement" if fr else "Overlap", fraction(pair.common, len(pair.items), fr)),
                (
                    "Évaluables aux deux dates" if fr else "Assessed in both",
                    fraction(pair.jointly_assessed, pair.common, fr),
                ),
                (
                    "Toujours indéterminé" if fr else "Still indeterminate",
                    counts[Kind.PERSISTENT_UNKNOWN],
                ),
                ("Corrections à confirmer" if fr else "Fixes to confirm", counts[Kind.VERIFY]),
            ]
        )
        intro = (
            "Chaque barre couvre son audit entier. Les écarts de périmètre peuvent modifier les totaux. La couverture commune mesure les contrôles évaluables aux deux dates parmi les ressources communes."
            if fr
            else "Each bar covers one full audit. Scope changes can affect totals. Joint coverage counts shared resources assessable in both audits."
        )
    else:
        primary = _facts(
            [
                ("Ressources" if fr else "Observations", current.total),
                ("Contrôles évaluables" if fr else "Assessed", current.assessed),
                ("Couverture" if fr else "Coverage", escape(percent(current.coverage, fr))),
            ]
        )
        intro = (
            "La couverture mesure la part des contrôles évaluables. Comparez deux audits pour suivre les évolutions."
            if fr
            else "Coverage measures how many checks could be assessed. Compare two audits to see trends."
        )
    if review:
        status_list, due_list = review.metrics(fr)
        deadlines = "Échéances au" if fr else "Deadlines as of"
        deadlines_panel = f"<h2>{deadlines} {review.today.isoformat()}</h2>{due_list}"
        privacy = (
            "Le fichier complet contient les décisions privées. Partagez uniquement une impression vérifiée de cette vue."
            if fr
            else "The full file includes private decisions. Check the printed summary before sharing it."
        )
        tracker = (
            "Ouvrez une ligne pour consulter le responsable, la justification et l’historique. Les chiffres couvrent toute la sélection d’origine."
            if fr
            else "Open a row for the owner, rationale and decision history. Totals cover the full review."
        )
        tracking_body = f"<p>{tracker}</p>{status_list}"
        privacy = f'<p class="privacy-note">{privacy}</p>'
    else:
        info = "Aucun registre joint." if fr else "No tracking file attached."
        deadlines_panel = f'<p class="no-dates">{info}</p>'
        privacy = ""
        help_text = (
            "Utilisez --save-tracking avec un audit v2 complet pour créer un registre. Renseignez les décisions avec track puis ajoutez --tracking au rapport pour afficher le suivi."
            if fr
            else "Use --save-tracking with a complete v2 audit to start a register. Record decisions with track, then add --tracking to your report to show the history."
        )
        tracking_body = f"<p>{info} {help_text}</p>"
    return f"""{switches(fr)}
<section class="summary-view"><h1>{_TABS["summary"][locale]}</h1>
<p>{intro}</p>{primary}{_breakdown(current, previous, fr)}
{deadlines_panel}{privacy}</section>
<section class="tracker-view"><h1>{_TABS["tracker"][locale]}</h1>{tracking_body}</section>"""


def single_panels(report: Report, counts: Counts, fr: bool, review: Review | None) -> str:
    extra = ""
    if review:
        if (
            review.result.before_id != review.result.after_id
            or review.result.after_id != snapshot_id(report)
        ):
            raise InvalidReport("The register must be reconciled with this audit.")
        alerts = review.register.alerts(review.result, review.today, fr)
        if alerts:
            extra = f'<p class="collection-note">{escape(alerts)}</p>'
    return panels(counts, fr, review=review) + provenance(report.context, fr) + extra


def row_attributes(decision: Decision, today: date) -> str:
    return (
        f' data-owner="{escape(decision.owner)}" data-status="{decision.status.value}"'
        f' data-due="{decision.due(today).value}" data-date="{decision.next_review}"'
    )


def assignment(decision: Decision, fr: bool) -> str:
    owner = "Responsable" if fr else "Owner"
    unassigned = "Sans responsable" if fr else "Unassigned"
    next_date = "Prochaine revue" if fr else "Next review"
    return f"""<span class="assignment"><small>{owner}</small><bdi>{escape(decision.owner) or unassigned}</bdi></span>
<span class="assignment"><small>{next_date}</small>{decision.next_review or "—"}</span>"""


def badge(decision: Decision, today: date, fr: bool) -> str:
    due = decision.due(today)
    text = STATUSES[decision.status][int(fr)]
    if due in (Due.OVERDUE, Due.TODAY):
        text += f"<small>{DEADLINES[due][int(fr)]}</small>"
    attention = " attention" if decision.status is Status.REVALIDATE or due is Due.OVERDUE else ""
    return f'<span class="decision{attention}">{text}</span>'


def fields(decision: Decision, fr: bool) -> str:
    values = [
        ("Responsable" if fr else "Owner", decision.owner),
        ("Prochaine revue" if fr else "Next review", decision.next_review),
        ("Justification", decision.justification),
    ]
    if decision.previous_status:
        values.append(
            (
                "Décision précédente" if fr else "Previous decision",
                STATUSES[decision.previous_status][int(fr)],
            )
        )
    return "".join(
        f'<div><dt>{key}</dt><dd dir="auto">{escape(value) or "—"}</dd></div>'
        for key, value in values
    )


def history(decision: Decision, fr: bool) -> str:
    if not decision.history:
        text = "Aucune décision enregistrée." if fr else "No decision history recorded."
        return f'<div class="history">{text}</div>'
    title = "Historique des décisions" if fr else "Decision history"
    next_date = "Prochaine revue" if fr else "Next review"
    labels = {
        "updated": ("Manual update", "Modification manuelle"),
        "needs_review": ("Evidence changed", "Constat modifié"),
        "baseline": ("Imported decision", "Décision importée"),
    }
    entries = []
    for event in reversed(decision.history):
        action = labels[event.action][int(fr)]
        status = STATUSES[event.status][int(fr)]
        entries.append(f"""<li><div><b>{status}</b> · {action} · {event.on or "—"}</div>
<div><bdi>{escape(event.owner) or "—"}</bdi> · {next_date} · {event.next_review or "—"}</div>
<div dir="auto">{escape(event.justification) or "—"}</div></li>""")
    return f'<div class="history"><b>{title}</b><ol>{"".join(entries)}</ol></div>'
