"""Static local pagination. The entry file is published only after every detail page."""

from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import TypeVar
from urllib.parse import quote

from ..exceptions import AuditError
from .files import check_outputs, write_text

INLINE_LIMIT = 10_000
PAGE_SIZE = 250
T = TypeVar("T")


@dataclass(frozen=True)
class Group:
    code: str
    label: str
    count: int
    start: int

    @property
    def pages(self) -> int:
        return ceil(self.count / PAGE_SIZE)

    def filename(self, number: int) -> str:
        # Keep all filenames independent of labels and imported data.
        return f"page-{self.start + number - 1:05d}.html"


@dataclass(frozen=True)
class Navigation:
    groups: tuple[Group, ...]
    entry: str
    active: Group | None = None
    number: int = 0

    @property
    def home(self) -> str:
        return "../" + quote(self.entry, safe="") if self.active else "#top"

    def link(self, group: Group, number: int = 1) -> str:
        if not self.entry:
            return "#" + group.code
        prefix = "" if self.active else quote(self.entry + ".pages", safe="") + "/"
        return prefix + group.filename(number)


def groups(rows: Mapping[str, Sequence[T]], labels: Mapping[str, str]) -> tuple[Group, ...]:
    result = []
    start = 1
    for code, label in labels.items():
        if rows.get(code):
            group = Group(code, label, len(rows[code]), start)
            start += group.pages
            result.append(group)
    return tuple(result)


def publish(
    entry: Path,
    rows: Mapping[str, Sequence[T]],
    labels: Mapping[str, str],
    render: Callable[[Navigation, Sequence[T]], str],
) -> None:
    folder = entry.with_name(entry.name + ".pages")
    check_outputs(entry, folder)
    table = groups(rows, labels)
    created: list[Path] = []
    try:
        folder.mkdir(mode=0o700)
    except OSError:
        raise AuditError("Cannot create the private report pages directory.") from None
    try:
        for group in table:
            for number in range(1, group.pages + 1):
                start = (number - 1) * PAGE_SIZE
                nav = Navigation(table, entry.name, group, number)
                path = folder / group.filename(number)
                write_text(path, render(nav, rows[group.code][start : start + PAGE_SIZE]))
                created.append(path)
        write_text(entry, render(Navigation(table, entry.name), ()))
    except BaseException:
        for path in created:
            with suppress(OSError):
                path.unlink()
        with suppress(OSError):
            folder.rmdir()
        raise
