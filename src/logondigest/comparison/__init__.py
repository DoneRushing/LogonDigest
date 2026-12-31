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
        return percentage(self.assessed, self.total)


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
