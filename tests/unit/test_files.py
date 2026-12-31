import os
import stat

import pytest

from logondigest.config import local_path
from logondigest.exceptions import AuditError
from logondigest.reporting.files import private_file, write_text


def test_private_and_exclusive(tmp_path):
    out = tmp_path / "test.txt"
    write_text(out, "résumé")
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600
    with pytest.raises(AuditError):
        write_text(out, "overwrite")
    assert out.read_bytes() == "résumé".encode()


@pytest.mark.skipif(os.name == "nt", reason="Windows may not grant symlink privileges")
def test_cannot_follow_symlink(tmp_path):
    link, target = tmp_path / "link", tmp_path / "target"
    link.symlink_to(target)
    with pytest.raises(AuditError):
        write_text(link, "private")
    assert not target.exists()


def test_failed_exports_are_removed(tmp_path):
    out = tmp_path / "test"
    with pytest.raises(RuntimeError), private_file(out) as stream:
        stream.write(b"incomplete")
        raise RuntimeError
    assert not out.exists()


def test_invalid_paths(tmp_path):
    from pathlib import Path

    with pytest.raises(AuditError):
        local_path(Path(r"\\example.invalid\share\report.html"))
    with pytest.raises(AuditError):
        write_text(tmp_path / "missing" / "test", "")
