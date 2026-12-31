"""Compare observations by stable ID. Neither labels nor row numbers identify resources."""

import json
from collections import Counter
from dataclasses import dataclass
from enum import Enum

from ..exceptions import InvalidReport
from ..models import Collection, Observation, Permission, Reason, Report, Subject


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

    @property
    def counts(self) -> Counter[Kind]:
        return Counter(item.kind for item in self.items)

    def to_json(self) -> str:
        counts = self.counts
        data = {
            "format": "logondigest.comparison/1",
            "identity_space": self.identity_space,
            "synthetic": self.synthetic,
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
    return Comparison(before.identity_space, before.synthetic, tuple(items))
