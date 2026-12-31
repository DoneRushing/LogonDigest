"""One vocabulary for reports and non-traversable graph annotations."""

from dataclasses import asdict, dataclass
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


class Collection(str, Enum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Observation:
    label: str
    scope: Subject
    reason: Reason
    resource_id: str | None = None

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
        row = {"label": self.label, "scope": self.scope.value}
        if self.resource_id is None:
            return {**row, **self.annotations()}
        # Version 2 derives both verdicts from the reason, with no redundant claims.
        return {**row, "id": self.resource_id, "reason": self.reason.value}


@dataclass(frozen=True)
class AuditContext:
    """Optional v2 source metadata. Never include a host, domain name or credential."""

    observed_on: str
    source_id: str
    mode: str
    file_acls: bool
    policies: bool

    @property
    def settings(self) -> tuple[str, bool, bool]:
        return self.mode, self.file_acls, self.policies

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class Report:
    items: tuple[Observation, ...]
    synthetic: bool = False
    identity_space: str | None = None
    collection: Collection = Collection.UNKNOWN
    duplicates: int = 0
    ambiguous_records: int = 0
    context: AuditContext | None = None

    def as_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "format": "logondigest.audit/1",
            "synthetic": self.synthetic,
            "items": [item.as_dict() for item in self.items],
        }
        if self.identity_space is not None:
            data.update(
                format="logondigest.audit/2",
                identity_space=self.identity_space,
                collection=self.collection.value,
                duplicates=self.duplicates,
            )
            if self.ambiguous_records:
                data["ambiguous_records"] = self.ambiguous_records
            if self.context:
                data["context"] = self.context.as_dict()
        return data
