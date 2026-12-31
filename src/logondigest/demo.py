"""Fictional, reproducible observations. No endpoints, accounts or credentials."""

from .models import Observation, Reason, Report, Subject


def demo() -> Report:
    path, obj = Subject.PATH, Subject.OBJECT
    return Report(
        (
            Observation("Studio shared folder", path, Reason.ALLOW),
            Observation("Studio profile", path, Reason.UNREADABLE),
            Observation("Design archive", path, Reason.NO_MATCH),
            Observation("Printing service", obj, Reason.ALLOW),
            Observation("Finance records", path, Reason.CONFLICT),
            Observation("Operations team", obj, Reason.NO_MATCH),
            Observation("Editorial team", obj, Reason.ALLOW),
            Observation("Production profile", path, Reason.NO_MATCH),
            Observation("Research archive", path, Reason.LOCAL),
            Observation("Guest services", obj, Reason.NO_MATCH),
            Observation("Studio laptops", obj, Reason.NO_MATCH),
            Observation("Library group", obj, Reason.NO_MATCH),
        ),
        synthetic=True,
    )
