"""Report-wide coverage and stable references, independent of filters or pagination."""

import hashlib
import json
from dataclasses import dataclass, replace

from ..models import Confidence, Report, Subject


@dataclass(frozen=True)
class Counts:
    confirmed: int
    potential: int
    indeterminate: int

    @property
    def total(self) -> int:
        return self.confirmed + self.potential + self.indeterminate

    @property
    def assessed(self) -> int:
        return self.total - self.indeterminate

    @property
    def coverage(self) -> str:
        return percentage(self.assessed, self.total)

    def as_dict(self) -> dict[str, int]:
        return {
            "total": self.total,
            "assessed": self.assessed,
            "confirmed": self.confirmed,
            "potential": self.potential,
            "indeterminate": self.indeterminate,
        }


def snapshot_id(report: Report) -> str:
    """Content reference for a parsed snapshot, independent of row and JSON key order.

    Dates, settings and all other available evidence participate in the reference.
    Identical observations and metadata cannot distinguish two separate collections.
    """
    ordered = sorted(
        report.items, key=lambda row: (row.resource_id or "", row.scope.value, row.label)
    )
    canonical = replace(report, items=tuple(ordered)).as_dict()
    text = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def percentage(numerator: int, denominator: int) -> str:
    """Reserve 0% and 100% for exact endpoints, including small intersections."""
    if not denominator:
        return "N/A"
    fraction = numerator / denominator
    rounded = f"{fraction:.1%}"
    if numerator < denominator and rounded == "100.0%":
        detailed = f"{fraction:.2%}"
        return detailed if detailed != "100.00%" else ">99.99%"
    if numerator and rounded == "0.0%":
        detailed = f"{fraction:.2%}"
        return detailed if detailed != "0.00%" else "<0.01%"
    return rounded


def summarize(report: Report, scope: Subject | None = None) -> Counts:
    rows = [item.confidence for item in report.items if scope is None or item.scope is scope]
    return Counts(
        rows.count(Confidence.CONFIRMED),
        rows.count(Confidence.POTENTIAL),
        rows.count(Confidence.INDETERMINATE),
    )
