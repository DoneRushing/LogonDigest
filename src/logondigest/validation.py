"""Conservative assessment and strict validation of offline report files."""

import json
from pathlib import Path
from typing import Any

from .config import local_path
from .exceptions import InvalidReport
from .models import Observation, Reason, Report, Subject

MAX_BYTES = 16 * 1024 * 1024
INHERITED_ACE = 0x10


def inherited(flags: int) -> bool:
    """Windows ACE_HEADER. CONTAINER_INHERIT_ACE describes propagation only."""
    return bool(flags & INHERITED_ACE)


def assessment(*, has_allow: bool, has_deny: bool, incomplete: bool = False) -> Reason:
    if incomplete:
        return Reason.PARTIAL
    if has_allow and has_deny:
        # Without an effective access check, a mixed ACL requires manual review.
        return Reason.CONFLICT
    return Reason.ALLOW if has_allow else Reason.NO_MATCH


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidReport("Duplicate JSON key.")
    return result


def _item(row: object) -> Observation:
    if not isinstance(row, dict):
        raise InvalidReport("Each observation must be an object.")
    label = row.get("label")
    if (
        not isinstance(label, str)
        or not label.strip()
        or len(label) > 140
        or not label.isprintable()
    ):
        raise InvalidReport("Expected a printable label of 1–140 characters.")
    try:
        item = Observation(label, Subject(row["scope"]), Reason(row["reason"]))
    except (ValueError, KeyError, TypeError):
        raise InvalidReport("Unknown scope or reason.") from None
    if row != item.as_dict():
        raise InvalidReport("Invalid fields or contradictory assessment.")
    return item


def load_report(path: Path) -> Report:
    local_path(path)
    if not path.is_file():
        raise InvalidReport("Expected a local audit JSON file.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidReport("Audit file exceeds the 16 MiB limit.")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise InvalidReport("Invalid UTF-8 JSON.") from None
    if (
        not isinstance(data, dict)
        or set(data) != {"format", "synthetic", "items"}
        or data["format"] != "logondigest.audit/1"
        or not isinstance(data["synthetic"], bool)
        or not isinstance(data["items"], list)
    ):
        raise InvalidReport("Expected a logondigest.audit/1 report.")
    items = tuple(_item(row) for row in data["items"])
    if len({(i.scope, i.label) for i in items}) != len(items):
        raise InvalidReport("Duplicate observation label in the same scope.")
    return Report(items, data["synthetic"])
