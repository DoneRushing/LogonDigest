"""One vocabulary for reports and non-traversable graph annotations."""

from dataclasses import dataclass
from enum import Enum


class Confidence(str, Enum):
    CONFIRMED = "confirmed"
    POTENTIAL = "potential"
    INDETERMINATE = "indeterminate"


class Permission(str, Enum):
    """Only describes matching allow entries in the reviewed ACL."""

    PRESENT = "present"
    ABSENT = "absent"
    UNKNOWN = "unknown"


class Reason(str, Enum):
    ALLOW = "allow_observed"
    NO_MATCH = "no_matching_allow"
    SKIPPED = "not_requested"
    LOCAL = "local_only"
    UNREADABLE = "unreadable"
    MISSING = "missing_descriptor"
    PARSE_ERROR = "invalid_descriptor"
    PARTIAL = "incomplete_evidence"
    CONFLICT = "conflicting_entries"


class Subject(str, Enum):
    PATH = "path"
    OBJECT = "object"


@dataclass(frozen=True)
class Observation:
    label: str
    scope: Subject
    reason: Reason

    @property
    def permission(self) -> Permission:
        if self.reason is Reason.ALLOW:
            return Permission.PRESENT
        if self.reason is Reason.NO_MATCH:
            return Permission.ABSENT
        return Permission.UNKNOWN

    @property
    def confidence(self) -> Confidence:
        if self.permission is Permission.UNKNOWN:
            return Confidence.INDETERMINATE
        if self.permission is Permission.PRESENT:
            # The entry was seen, but the access it suggests was not exercised.
            return Confidence.POTENTIAL
        return Confidence.CONFIRMED

    def annotations(self) -> dict[str, str]:
        return {
            "permission": self.permission.value,
            "confidence": self.confidence.value,
            "reason": self.reason.value,
        }

    def as_dict(self) -> dict[str, str]:
        return {"label": self.label, "scope": self.scope.value, **self.annotations()}


@dataclass(frozen=True)
class Report:
    items: tuple[Observation, ...]
    synthetic: bool = False

    def as_dict(self) -> dict[str, object]:
        return {
            "format": "logondigest.audit/1",
            "synthetic": self.synthetic,
            "items": [item.as_dict() for item in self.items],
        }
