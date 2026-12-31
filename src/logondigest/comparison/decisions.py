"""Immutable decision snapshots kept in the private tracking file."""

from dataclasses import dataclass, replace
from datetime import date
from enum import Enum
from typing import Any

from ..exceptions import InvalidReport
from ..models import Subject
from ..validation import VALID_REASONS, identifier, parse_date

OUTSIDE = "outside_audit"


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


@dataclass(frozen=True)
class _State:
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

    def as_dict(self) -> dict[str, object]:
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

    def _snapshot(self, action: str, on: str, before_id: str, after_id: str) -> "HistoryEntry":
        return HistoryEntry(
            self.scope,
            self.owner,
            self.status,
            self.justification,
            self.next_review,
            self.evidence,
            self.previous_status,
            self.compared_from,
            action=action,
            on=on,
            before_id=before_id,
            after_id=after_id,
        )


def validate_pair(before_id: str, after_id: str) -> None:
    # A legacy edit can lack both references. A partial pair is never valid.
    if before_id != "" or after_id != "":
        identifier(before_id, "before_id")
        identifier(after_id, "after_id")


@dataclass(frozen=True, kw_only=True)
class HistoryEntry(_State):
    """State at an explicit edit or automatic revalidation, oldest first."""

    action: str
    on: str
    before_id: str
    after_id: str

    def __post_init__(self) -> None:
        super().__post_init__()
        validate_pair(self.before_id, self.after_id)
        if self.action not in ("baseline", "updated", "needs_review"):
            raise InvalidReport("Unknown tracking event.")
        if self.action == "baseline":
            if self.on != "" or self.before_id:
                raise InvalidReport("Imported decisions have no recorded edit date or audit pair.")
        else:
            parse_date(self.on)

    def as_dict(self) -> dict[str, object]:
        return {
            **super().as_dict(),
            "action": self.action,
            "on": self.on,
            "before_id": self.before_id,
            "after_id": self.after_id,
        }


@dataclass(frozen=True)
class Decision(_State):
    history: tuple[HistoryEntry, ...] = ()

    def record(
        self, previous: "Decision", action: str, on: date, before_id: str, after_id: str
    ) -> "Decision":
        history = previous.history
        if not history and (
            previous.status is not Status.OPEN
            or previous.owner
            or previous.justification
            or previous.next_review
        ):
            # Preserve an imported decision without inventing a date or snapshot IDs.
            history = (previous._snapshot("baseline", "", "", ""),)
        event = self._snapshot(action, on.isoformat(), before_id, after_id)
        return replace(self, history=(*history, event))

    def as_dict(self) -> dict[str, object]:
        row = super().as_dict()
        if self.history:
            row["history"] = [event.as_dict() for event in self.history]
        return row

    def validate_history(self) -> None:
        prior = None
        for event in self.history:
            if event.scope is not self.scope or (event.action == "baseline" and prior is not None):
                raise InvalidReport("Inconsistent tracking history.")
            if event.action == "needs_review" and (
                event.status is not Status.REVALIDATE
                or not event.after_id
                or prior is None
                or prior.status is not event.previous_status
                or prior.owner != event.owner
                or prior.justification != event.justification
                or prior.next_review != event.next_review
            ):
                raise InvalidReport("Invalid revalidation event.")
            if (
                event.action == "updated"
                and event.status is Status.REVALIDATE
                and (
                    prior is None
                    or prior.status is not Status.REVALIDATE
                    or prior.previous_status is not event.previous_status
                )
            ):
                raise InvalidReport("A manual edit cannot introduce a revalidation flag.")
            prior = event
        # The evidence can advance without an edit, unlike the manual fields.
        if prior and (
            prior.owner != self.owner
            or prior.status is not self.status
            or prior.previous_status is not self.previous_status
            or prior.justification != self.justification
            or prior.next_review != self.next_review
        ):
            raise InvalidReport("The last tracking event does not match the decision.")


def _values(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "scope": Subject(row["scope"]),
        "owner": row["owner"],
        "status": Status(row["status"]),
        "justification": row["justification"],
        "next_review": row["next_review"],
        "evidence": row["evidence"],
        "previous_status": Status(row["previous_status"])
        if row["previous_status"] is not None
        else None,
        "compared_from": row["compared_from"],
    }


def parse_decision(row: dict[str, Any], index: int) -> Decision:
    history = row.get("history", [])
    if not isinstance(history, list):
        raise InvalidReport("Expected a list of tracking events.")
    try:
        decision = Decision(
            **_values(row),
            history=tuple(
                HistoryEntry(
                    **_values(event),
                    action=event["action"],
                    on=event["on"],
                    before_id=event["before_id"],
                    after_id=event["after_id"],
                )
                for event in history
            ),
        )
    except (ValueError, KeyError, TypeError):
        raise InvalidReport(f"Invalid tracking record at items[{index}].") from None
    if row != {"id": row["id"], **decision.as_dict()}:
        raise InvalidReport(f"Unexpected tracking field at items[{index}].")
    decision.validate_history()
    return decision
