"""Exclusive creation protects previous reports and refuses symlink destinations."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from ..config import local_path
from ..exceptions import AuditError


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
