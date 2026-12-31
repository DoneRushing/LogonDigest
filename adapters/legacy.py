"""Original source-only data adapters, isolated from the reporting wheel."""

import os
import shutil
import struct
import subprocess
import tempfile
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
    auth = int.from_bytes(raw[2:8], "big")
    subs = [
        int.from_bytes(raw[8 + i * 4 : 12 + i * 4], "little")
        for i in range(count)
        if len(raw) >= 12 + i * 4
    ]
    return "S-%d-%d-%s" % (rev, auth, "-".join(str(s) for s in subs))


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
    return "\\\\%s\\NETLOGON\\%s" % (domain.lower(), v), False


def split_unc(unc):
    """\\\\hote\\partage\\chemin -> (hote, partage, chemin), chemin complet."""
    parts = unc.lstrip("\\").split("\\", 2)
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], parts[1], ""
    if len(parts) == 1:
        return parts[0], "", ""
    return "", "", ""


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
        conn.search(
            search_base="",
            search_filter="(objectClass=*)",
            search_scope=BASE,
            attributes=["rootDomainNamingContext", "defaultNamingContext"],
        )
        dn = ""
        if conn.entries:
            e = conn.entries[0]
            dn = str(e["rootDomainNamingContext"] or e["defaultNamingContext"])
        return dn_to_domain(dn) or None
    finally:
        conn.unbind()


