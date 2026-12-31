"""Local human decisions kept separate from observed evidence and computed changes."""

import json
import re
from dataclasses import dataclass, replace
from datetime import date
from enum import Enum
from pathlib import Path

from ..exceptions import InvalidReport
from ..models import Subject
from ..validation import VALID_REASONS, identifier, read_json
from .changes import Comparison

LEGACY = "logondigest.tracking/1"
FORMAT = "logondigest.tracking/2"
OUTSIDE = "outside_audit"
LIMIT = 64 * 1024 * 1024


class Status(str, Enum):
    OPEN = "open"
    REVIEW = "in_review"
    RESOLVED = "resolved"
    ACCEPTED = "accepted"
    REVALIDATE = "needs_review"


CLOSED = {Status.RESOLVED, Status.ACCEPTED}


class Due(str, Enum):
    OVERDUE = "overdue"
    TODAY = "today"
    UPCOMING = "upcoming"
    UNSCHEDULED = "unscheduled"


def parse_date(value: str) -> date:
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise InvalidReport("Use YYYY-MM-DD for review dates.") from None


@dataclass(frozen=True)
class Decision:
    scope: Subject
    owner: str = ""
    status: Status = Status.OPEN
    justification: str = ""
    next_review: str = ""
    evidence: str = ""
    previous_status: Status | None = None
    compared_from: str = ""

    def due(self, today: date) -> Due:
        if not self.next_review:
            return Due.UNSCHEDULED
        if self.next_review == today.isoformat():
            return Due.TODAY
        return Due.OVERDUE if self.next_review < today.isoformat() else Due.UPCOMING

    def __post_init__(self) -> None:
        for name, value, limit in (
            ("owner", self.owner, 120),
            ("justification", self.justification, 1000),
            ("next_review", self.next_review, 10),
        ):
            if not isinstance(value, str) or not value.isprintable() or len(value) > limit:
                raise InvalidReport(
                    f"Invalid tracking field {name}. Limit is {limit} printable characters."
                )
        if self.next_review:
            parse_date(self.next_review)
        for value in (self.compared_from, self.evidence):
            if not isinstance(value, str) or (
                value not in ("", OUTSIDE) and value not in VALID_REASONS[self.scope]
            ):
                raise InvalidReport("Invalid tracking evidence.")
        if (
            bool(self.compared_from) != bool(self.evidence)
            or self.compared_from == self.evidence == OUTSIDE
        ):
            raise InvalidReport("Inconsistent tracking evidence.")
        if self.status is Status.REVALIDATE:
            if self.previous_status not in CLOSED:
                raise InvalidReport("A revalidation flag must preserve a closed decision.")
        elif self.previous_status is not None:
            raise InvalidReport("Unexpected previous decision.")
        if (self.status in CLOSED or self.status is Status.REVALIDATE) and (
            not self.owner.strip() or not self.justification.strip()
        ):
            raise InvalidReport(
                "Resolving or accepting a finding requires an owner and justification."
            )

    def as_dict(self) -> dict[str, str | None]:
        return {
            "scope": self.scope.value,
            "owner": self.owner,
            "status": self.status.value,
            "justification": self.justification,
            "next_review": self.next_review,
            "evidence": self.evidence,
            "compared_from": self.compared_from,
            "previous_status": self.previous_status.value if self.previous_status else None,
        }


