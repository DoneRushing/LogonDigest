"""Exclusive creation protects previous reports and refuses symlink destinations."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from ..config import local_path
from ..exceptions import AuditError


def check_outputs(*paths: Path | None) -> None:
    """Detect collisions before expensive work. Creation still uses O_EXCL."""
    seen: set[Path] = set()
    for path in paths:
        if path is None:
            continue
        local_path(path)
        if not path.parent.is_dir():
            raise AuditError("Choose an existing output directory.")
        name = path.parent.resolve() / path.name
        if name in seen or path.is_symlink() or path.exists():
            raise AuditError("Export exists or has a repeated name. Choose a new file name.")
        seen.add(name)


@contextmanager
def private_file(path: Path) -> Iterator[BinaryIO]:
    """Use a trusted private directory. Windows permissions come from its ACL."""
    local_path(path)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        raise AuditError("Export exists. Choose a new file name.") from None
    except OSError:
        raise AuditError("Cannot create the export in this directory.") from None
    try:
        with os.fdopen(fd, "wb") as stream:
            yield stream
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def write_text(path: Path, text: str) -> None:
    with private_file(path) as output:
        output.write(text.encode("utf-8"))
