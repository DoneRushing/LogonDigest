"""Compare coverage within one audit without making claims about changes over time."""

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
        return f"{self.assessed / self.total:.1%}" if self.total else "N/A"


def summarize(report: Report, scope: Subject | None = None) -> Counts:
    rows = [item.confidence for item in report.items if scope is None or item.scope is scope]
    return Counts(
        rows.count(Confidence.CONFIRMED),
        rows.count(Confidence.POTENTIAL),
        rows.count(Confidence.INDETERMINATE),
    )
