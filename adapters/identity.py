"""Stable, local pseudonyms for matching authorized reviews without exporting names."""

import hashlib
import hmac
import json
import os
import secrets
import stat
from pathlib import Path

from logondigest.config import local_path
from logondigest.exceptions import AuditError
from logondigest.reporting.files import private_file


def identity_path() -> Path:
    return Path.home() / ".local" / "state" / "logondigest" / "identity.key"


def load_identity_key() -> bytes:
    """One permanent, private seed per local account. Never store login credentials."""
    path = local_path(identity_path())
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.is_symlink():
        raise AuditError("The identity store cannot be a symbolic link.")
    if os.name == "posix":
        directory = path.parent.stat()
        if directory.st_uid != os.getuid() or stat.S_IMODE(directory.st_mode) & 0o022:
            raise AuditError("Only the current user may control the identity store.")
    if not path.exists():
        key = secrets.token_bytes(32)
        with private_file(path) as output:
            output.write(key)
        return key
    if not path.is_file():
        raise AuditError("Invalid identity store.")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if os.name == "posix" and (
            stat.S_IMODE(info.st_mode) & 0o077 or info.st_uid != os.getuid()
        ):
            raise AuditError("The identity key must be private and owned by the current user.")
        key = stream.read(33)
    if len(key) != 32:
        raise AuditError("Invalid identity key. Restore the original to compare past audits.")
    return key


def pseudonym(key: bytes, kind: str, *parts: str) -> str:
    payload = json.dumps(["logondigest.audit/2", kind, *parts], separators=(",", ":")).encode()
    return hmac.new(key, payload, hashlib.sha256).hexdigest()[:32]
