"""Local human decisions kept separate from observed evidence and computed changes."""

import json
from dataclasses import dataclass, replace
from datetime import date
from enum import Enum
from pathlib import Path

from ..exceptions import InvalidReport
from ..models import Subject
from ..validation import identifier, read_json
from .changes import Comparison

FORMAT = "logondigest.tracking/1"
LIMIT = 64 * 1024 * 1024


class Status(str, Enum):
    OPEN = "open"
    REVIEW = "in_review"
    RESOLVED = "resolved"
    ACCEPTED = "accepted"


@dataclass(frozen=True)
class Decision:
    scope: Subject
    owner: str = ""
    status: Status = Status.OPEN
    justification: str = ""
    next_review: str = ""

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
            try:
                if date.fromisoformat(self.next_review).isoformat() != self.next_review:
                    raise ValueError
            except ValueError:
                raise InvalidReport("Use YYYY-MM-DD for the next review date.") from None
        if self.status in {Status.RESOLVED, Status.ACCEPTED} and (
            not self.owner.strip() or not self.justification.strip()
        ):
            raise InvalidReport(
                "Resolving or accepting a finding requires an owner and justification."
            )

    def as_dict(self) -> dict[str, str]:
        return {
            "scope": self.scope.value,
            "owner": self.owner,
            "status": self.status.value,
            "justification": self.justification,
            "next_review": self.next_review,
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
            justification=current.justification if justification is None else justification.strip(),
            next_review=current.next_review if next_review is None else next_review,
        )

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
        or data["format"] != FORMAT
        or not isinstance(data["synthetic"], bool)
        or not isinstance(data["items"], list)
    ):
        raise InvalidReport("Expected a logondigest.tracking/1 file.")
    space = identifier(data["identity_space"], "identity_space")
    items: dict[str, Decision] = {}
    for index, row in enumerate(data["items"]):
        if not isinstance(row, dict):
            raise InvalidReport(f"Invalid tracking record at items[{index}].")
        uid = identifier(row.get("id"), f"items[{index}].id")
        if uid in items:
            raise InvalidReport(f"Duplicate tracking ID at items[{index}].")
        try:
            decision = Decision(
                Subject(row["scope"]),
                row["owner"],
                Status(row["status"]),
                row["justification"],
                row["next_review"],
            )
        except (ValueError, KeyError, TypeError):
            raise InvalidReport(f"Invalid tracking record at items[{index}].") from None
        if row != {"id": uid, **decision.as_dict()}:
            raise InvalidReport(f"Unexpected tracking field at items[{index}].")
        items[uid] = decision
    return Tracking(space, data["synthetic"], items)


def carry_forward(comparison: Comparison, prior: Tracking | None = None) -> Tracking:
    """Preserve historical entries even when neither current audit contains the resource."""
    if prior and (
        comparison.identity_space != prior.identity_space or comparison.synthetic != prior.synthetic
    ):
        raise InvalidReport("Tracking belongs to a different source or identity key.")
    items = prior.items.copy() if prior else {}
    for change in comparison.items:
        if change.resource_id not in items:
            items[change.resource_id] = Decision(change.scope)
        elif items[change.resource_id].scope is not change.scope:
            raise InvalidReport("Tracking type does not match the resource.")
    return Tracking(comparison.identity_space, comparison.synthetic, items)
