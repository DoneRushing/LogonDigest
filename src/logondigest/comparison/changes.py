"""Compare observations by stable ID. Neither labels nor row numbers identify resources."""

import json
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from functools import cached_property

from ..exceptions import InvalidReport
from ..models import AuditContext, Collection, Observation, Permission, Reason, Report, Subject
from . import percentage


class Kind(str, Enum):
    VERIFY = "correction_to_confirm"
    UNVERIFIABLE = "verification_impossible"
    SCOPE = "scope_to_review"
    NEW = "new_resource"
    CHANGED = "evidence_changed"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class Change:
    resource_id: str
    label: str
    scope: Subject
    before: Reason | None
    after: Reason | None
    kind: Kind

    def as_dict(self) -> dict[str, str | None]:
        return {
            "id": self.resource_id,
            "label": self.label,
            "scope": self.scope.value,
            "before": self.before.value if self.before else None,
            "after": self.after.value if self.after else None,
            "change": self.kind.value,
        }


@dataclass(frozen=True)
class Comparison:
    identity_space: str
    synthetic: bool
    items: tuple[Change, ...]
    ambiguous_before: int = 0
    ambiguous_after: int = 0
    before_context: AuditContext | None = None
    after_context: AuditContext | None = None

    @cached_property
    def common(self) -> int:
        return sum(item.before is not None and item.after is not None for item in self.items)

    @property
    def overlap(self) -> str:
        return percentage(self.common, len(self.items))

    def scope_summary(self, fr: bool) -> list[str]:
        counts = self.counts
        before = len(self.items) - counts[Kind.NEW]
        after = len(self.items) - counts[Kind.SCOPE]
        details = f"{self.common}/{len(self.items)}" if self.items else ("N/D" if fr else "N/A")
        earlier = f" ({self.before_context.observed_on})" if self.before_context else ""
        later = f" ({self.after_context.observed_on})" if self.after_context else ""
        if fr:
            return [
                f"Avant · {before}{earlier}",
                f"Après · {after}{later}",
                f"Ressources communes · {details}",
            ]
        return [
            f"Before · {before}{earlier}",
            f"After · {after}{later}",
            f"Shared resources · {details}",
        ]

    def scope_note(self, fr: bool) -> str:
        notes = []
        if not self.items:
            notes.append("Aucune ressource à comparer." if fr else "No resources to compare.")
        elif not self.common:
            notes.append(
                "Aucune ressource commune. Vérifiez le périmètre avant de conclure."
                if fr
                else "No shared resources. Check the review scope before drawing conclusions."
            )
        first, second = self.before_context, self.after_context
        if first and second:
            if first.source_id != second.source_id:
                notes.append(
                    "Sources différentes. Vérifiez le périmètre des deux audits."
                    if fr
                    else "Different source sets. Verify the scope of both audits."
                )
            if first.settings != second.settings:
                notes.append(
                    "Paramètres de collecte différents." if fr else "Collection settings differ."
                )
            if first.observed_on > second.observed_on:
                notes.append(
                    "Dates inversées. Vérifiez l’ordre des audits."
                    if fr
                    else "Dates are reversed. Check the order of the audits."
                )
        elif first or second:
            notes.append(
                "Contexte de collecte manquant pour un audit."
                if fr
                else "Collection context is missing from one audit."
            )
        if self.ambiguous_before or self.ambiguous_after:
            intro = (
                "Identités ambiguës exclues (avant / après)"
                if fr
                else "Ambiguous records excluded (before / after)"
            )
            notes.append(f"{intro} {self.ambiguous_before} / {self.ambiguous_after}.")
        return " ".join(notes)

    @property
    def counts(self) -> Counter[Kind]:
        return Counter(item.kind for item in self.items)

    def to_json(self) -> str:
        counts = self.counts
        data = {
            "format": "logondigest.comparison/1",
            "identity_space": self.identity_space,
            "synthetic": self.synthetic,
            "overlap": {
                "before": len(self.items) - counts[Kind.NEW],
                "after": len(self.items) - counts[Kind.SCOPE],
                "shared": self.common,
                "union": len(self.items),
                "ratio": self.common / len(self.items) if self.items else None,
                "no_shared_resources": self.common == 0,
            },
            "context": {
                "before": self.before_context.as_dict() if self.before_context else None,
                "after": self.after_context.as_dict() if self.after_context else None,
            },
            "ambiguous_records": {"before": self.ambiguous_before, "after": self.ambiguous_after},
            "counts": {kind.value: counts[kind] for kind in Kind},
            "items": [item.as_dict() for item in self.items],
        }
        return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"


def _classify(before: Observation | None, after: Observation | None) -> Kind:
    if before is None:
        return Kind.NEW
    if after is None:
        return Kind.SCOPE
    if before.scope is not after.scope:
        raise InvalidReport("The same resource ID has different types across audits.")
    if before.reason is after.reason:
        return Kind.UNCHANGED
    if after.permission is Permission.UNKNOWN:
        return Kind.UNVERIFIABLE
    if before.reason is Reason.ALLOW and after.reason is Reason.NO_MATCH:
        return Kind.VERIFY
    return Kind.CHANGED


def _index(report: Report) -> dict[str, Observation]:
    result = {}
    for item in report.items:
        if item.resource_id is None or item.resource_id in result:
            raise InvalidReport("Every observation needs a unique stable ID.")
        result[item.resource_id] = item
    return result


def compare(before: Report, after: Report) -> Comparison:
    if not before.identity_space or not after.identity_space:
        raise InvalidReport("Comparison requires two v2 audits. Legacy labels are unstable.")
    if before.synthetic != after.synthetic or before.identity_space != after.identity_space:
        raise InvalidReport("Audits use different data sources or identity keys.")
    if before.collection is not Collection.COMPLETE or after.collection is not Collection.COMPLETE:
        raise InvalidReport("Comparison requires two complete collections.")
    old, new = _index(before), _index(after)
    items = []
    for uid in sorted(old.keys() | new.keys()):
        previous, current = old.get(uid), new.get(uid)
        row = current or old[uid]
        items.append(
            Change(
                uid,
                row.label,
                row.scope,
                previous.reason if previous else None,
                current.reason if current else None,
                _classify(previous, current),
            )
        )
    return Comparison(
        before.identity_space,
        before.synthetic,
        tuple(items),
        before.ambiguous_records,
        after.ambiguous_records,
        before.context,
        after.context,
    )
