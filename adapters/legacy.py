"""Original source-only data adapters, isolated from the reporting wheel."""

import contextlib
import struct
import threading
import uuid

from logondigest.exceptions import AuditError
from logondigest.validation import inherited

from .transport import directory_server

PATH_ATTRS = {
    "scriptPath": "logonscript",
    "homeDirectory": "homedir",
    "profilePath": "profile",
    "msTSHomeDirectory": "tshome",
    "msTSProfilePath": "tsprofile",
}

ATTRS = ["sAMAccountName", "objectSid", "distinguishedName", "nTSecurityDescriptor"] + list(
    PATH_ATTRS
)

FILTER = (
    "(&(|(objectClass=user)(objectClass=computer)(objectClass=group))"
    "(|(scriptPath=*)(homeDirectory=*)(profilePath=*)"
    "(msTSHomeDirectory=*)(msTSProfilePath=*)"
    "(objectClass=group)(objectClass=user)))"
)


def sid_to_str(raw):
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else b""
    if isinstance(raw, str):
        return raw
    if not raw or len(raw) < 8:
        return ""
    rev, count = raw[0], raw[1]
    if len(raw) != 8 + count * 4:
        return ""
    auth = int.from_bytes(raw[2:8], "big")
    subs = [
        int.from_bytes(raw[8 + i * 4 : 12 + i * 4], "little")
        for i in range(count)
        if len(raw) >= 12 + i * 4
    ]
    return f"S-{rev}-{auth}-{'-'.join(str(s) for s in subs)}"


def guid_to_str(raw):
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else b""
    if not raw or len(raw) != 16:
        return ""
    return str(uuid.UUID(bytes_le=raw)).lower()


def _one(v):
    if isinstance(v, (list, tuple)):
        return v[0] if v else ""
    return v or ""


def normalize_unc(value, domain):
    v = (value or "").strip()
    if v.startswith("\\\\"):
        return v, False
    if len(v) > 2 and v[1] == ":":
        return v, True
    return f"\\\\{domain.lower()}\\NETLOGON\\{v}", False


def split_unc(unc):
    """\\\\hote\\partage\\chemin -> (hote, partage, chemin), chemin complet."""
    parts = unc.lstrip("\\").split("\\", 2)
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], parts[1], ""
    # str.split() always returns at least one field, even for empty input.
    return parts[0], "", ""


def bits(mask, table):
    return [name for name, bit in table.items() if mask & bit]


def dn_to_domain(dn):
    return ".".join(
        part.split("=", 1)[1] for part in dn.split(",") if part.upper().startswith("DC=")
    )


def discover_domain(dc):
    from ldap3 import BASE, Connection

    conn = Connection(
        directory_server(dc), auto_bind=False, auto_referrals=False, receive_timeout=10
    )
    try:
        if not conn.bind():
            return None
        ok = conn.search(
            search_base="",
            search_filter="(objectClass=*)",
            search_scope=BASE,
            attributes=["rootDomainNamingContext", "defaultNamingContext"],
        )
        if not ok:
            return None
        dn = ""
        if conn.entries:
            e = conn.entries[0]
            dn = str(e["rootDomainNamingContext"] or e["defaultNamingContext"])
        return dn_to_domain(dn) or None
    finally:
        conn.unbind()


def ldap_bind(dc, user, password, domain=""):
    from ldap3 import NTLM, Connection

    ident = f"{domain}\\{user}" if domain else user
    conn = Connection(
        directory_server(dc),
        user=ident,
        password=password,
        authentication=NTLM,
        auto_bind=False,
        auto_referrals=False,
        raise_exceptions=True,
        receive_timeout=20,
    )
    try:
        if conn.bind():
            return conn
    except Exception:
        conn.unbind()
        raise AuditError("Secure directory connection failed.") from None
    conn.unbind()
    raise AuditError("Secure directory authentication refused.")


def discover_contexts(conn):
    """rootDSE : contexte de nommage, configuration, domaine."""
    from ldap3 import BASE

    ok = conn.search(
        search_base="",
        search_filter="(objectClass=*)",
        search_scope=BASE,
        attributes=[
            "defaultNamingContext",
            "configurationNamingContext",
            "rootDomainNamingContext",
        ],
    )
    if not ok or not conn.entries:
        raise AuditError("Cannot read directory context.")
    e = conn.entries[0]
    base = str(e["defaultNamingContext"])
    cfg = str(e["configurationNamingContext"])
    root = str(e["rootDomainNamingContext"])
    if not base or not cfg:
        raise AuditError("Incomplete directory context.")
    return base, cfg, dn_to_domain(root or base)


def _check_response(result, *, final=False):
    if (
        not isinstance(result, dict)
        or type(result.get("result")) is not int
        or result["result"] != 0
        or result.get("referrals")
    ):
        raise AuditError("Incomplete directory response. No audit was exported.")
    if final:
        # A nonempty continuation cookie means that a page is still outstanding.
        controls = result.get("controls", {})
        if not isinstance(controls, dict):
            raise AuditError("Incomplete paging controls. No audit was exported.")
        if "1.2.840.113556.1.4.319" in controls:
            page = controls["1.2.840.113556.1.4.319"]
            values = page.get("value") if isinstance(page, dict) else None
            if not isinstance(values, dict) or values.get("cookie") not in (b"", ""):
                raise AuditError("Incomplete last page. No audit was exported.")


