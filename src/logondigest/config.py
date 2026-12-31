"""Network boundaries and local file policy. No I/O during import."""

from dataclasses import dataclass
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from .exceptions import AuditError


@dataclass(frozen=True)
class Scope:
    paths: bool
    objects: bool
    read_acls: bool
    read_gpo: bool

    @classmethod
    def from_flags(cls, mode: str, *, no_acl: bool, no_gpo: bool) -> "Scope":
        if mode not in {"paths", "objects", "all"}:
            raise AuditError("Invalid collection mode.")
        paths = mode in {"paths", "all"}
        smb = paths and not no_acl
        return cls(paths, mode != "paths", smb, smb and not no_gpo)


def check_dc(host: str) -> None:
    """ldap3 accepts URL overrides and host:port. Only accept bare hosts."""
    if not host or any(c in host for c in "/\\@?#") or any(ord(c) <= 32 for c in host):
        raise AuditError("Expected a bare host name or IP address.")
    if ":" in host:
        try:
            ip_address(host)
        except ValueError:
            raise AuditError("Custom directory ports are not allowed.") from None


def require_https(url: str) -> None:
    try:
        parts = urlsplit(url)
        valid = (
            parts.scheme == "https"
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
            and not parts.fragment
            and not parts.query
            and parts.port != 0
            and "\\" not in url
            and all(32 < ord(c) < 127 for c in url)
        )
    except ValueError:
        valid = False
    if not valid:
        raise AuditError("Expected an HTTPS URL without embedded credentials, query or fragment.")


def local_path(path: Path) -> Path:
    if str(path).startswith(("//", "\\\\")) or not path.name:
        raise AuditError("Choose a local file path.")
    return path
