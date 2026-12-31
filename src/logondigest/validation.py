"""Conservative assessments and a shared, bounded audit file contract."""

import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

from .config import local_path
from .exceptions import InvalidReport
from .models import AuditContext, Collection, Observation, Reason, Report, Subject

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


def parse_date(value: object) -> date:
    try:
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise InvalidReport("Use YYYY-MM-DD for review dates.") from None


def parse_context(value: object) -> AuditContext:
    required = {"observed_on", "source_id", "mode", "file_acls", "policies"}
    if not isinstance(value, dict) or set(value) != required:
        raise InvalidReport("Expected a complete audit context.")
    mode, acls, policies = value["mode"], value["file_acls"], value["policies"]
    if (
        mode not in ("all", "paths", "objects")
        or type(acls) is not bool
        or type(policies) is not bool
        or (mode == "objects" and acls)
        or (policies and not acls)
    ):
        raise InvalidReport("Inconsistent collection settings.")
    return AuditContext(
        parse_date(value["observed_on"]).isoformat(),
        identifier(value["source_id"], "source ID"),
        mode,
        acls,
        policies,
    )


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
            set(data) - {"ambiguous_records", "context"} != V2_FIELDS if v2 else set(data) != COMMON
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
    context = parse_context(data["context"]) if "context" in data else None
    if context and context.mode == "paths" and (duplicates or ambiguous):
        raise InvalidReport("An audit limited to paths cannot exclude object records.")
    rows = []
    labels: set[tuple[Subject, str]] = set()
    seen: set[str] = set()
    for index, row in enumerate(data["items"]):
        item = _item(row, index, v2)
        if context:
            if context.mode not in ("all", item.scope.value + "s"):
                raise InvalidReport(f"Resource outside the recorded scope at items[{index}].")
            if (
                item.scope is Subject.PATH
                and item.reason is not Reason.LOCAL
                and ((item.reason is Reason.SKIPPED) == context.file_acls)
            ):
                raise InvalidReport(f"File review conflicts with audit settings at items[{index}].")
        key = (item.scope, unicodedata.normalize("NFC", item.label.strip()).casefold())
        if key in labels:
            raise InvalidReport(f"Duplicate observation label at items[{index}].label.")
        labels.add(key)
        if item.resource_id:
            if item.resource_id in seen:
                raise InvalidReport(f"Duplicate resource ID at items[{index}].id.")
            seen.add(item.resource_id)
        rows.append(item)
    return Report(tuple(rows), data["synthetic"], space, state, duplicates, ambiguous, context)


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