def ldap_bind(dc, user, password, domain=""):
    from ldap3 import NTLM, Connection

    ident = "%s\\%s" % (domain, user) if domain else user
    conn = Connection(
        directory_server(dc),
        user=ident,
        password=password,
        authentication=NTLM,
        auto_bind=False,
        auto_referrals=False,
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

    conn.search(
        search_base="",
        search_filter="(objectClass=*)",
        search_scope=BASE,
        attributes=[
            "defaultNamingContext",
            "configurationNamingContext",
            "rootDomainNamingContext",
        ],
    )
    if not conn.entries:
        raise AuditError("Cannot read directory context.")
    e = conn.entries[0]
    base = str(e["defaultNamingContext"])
    cfg = str(e["configurationNamingContext"])
    root = str(e["rootDomainNamingContext"])
    return base, cfg, dn_to_domain(root or base)


def paged(conn, base, flt, attrs):
    from ldap3 import SUBTREE

    return conn.extend.standard.paged_search(
        search_base=base,
        search_filter=flt,
        search_scope=SUBTREE,
        attributes=attrs,
        paged_size=500,
        generator=True,
    )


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
        if e.get("type") != "searchResEntry":
            continue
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
        if e.get("type") != "searchResEntry":
            continue
        a = e["attributes"]
        g, n = _one(a.get("rightsGuid")), _one(a.get("displayName"))
        if g and n:
            out[str(g).lower()] = n
    return out


def collect_objects(conn, base_dn):
    """Retourne (objets, dump LDIF)."""
    objs, ldif = [], []
    for e in paged(conn, base_dn, FILTER, ATTRS):
        if e.get("type") != "searchResEntry":
            continue
        a = e["attributes"]
        obj = {
            "dn": e["dn"],
            "sam": _one(a.get("sAMAccountName")),
            "sid": sid_to_str(a.get("objectSid")),
            "sd": a.get("nTSecurityDescriptor"),
            "paths": {k: _one(a.get(k)) for k in PATH_ATTRS if a.get(k)},
        }
        objs.append(obj)
        lines = [
            "dn: " + obj["dn"],
            "sAMAccountName: " + str(obj["sam"]),
            "objectSid: " + obj["sid"],
        ]
        for k, v in obj["paths"].items():
            lines.append("%s: %s" % (k, v))
        ldif.append("\n".join(lines) + "\n")
    return objs, "\n".join(ldif)


# ---------------------------------------------------------------- GPO


def smb_read_text(pool, creds, unc, limit=1 << 20):
    """Lit un fichier texte sur un partage (scripts.ini, psscripts.ini)."""
    host, share, path = split_unc(unc)
    if not host or not share:
        return None
    targets = [host] if host.lower() == "localhost" else [host, creds["dc"]]
    for target in targets:
        conn = None
        try:
            if pool is not None:
                conn = pool.conn(target)
            else:
                from impacket.smbconnection import SMBConnection

                conn = SMBConnection(target, target, sess_port=445, timeout=8)
                conn.login(
                    creds["user"],
                    creds["password"],
                    creds["domain"],
                    creds["lmhash"],
                    creds["nthash"],
                )
            chunks = []
            conn.getFile(share, path, lambda data: chunks.append(data))
            if pool is None:
                conn.logoff()
            data = b"".join(chunks)[:limit]
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                return data.decode("utf-16", errors="ignore")
            return data.decode("utf-8", errors="ignore")
        except Exception:
            if pool is None and conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            continue
    return None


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


def collect_gpo_scripts(conn, base_dn, creds, pool):
    """Scripts de logon/startup appliques par GPO, resolus en UNC."""
    found = []
    attrs = ["displayName", "gPCFileSysPath", "objectGUID", "nTSecurityDescriptor"]
    for e in paged(conn, base_dn, "(objectClass=groupPolicyContainer)", attrs):
        if e.get("type") != "searchResEntry":
            continue
        a = e["attributes"]
        sysvol = _one(a.get("gPCFileSysPath")).rstrip("\\")
        if not sysvol:
            continue
        guid = guid_to_str(a.get("objectGUID"))
        name = _one(a.get("displayName"))
        for kind, sub, ini in (
            ("logon", "\\User\\Scripts\\Logon", "scripts.ini"),
            ("startup", "\\Machine\\Scripts\\Startup", "scripts.ini"),
            ("logon", "\\User\\Scripts\\Logon", "psscripts.ini"),
            ("startup", "\\Machine\\Scripts\\Startup", "psscripts.ini"),
        ):
            base = sysvol + sub
            text = smb_read_text(pool, creds, base + "\\" + ini)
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


WELL_KNOWN_PRINCIPALS = {
    "everyone": "S-1-1-0",
    "nt authority\\authenticated users": "S-1-5-11",
    "nt authority\\system": "S-1-5-18",
    "nt authority\\service": "S-1-5-6",
    "nt authority\\local service": "S-1-5-19",
    "nt authority\\network service": "S-1-5-20",
    "nt authority\\network": "S-1-5-2",
    "nt authority\\anonymous logon": "S-1-5-7",
    "builtin\\administrators": "S-1-5-32-544",
    "builtin\\users": "S-1-5-32-545",
    "builtin\\guests": "S-1-5-32-546",
    "builtin\\account operators": "S-1-5-32-548",
    "builtin\\server operators": "S-1-5-32-549",
    "builtin\\print operators": "S-1-5-32-550",
    "builtin\\backup operators": "S-1-5-32-551",
    "creator owner": "S-1-3-0",
    "creator group": "S-1-3-1",
    "owner rights": "S-1-3-4",
}

RIGHT_WORDS = {
    "FULL": 0x10000000,
    "ALL": 0x10000000,
    "WRITE": 0x40000000,
    "CHANGE": 0x40000000,
    "MODIFY": 0x40000000,
    "READ": 0x00000001,
    "EXECUTE": 0x00000001,
    "NONE": 0,
}


def aces_via_smbcacls(host, share, path, creds, resolve=None):
    """Repli quand QUERY_INFO renvoie un descripteur vide.

    Certains serveurs (observed: Server 2019) renvoient un SD sans DACL a
    impacket alors que le client Samba lit l'ACL reelle du meme fichier.
    """
    exe = shutil.which("smbcacls")
    if not exe:
        return None, "smbcacls absent, repli indisponible"
    cred = tempfile.NamedTemporaryFile("w", delete=False, suffix=".cred")
    try:
        cred.write(
            "username = %s\\%s\npassword = %s\ndomain = %s\n"
            % (creds["domain"], creds["user"], creds["password"], creds["domain"])
        )
        cred.close()
        os.chmod(cred.name, 0o600)
        out = subprocess.run(
            [exe, "//%s/%s" % (host, share), path, "-A", cred.name],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if out.returncode:
            return None, "unreadable"
        text = out.stdout or ""
    except Exception as exc:
        return None, "smbcacls: %s" % exc
    finally:
        try:
            os.unlink(cred.name)
        except Exception:
            pass

    if "ACL:" not in text:
        tail = (text.strip().splitlines() or ["smbcacls: aucun ACL"])[-1]
        return None, tail[:160]

    aces, unresolved = [], set()
    for line in text.splitlines():
        if not line.startswith("ACL:"):
            continue
        principal, _, body = line[4:].partition(":")
        parts = body.split("/")
        if len(parts) != 3 or parts[0].upper() not in ("ALLOWED", "DENIED"):
            return None, "incomplete"
        verdict = parts[0].upper()
        flags = parts[1].upper() if len(parts) > 1 else ""
        raw_rights = parts[2] if len(parts) > 2 else "0"
        flag_names = set(flags.split("|"))
        if flags.lower().startswith("0x") or flags.isdecimal():
            try:
                flag_bits = int(flags, 16 if flags.lower().startswith("0x") else 10)
            except ValueError:
                return None, "incomplete"
            if flag_bits & 0x08:
                continue
            was_inherited = inherited(flag_bits)
        elif flag_names <= {"", "CI", "OI", "IO", "NP", "I", "ID"}:
            if "IO" in flag_names:
                continue
            was_inherited = bool(flag_names & {"I", "ID"})
        else:
            return None, "incomplete"
        allow = verdict.startswith("ALLOW")
        word = RIGHT_WORDS.get(raw_rights.upper())
        if word is not None:
            mask = word
        else:
            try:
                mask = (
                    int(raw_rights, 16) if raw_rights.lower().startswith("0x") else int(raw_rights)
                )
            except ValueError:
                return None, "incomplete"
        low = principal.lower()
        sid = WELL_KNOWN_PRINCIPALS.get(low)
        if sid is None and resolve:
            name = principal.split("\\")[-1].lower()
            sid = resolve.get(name) or resolve.get(low)
        if not sid:
            unresolved.add(principal)
            continue
        aces.append((sid, allow, mask, "", was_inherited))

    if unresolved:
        return None, "principaux non resolus: %s" % ", ".join(sorted(unresolved))[:120]
    return aces, None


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
        self.opened = 0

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
        conn.login(
            self.creds["user"],
            self.creds["password"],
            self.creds["domain"],
            self.creds["lmhash"],
            self.creds["nthash"],
        )
        cache[host] = conn
        with self.lock:
            self.all.append(conn)
            self.opened += 1
        return conn

    def drop(self, host):
        cache = getattr(self.local, "conns", None) or {}
        conn = cache.pop(host, None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def close(self):
        for conn in self.all:
            try:
                conn.logoff()
            except Exception:
                pass
        self.all = []


def read_file_aces(unc, creds, resolve=None, pool=None):
    from impacket import smb3

    host, share, path = split_unc(unc)
    if not host or not share:
        return None, "UNC invalide"
    targets = [host] if host.lower() in ("localhost",) else [host, creds["dc"]]
    last = ""
    for target in targets:
        conn = None
        try:
            if pool is not None:
                conn = pool.conn(target)
            else:
                from impacket.smbconnection import SMBConnection

                conn = SMBConnection(target, target, sess_port=445, timeout=8)
                conn.login(
                    creds["user"],
                    creds["password"],
                    creds["domain"],
                    creds["lmhash"],
                    creds["nthash"],
                )
            tid = conn.connectTree(share)
            raw, last_err = None, ""
            # un fichier et un repertoire ne s'ouvrent pas avec les memes options
            for creation_option in (0x00000040, 0x00000001):
                try:
                    fid = conn.openFile(
                        tid, path, desiredAccess=0x00020000, creationOption=creation_option
                    )
                    raw = conn.getSMBServer().queryInfo(
                        tid, fid, infoType=smb3.SMB2_0_INFO_SECURITY, fileInfoClass=0
                    )
                    break
                except Exception as exc:
                    last_err = str(exc)
                    if "0xc00000ba" not in str(exc):
                        break
            conn.disconnectTree(tid)
            if pool is None:
                conn.logoff()
            if raw is None:
                last = "%s: %s" % (target, last_err)
                continue
            if len(raw) < 20:
                return None, "invalid descriptor"
            if not dacl_present(raw):
                # SD vide : le serveur n'a pas renvoye de DACL. Ne pas le lire
                # comme "personne ne peut ecrire" ; tenter le repli Samba.
                fb, ferr = aces_via_smbcacls(target, share, path, creds, resolve)
                if fb is not None:
                    return fb, None
                last = "%s: SD vide (aucun DACL renvoye ; %s)" % (target, ferr)
                continue
            return parse_dacl(raw), None
        except Exception as exc:
            last = "%s: %s" % (target, exc)
        finally:
            if conn is not None and pool is None:
                try:
                    conn.close()
                except Exception:
                    pass
    return None, last
