"""Report-wide coverage, independent of filters or pagination."""

from dataclasses import dataclass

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
        if not self.total:
            return "N/A"
        rounded = f"{self.assessed / self.total:.1%}"
        if self.indeterminate and rounded == "100.0%":
            return "<100%"
        if self.assessed and rounded == "0.0%":
            return "<0.1%"
        return rounded


def summarize(report: Report, scope: Subject | None = None) -> Counts:
    rows = [item.confidence for item in report.items if scope is None or item.scope is scope]
    return Counts(
        rows.count(Confidence.CONFIRMED),
        rows.count(Confidence.POTENTIAL),
        rows.count(Confidence.INDETERMINATE),
    )