def paged(conn, base, flt, attrs):
    from ldap3 import SUBTREE

    pages = conn.extend.standard.paged_search(
        search_base=base,
        search_filter=flt,
        search_scope=SUBTREE,
        attributes=attrs,
        paged_size=500,
        generator=True,
    )
    # The iterator may return rows before an error, or no rows on a refused read.
    # Do not let either case reach serialization as a successful collection.
    for row in pages:
        _check_response(conn.result)
        if not isinstance(row, dict) or row.get("type") != "searchResEntry":
            raise AuditError("Incomplete directory response. No audit was exported.")
        yield row
    _check_response(conn.result, final=True)


def schema_base(cfg_nc):
    """configurationNamingContext contient deja CN=Configuration,..."""
    if cfg_nc.lower().startswith("cn=configuration"):
        return "CN=Schema," + cfg_nc
    return "CN=Schema,CN=Configuration," + cfg_nc


def rights_base(cfg_nc):
    if cfg_nc.lower().startswith("cn=configuration"):
        return "CN=Extended-Rights," + cfg_nc
    return "CN=Extended-Rights,CN=Configuration," + cfg_nc


def load_attribute_map(conn, cfg_nc):
    """schemaIDGUID -> nom d'attribut (minuscules)."""
    base = schema_base(cfg_nc)
    out = {}
    for e in paged(
        conn, base, "(objectClass=attributeSchema)", ["lDAPDisplayName", "schemaIDGUID"]
    ):
        a = e["attributes"]
        g, n = guid_to_str(a.get("schemaIDGUID")), _one(a.get("lDAPDisplayName"))
        if g and n:
            out[g] = n.lower()
    return out


def load_rights_map(conn, cfg_nc):
    """rightsGuid -> nom du droit etendu."""
    base = rights_base(cfg_nc)
    out = {}
    for e in paged(conn, base, "(objectClass=controlAccessRight)", ["displayName", "rightsGuid"]):
        a = e["attributes"]
        g, n = _one(a.get("rightsGuid")), _one(a.get("displayName"))
        if g and n:
            out[str(g).lower()] = n
    return out


def collect_objects(conn, base_dn, *, include_ldif=False):
    """Retourne (objets, dump LDIF)."""
    objs, ldif = [], []
    for e in paged(conn, base_dn, FILTER, ATTRS):
        a = e["attributes"]
        obj = {
            "dn": e["dn"],
            "sam": _one(a.get("sAMAccountName")),
            "sid": sid_to_str(a.get("objectSid")),
            "sd": a.get("nTSecurityDescriptor"),
            "paths": {k: _one(a.get(k)) for k in PATH_ATTRS if a.get(k)},
        }
        objs.append(obj)
        if not include_ldif:
            continue
        lines = [
            "dn: " + obj["dn"],
            "sAMAccountName: " + str(obj["sam"]),
            "objectSid: " + obj["sid"],
        ]
        for k, v in obj["paths"].items():
            lines.append(f"{k}: {v}")
        ldif.append("\n".join(lines) + "\n")
    return objs, "\n".join(ldif)


# ---------------------------------------------------------------- GPO


def smb_read_text(pool, unc, limit=1 << 20):
    """Missing optional files are distinct from a failed or truncated read."""
    host, share, path = split_unc(unc)
    if not host or not share or not path:
        raise AuditError("Incomplete policy reference.")
    data = bytearray()

    def append(block):
        if len(data) + len(block) > limit:
            raise AuditError("Policy file exceeds the review limit.")
        data.extend(block)

    try:
        conn = pool.conn(host)
        try:
            conn.getFile(share, path, append)
        except FileNotFoundError:
            if data:
                raise AuditError("Interrupted policy read.") from None
            return None
        except Exception as exc:
            status = getattr(exc, "getErrorCode", None)
            if not data and callable(status) and status() in {0xC0000034, 0xC000003A}:
                return None
            raise
        encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        return data.decode(encoding)
    except AuditError:
        raise
    except Exception:
        raise AuditError("Incomplete policy read. No audit was exported.") from None


