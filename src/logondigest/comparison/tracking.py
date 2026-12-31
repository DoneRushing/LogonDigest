"""Private review registers bound to an identity space, source and collection settings."""

import json
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from ..exceptions import InvalidReport
from ..models import AuditContext
from ..validation import identifier, parse_context, read_json
from .changes import Comparison
from .decisions import (
    CLOSED,
    OUTSIDE,
    Decision,
    Due,
    HistoryEntry,
    Status,
    parse_decision,
    validate_pair,
)

__all__ = [
    "Decision",
    "Due",
    "HistoryEntry",
    "Status",
    "Tracking",
    "carry_forward",
    "load_tracking",
]

LEGACY = "logondigest.tracking/1"
PREVIOUS = "logondigest.tracking/2"
FORMAT = "logondigest.tracking/3"
LIMIT = 64 * 1024 * 1024
_UNBOUND = "Tracking requires matching collection contexts. Compare without tracking instead."


def _check_context(previous: AuditContext | None, current: AuditContext | None) -> None:
    if previous is None and current is None:
        return
    if (
        previous is None
        or current is None
        or previous.source_id != current.source_id
        or previous.settings != current.settings
        or previous.observed_on > current.observed_on
    ):
        raise InvalidReport(_UNBOUND)


@dataclass
class Tracking:
    identity_space: str
    synthetic: bool
    items: dict[str, Decision]
    before_id: str = ""
    after_id: str = ""
    context: AuditContext | None = None

    def _check_source(self, result: Comparison) -> None:
        if result.identity_space != self.identity_space or result.synthetic != self.synthetic:
            raise InvalidReport("Tracking belongs to a different source or identity key.")
        _check_context(result.before_context, result.after_context)
        if result.after_context is None and not result.synthetic:
            raise InvalidReport(_UNBOUND)
        _check_context(self.context, result.after_context)

    def validate_for(self, result: Comparison) -> None:
        """Reject unrelated or stale private registers even in direct HTML calls."""
        self._check_source(result)
        if self.before_id != result.before_id or self.after_id != result.after_id:
            raise InvalidReport("Tracking has not been reconciled with this audit pair.")
        for change in result.items:
            decision = self.items.get(change.resource_id)
            if decision is None or decision.scope is not change.scope:
                raise InvalidReport("Tracking does not cover the current audit pair.")

    def update(
        self,
        uid: str,
        *,
        owner: str | None,
        status: str | None,
        justification: str | None,
        next_review: str | None,
        on: date | None = None,
    ) -> None:
        identifier(uid, "tracking ID")
        if uid not in self.items:
            raise InvalidReport("The tracking file does not contain this resource ID.")
        if all(value is None for value in (owner, status, justification, next_review)):
            raise InvalidReport("Specify at least one decision field to update.")
        current = self.items[uid]
        updated = replace(
            current,
            owner=current.owner if owner is None else owner.strip(),
            status=current.status if status is None else Status(status),
            previous_status=current.previous_status if status is None else None,
            justification=current.justification if justification is None else justification.strip(),
            next_review=current.next_review if next_review is None else next_review,
        )

        if updated != current:
            self.items[uid] = updated.record(
                current, "updated", on or date.today(), self.before_id, self.after_id
            )

    def alerts(self, result: Comparison, today: date, fr: bool) -> str:
        """Show unaddressed items even when they fall outside both current snapshots."""
        active = {item.resource_id for item in result.items}
        overdue = 0
        historical = 0
        outside_pending = 0
        pending = 0
        resolved = 0
        for uid, decision in self.items.items():
            if decision.due(today) is Due.OVERDUE:
                if uid in active:
                    overdue += 1
                else:
                    historical += 1
            if decision.status is Status.REVALIDATE:
                if uid in active:
                    pending += 1
                    resolved += int(decision.previous_status is Status.RESOLVED)
                else:
                    outside_pending += 1
        notes = []
        if pending:
            notes.append(
                f"À revalider · {pending} (précédemment résolus · {resolved}, acceptés · {pending - resolved})"
                if fr
                else f"Needs review · {pending} (previously resolved · {resolved}, accepted · {pending - resolved})"
            )
        if outside_pending:
            notes.append(
                f"À revalider hors périmètre · {outside_pending}"
                if fr
                else f"Needs review outside this comparison · {outside_pending}"
            )
        if overdue:
            notes.append(f"En retard · {overdue}" if fr else f"Overdue · {overdue}")
        if historical:
            notes.append(
                f"En retard hors périmètre · {historical}"
                if fr
                else f"Overdue outside this comparison · {historical}"
            )
        return "  /  ".join(notes)

    def to_json(self) -> str:
        data = {
            "format": FORMAT,
            "identity_space": self.identity_space,
            "synthetic": self.synthetic,
            "before_id": self.before_id,
            "after_id": self.after_id,
            "context": self.context.as_dict() if self.context else None,
            "items": [{"id": uid, **self.items[uid].as_dict()} for uid in sorted(self.items)],
        }
        result = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(result.encode("utf-8")) > LIMIT:
            raise InvalidReport("Tracking file exceeds the 64 MiB limit.")
        return result