@dataclass
class Tracking:
    identity_space: str
    synthetic: bool
    items: dict[str, Decision]

    def update(
        self,
        uid: str,
        *,
        owner: str | None,
        status: str | None,
        justification: str | None,
        next_review: str | None,
    ) -> None:
        identifier(uid, "tracking ID")
        if uid not in self.items:
            raise InvalidReport("The tracking file does not contain this resource ID.")
        if all(value is None for value in (owner, status, justification, next_review)):
            raise InvalidReport("Specify at least one decision field to update.")
        current = self.items[uid]
        self.items[uid] = replace(
            current,
            owner=current.owner if owner is None else owner.strip(),
            status=current.status if status is None else Status(status),
            previous_status=current.previous_status if status is None else None,
            justification=current.justification if justification is None else justification.strip(),
            next_review=current.next_review if next_review is None else next_review,
        )

    def alerts(self, result: Comparison, today: date, fr: bool) -> str:
        """Show unaddressed items even when they fall outside both current snapshots."""
        active = {item.resource_id for item in result.items}
        overdue = 0
        historical = 0
        pending = 0
        resolved = 0
        for uid, decision in self.items.items():
            if decision.due(today) is Due.OVERDUE:
                if uid in active:
                    overdue += 1
                else:
                    historical += 1
            if decision.status is Status.REVALIDATE and uid in active:
                pending += 1
                resolved += int(decision.previous_status is Status.RESOLVED)
        notes = []
        if pending:
            notes.append(
                f"À revalider · {pending} (précédemment résolus · {resolved}, acceptés · {pending - resolved})"
                if fr
                else f"Needs review · {pending} (previously resolved · {resolved}, accepted · {pending - resolved})"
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
            "items": [{"id": uid, **self.items[uid].as_dict()} for uid in sorted(self.items)],
        }
        result = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(result.encode("utf-8")) > LIMIT:
            raise InvalidReport("Tracking file exceeds the 64 MiB limit.")
        return result


def load_tracking(path: Path) -> Tracking:
    data = read_json(path, LIMIT)
    if (
        set(data) != {"format", "identity_space", "synthetic", "items"}
        or data["format"] not in (FORMAT, LEGACY)
        or not isinstance(data["synthetic"], bool)
        or not isinstance(data["items"], list)
    ):
        raise InvalidReport("Expected a v1 or v2 tracking file.")
    space = identifier(data["identity_space"], "identity_space")
    items: dict[str, Decision] = {}
    for index, row in enumerate(data["items"]):
        if not isinstance(row, dict):
            raise InvalidReport(f"Invalid tracking record at items[{index}].")
        uid = identifier(row.get("id"), f"items[{index}].id")
        if uid in items:
            raise InvalidReport(f"Duplicate tracking ID at items[{index}].")
        if data["format"] == LEGACY:
            if {"evidence", "previous_status", "compared_from"} & row.keys():
                raise InvalidReport(f"Unexpected legacy tracking field at items[{index}].")
            row = {**row, "evidence": "", "compared_from": "", "previous_status": None}
        try:
            decision = Decision(
                Subject(row["scope"]),
                row["owner"],
                Status(row["status"]),
                row["justification"],
                row["next_review"],
                row["evidence"],
                Status(row["previous_status"]) if row["previous_status"] is not None else None,
                row["compared_from"],
            )
        except (ValueError, KeyError, TypeError):
            raise InvalidReport(f"Invalid tracking record at items[{index}].") from None
        if row != {"id": uid, **decision.as_dict()}:
            raise InvalidReport(f"Unexpected tracking field at items[{index}].")
        items[uid] = decision
    return Tracking(space, data["synthetic"], items)


def carry_forward(comparison: Comparison, prior: Tracking | None = None) -> Tracking:
    """Preserve decisions and require an explicit review after a change in evidence."""
    if prior and (
        comparison.identity_space != prior.identity_space or comparison.synthetic != prior.synthetic
    ):
        raise InvalidReport("Tracking belongs to a different source or identity key.")
    items = prior.items.copy() if prior else {}
    for change in comparison.items:
        earlier = change.before.value if change.before else OUTSIDE
        latest = change.after.value if change.after else OUTSIDE
        if change.resource_id not in items:
            items[change.resource_id] = Decision(
                change.scope, evidence=latest, compared_from=earlier
            )
        elif items[change.resource_id].scope is not change.scope:
            raise InvalidReport("Tracking type does not match the resource.")
        else:
            decision = items[change.resource_id]
            # A reviewer may explicitly confirm this exact transition. Rerunning
            # it must be idempotent. Also catch changes after a skipped snapshot,
            # even if the latest observation matches a much older register.
            changed = earlier != latest and decision.compared_from != earlier
            if decision.status in CLOSED and (changed or (decision.evidence or earlier) != latest):
                decision = replace(
                    decision, status=Status.REVALIDATE, previous_status=decision.status
                )
            items[change.resource_id] = replace(decision, evidence=latest, compared_from=earlier)
    return Tracking(comparison.identity_space, comparison.synthetic, items)