def parse_scripts_ini(text):
    """Noms de scripts declares dans un Scripts.ini / psscripts.ini."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("[") or line.startswith(";"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip().lower().endswith("cmdline") and value.strip():
            out.append(value.strip())
    return out


def collect_gpo_scripts(conn, base_dn, pool):
    """Scripts de logon/startup appliques par GPO, resolus en UNC."""
    found = []
    attrs = ["displayName", "gPCFileSysPath", "objectGUID", "nTSecurityDescriptor"]
    for e in paged(conn, base_dn, "(objectClass=groupPolicyContainer)", attrs):
        a = e["attributes"]
        sysvol = _one(a.get("gPCFileSysPath")).rstrip("\\")
        if not sysvol:
            raise AuditError("Missing policy reference.")
        guid = guid_to_str(a.get("objectGUID"))
        name = _one(a.get("displayName"))
        for kind, sub, ini in (
            ("logon", "\\User\\Scripts\\Logon", "scripts.ini"),
            ("startup", "\\Machine\\Scripts\\Startup", "scripts.ini"),
            ("logon", "\\User\\Scripts\\Logon", "psscripts.ini"),
            ("startup", "\\Machine\\Scripts\\Startup", "psscripts.ini"),
        ):
            base = sysvol + sub
            text = smb_read_text(pool, base + "\\" + ini)
            if not text:
                continue
            for script in parse_scripts_ini(text):
                if script.upper().startswith("\\\\"):
                    unc = script
                else:
                    unc = base + "\\" + script.lstrip("\\")
                found.append({"unc": unc, "gpo_guid": guid, "gpo_name": name, "kind": kind})
    return found


# ---------------------------------------------------------------- SD parsing


def dacl_present(raw):
    """Vrai si le descripteur annonce un DACL (SE_DACL_PRESENT, bit 0x0004)."""
    if not raw or len(raw) < 20:
        return False
    return struct.unpack("<H", raw[2:4])[0] & 0x0004 != 0


def parse_dacl(raw):
    """[(sid, allow, mask, object_guid, inherited)] ; guid vide si ACE generique.

    Les ACE INHERIT_ONLY (0x08) ne s'appliquent pas a l'objet lui-meme : les
    garder produit des droits qui n'existent pas.
    """
    from impacket.ldap.ldaptypes import SR_SECURITY_DESCRIPTOR

    sd = SR_SECURITY_DESCRIPTOR()
    sd.fromString(raw)
    dacl = sd["Dacl"]
    if not dacl_present(raw) or not dacl:
        raise ValueError("No verifiable DACL.")
    data = dacl["Data"]
    aces = data if isinstance(data, list) else getattr(data, "aces", None)
    if aces is None or len(aces) != dacl["AceCount"]:
        raise ValueError("Incomplete DACL.")
    out = []
    for ace in aces:
        body = ace["Ace"]
        if "Sid" not in body.fields or ace["AceType"] not in (0x00, 0x01, 0x05, 0x06):
            raise ValueError("Unsupported or conditional entry.")
        flags = ace["AceFlags"]
        if flags & 0x08:  # INHERIT_ONLY : inactif ici
            continue
        sid = body["Sid"].formatCanonical()
        mask = body["Mask"]["Mask"]
        allow = ace["AceType"] in (0x00, 0x05)
        obj_guid = ""
        if "Flags" in body.fields and body["Flags"] & 0x01 and "ObjectType" in body.fields:
            obj_guid = guid_to_str(body["ObjectType"])
        out.append((sid, allow, mask, obj_guid, inherited(flags)))
    return out


class SmbPool:
    """Une connexion SMB par (hote, thread), reutilisee pour tous les chemins.

    Sans pool, 5 000 homeDirectory = 5 000 logins SMB successifs. Ici chaque
    thread ouvre une session par hote et la garde jusqu'a la fin du run.
    """

    def __init__(self, creds):
        self.creds = creds
        self.local = threading.local()
        self.lock = threading.Lock()
        self.all = []

    def conn(self, host):
        cache = getattr(self.local, "conns", None)
        if cache is None:
            cache = {}
            self.local.conns = cache
        cached = cache.get(host)
        if cached is not None:
            return cached
        from impacket.smbconnection import SMBConnection

        conn = SMBConnection(host, host, sess_port=445, timeout=8)
        try:
            conn.login(self.creds["user"], self.creds["password"], self.creds["domain"])
        except Exception:
            with contextlib.suppress(Exception):
                conn.close()
            raise AuditError("File session unavailable.") from None
        cache[host] = conn
        with self.lock:
            self.all.append(conn)
        return conn

    def close(self):
        for conn in self.all:
            with contextlib.suppress(Exception):
                conn.logoff()
            with contextlib.suppress(Exception):
                conn.close()
        self.all = []
        self.local = threading.local()
        self.creds = {}


def read_file_aces(unc, pool):
    """An unreadable ACL stays unknown. Never change host or call an external client."""
    from impacket import smb3

    host, share, path = split_unc(unc)
    if not host or not share:
        return None, "invalid reference"
    try:
        conn = pool.conn(host)
        tid = conn.connectTree(share)
        try:
            for creation_option in (0x00000040, 0x00000001):
                try:
                    fid = conn.openFile(
                        tid, path, desiredAccess=0x00020000, creationOption=creation_option
                    )
                    try:
                        raw = conn.getSMBServer().queryInfo(
                            tid, fid, infoType=smb3.SMB2_0_INFO_SECURITY, fileInfoClass=0
                        )
                    finally:
                        conn.closeFile(tid, fid)
                    return parse_dacl(raw), None
                except ImportError:
                    raise
                except Exception as exc:
                    if "0xc00000ba" not in str(exc):
                        break
        finally:
            conn.disconnectTree(tid)
    except (ImportError, AuditError):
        raise
    except Exception:
        return None, "unreadable"
    return None, "unreadable"