def load_tracking(path: Path) -> Tracking:
    data = read_json(path, LIMIT)
    version = data.get("format")
    fields = {"format", "identity_space", "synthetic", "items"}
    if version == FORMAT:
        fields.update({"before_id", "after_id", "context"})
    if (
        set(data) != fields
        or version not in (FORMAT, PREVIOUS, LEGACY)
        or not isinstance(data["synthetic"], bool)
        or not isinstance(data["items"], list)
    ):
        raise InvalidReport("Expected a v1, v2 or v3 tracking file.")
    space = identifier(data["identity_space"], "identity_space")
    before_id = data.get("before_id", "")
    after_id = data.get("after_id", "")
    validate_pair(before_id, after_id)
    context = parse_context(data["context"]) if data.get("context") is not None else None
    if context and not after_id:
        raise InvalidReport("Contextual tracking requires both audit references.")
    items: dict[str, Decision] = {}
    for index, row in enumerate(data["items"]):
        if not isinstance(row, dict):
            raise InvalidReport(f"Invalid tracking record at items[{index}].")
        uid = identifier(row.get("id"), f"items[{index}].id")
        if uid in items:
            raise InvalidReport(f"Duplicate tracking ID at items[{index}].")
        if version != FORMAT and "history" in row:
            raise InvalidReport(f"Unexpected legacy tracking history at items[{index}].")
        if version == LEGACY:
            if {"evidence", "previous_status", "compared_from"} & row.keys():
                raise InvalidReport(f"Unexpected legacy tracking field at items[{index}].")
            row = {**row, "evidence": "", "compared_from": "", "previous_status": None}
        decision = parse_decision(row, index)
        if context and context.mode not in ("all", decision.scope.value + "s"):
            raise InvalidReport(f"Resource outside the recorded scope at items[{index}].")
        items[uid] = decision
    return Tracking(space, data["synthetic"], items, before_id, after_id, context)


def carry_forward(
    comparison: Comparison, prior: Tracking | None = None, *, as_of: date | None = None
) -> Tracking:
    """Preserve decisions and require an explicit review after a change in evidence."""
    register = Tracking(
        comparison.identity_space,
        comparison.synthetic,
        {},
        comparison.before_id,
        comparison.after_id,
        comparison.after_context,
    )
    (prior or register)._check_source(comparison)
    replay = False
    if prior:
        register.items = prior.items.copy()
        replay = prior.before_id == comparison.before_id and prior.after_id == comparison.after_id
    review_date = as_of or date.today()
    for change in comparison.items:
        earlier = change.before.value if change.before else OUTSIDE
        latest = change.after.value if change.after else OUTSIDE
        current = register.items.get(change.resource_id)
        if current is None:
            decision = Decision(change.scope, evidence=latest, compared_from=earlier)
        elif current.scope is not change.scope:
            raise InvalidReport("Tracking type does not match the resource.")
        else:
            # Only identical snapshots can be a replay. A second occurrence of
            # the same transition after a gap still needs a fresh review.
            transition = earlier != latest and (not replay or current.compared_from != earlier)
            evidence_changed = (current.evidence or earlier) != latest
            decision = replace(current, evidence=latest, compared_from=earlier)
            if current.status in CLOSED and (transition or evidence_changed):
                decision = replace(
                    decision, status=Status.REVALIDATE, previous_status=current.status
                ).record(
                    current, "needs_review", review_date, register.before_id, register.after_id
                )
        register.items[change.resource_id] = decision
    return register
