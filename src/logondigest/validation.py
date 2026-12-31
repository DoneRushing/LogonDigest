"""Conservative assessments and a shared, bounded audit file contract."""

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from .config import local_path
from .exceptions import InvalidReport
from .models import Collection, Observation, Reason, Report, Subject

MAX_BYTES = 16 * 1024 * 1024
INHERITED_ACE = 0x10
ID_PATTERN = r"[0-9a-f]{32}"
V1 = "logondigest.audit/1"
V2 = "logondigest.audit/2"
COMMON = {"format", "synthetic", "items"}
V2_FIELDS = COMMON | {"collection", "identity_space", "duplicates"}
VALID_REASONS = {
    Subject.PATH: set(Reason) - {Reason.MISSING, Reason.PARSE_ERROR},
    Subject.OBJECT: set(Reason) - {Reason.LOCAL, Reason.SKIPPED},
}


def inherited(flags: int) -> bool:
    """Windows ACE_HEADER. CONTAINER_INHERIT_ACE describes propagation only."""
    return bool(flags & INHERITED_ACE)


def assessment(*, has_allow: bool, has_deny: bool, incomplete: bool = False) -> Reason:
    if incomplete:
        return Reason.PARTIAL
    if has_allow and has_deny:
        return Reason.CONFLICT
    return Reason.ALLOW if has_allow else Reason.NO_MATCH


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidReport("Duplicate JSON key.")
    return result


def read_json(path: Path, limit: int) -> dict[str, Any]:
    if not local_path(path).is_file():
        raise InvalidReport("Expected a local JSON file.")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise InvalidReport(f"JSON file exceeds the {limit:,} byte limit.")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise InvalidReport("Invalid UTF-8 JSON.") from None
    if not isinstance(data, dict):
        raise InvalidReport("Expected a JSON object.")
    return data


def identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(ID_PATTERN, value):
        raise InvalidReport(f"Invalid {field}. Expected a 32-character lowercase hex ID.")
    return value


def _item(row: object, index: int, v2: bool) -> Observation:
    field = f"items[{index}]"
    if not isinstance(row, dict):
        raise InvalidReport(f"Expected an object at {field}.")
    label = row.get("label")
    if (
        not isinstance(label, str)
        or not label.strip()
        or len(label) > 140
        or not label.isprintable()
    ):
        raise InvalidReport(f"Expected a printable label of 1–140 characters at {field}.label.")
    try:
        scope = Subject(row["scope"])
        reason = Reason(row["reason"])
    except (ValueError, KeyError, TypeError):
        raise InvalidReport(f"Unknown scope or reason at {field}.") from None
    if reason not in VALID_REASONS[scope]:
        raise InvalidReport(f"Incompatible {field}.scope and {field}.reason.")
    uid = identifier(row.get("id"), f"{field}.id") if v2 else None
    item = Observation(label, scope, reason, uid)
    expected = item.as_dict()
    if row != expected:
        for key in ("confidence", "permission"):
            if key in row and row[key] != expected.get(key):
                raise InvalidReport(f"Unexpected or contradictory {field}.{key}.")
        raise InvalidReport(f"Invalid fields at {field}.")
    return item


def _parse(data: dict[str, Any]) -> Report:
    v2 = data.get("format") == V2
    if (
        data.get("format") not in (V1, V2)
        or (
            set(data) not in (V2_FIELDS, V2_FIELDS | {"ambiguous_records"})
            if v2
            else set(data) != COMMON
        )
        or not isinstance(data["synthetic"], bool)
        or not isinstance(data["items"], list)
    ):
        raise InvalidReport("Expected a logondigest.audit/1 or logondigest.audit/2 report.")
    space = None
    state = Collection.UNKNOWN
    duplicates = 0
    ambiguous = 0
    if v2:
        space = identifier(data["identity_space"], "identity_space")
        if data["collection"] not in ("complete", "partial"):
            raise InvalidReport("Unknown collection status.")
        state = Collection(data["collection"])
        duplicates = data["duplicates"]
        if type(duplicates) is not int or duplicates < 0:
            raise InvalidReport("Invalid duplicate count.")
        ambiguous = data.get("ambiguous_records", 0)
        if type(ambiguous) is not int or ambiguous < 0:
            raise InvalidReport("Invalid ambiguous record count.")
    rows = []
    labels: set[tuple[Subject, str]] = set()
    seen: set[str] = set()
    for index, row in enumerate(data["items"]):
        item = _item(row, index, v2)
        key = (item.scope, unicodedata.normalize("NFC", item.label.strip()).casefold())
        if key in labels:
            raise InvalidReport(f"Duplicate observation label at items[{index}].label.")
        labels.add(key)
        if item.resource_id:
            if item.resource_id in seen:
                raise InvalidReport(f"Duplicate resource ID at items[{index}].id.")
            seen.add(item.resource_id)
        rows.append(item)
    return Report(tuple(rows), data["synthetic"], space, state, duplicates, ambiguous)


def load_report(path: Path) -> Report:
    return _parse(read_json(path, MAX_BYTES))


def encode_report(report: Report) -> str:
    """Validate before opening any output. An accepted file must round-trip."""
    data = report.as_dict()
    if _parse(data) != report:
        raise InvalidReport("Audit metadata cannot be serialized without loss.")
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise InvalidReport("Audit exceeds the 16 MiB limit. No audit file was written.")
    return text
