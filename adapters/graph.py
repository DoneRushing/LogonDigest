"""Serialization of existing observations."""

import hashlib
import json
import secrets
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from logondigest.exceptions import AuditError
from logondigest.models import Collection, Confidence, Observation, Reason, Report, Subject
from logondigest.validation import assessment

from .identity import pseudonym
from .legacy import (
    PATH_ATTRS,
    SmbPool,
    _one,
    bits,
    normalize_unc,
    parse_dacl,
    read_file_aces,
    sid_to_str,
)

FILE_WRITE_MASKS = {
    "GenericAll": 0x10000000,
    "GenericWrite": 0x40000000,
    "WriteData": 0x00000002,
    "AppendData": 0x00000004,
    "WriteDAC": 0x00040000,
    "WriteOwner": 0x00080000,
}

ADS_WRITE_PROP = 0x00000020
ADS_CONTROL_ACCESS = 0x00000100
AD_WRITE_MASKS = {
    "GenericAll": 0x10000000,
    "GenericWrite": 0x40000000,
    "WriteProperty": ADS_WRITE_PROP,
    "ControlAccess": ADS_CONTROL_ACCESS,
    "CreateChild": 0x00000001,
    "DeleteChild": 0x00000002,
    "WriteDAC": 0x00040000,
    "WriteOwner": 0x00080000,
}


def nid(prefix, value):
    return f"{prefix}-{hashlib.sha1(value.lower().encode()).hexdigest()[:16]}"


def matcher(sid, kind=None):
    m = {
        "match_by": "property",
        "property_matchers": [{"key": "objectid", "operator": "equals", "value": sid}],
    }
    if kind:
        m["kind"] = kind
    return m


def _canonical(value: str) -> str:
    return unicodedata.normalize("NFC", value.strip()).casefold()


def _object_records(objs):
    """Keep contradictory identities out of both the numerator and denominator."""
    by_id: dict[tuple[str, str], dict] = {}
    conflicts: set[tuple[str, str]] = set()
    uncertain: set[tuple[str, str]] = set()
    by_name: dict[str, tuple[str, str]] = {}
    contexts: dict[tuple[tuple[str, str], str], str] = {}
    occurrences: dict[tuple[str, str], int] = {}
    for row in objs:
        sid = _canonical(sid_to_str(row.get("sid")))
        dn = _canonical(row.get("dn") or "")
        domain = _canonical(row.get("domain") or "")
        if not sid and not dn:
            raise AuditError("Object without a reliable identity. Audit incomplete.")
        key = ("sid", sid) if sid else ("dn", dn)
        occurrences[key] = occurrences.get(key, 0) + 1
        # A name alone is insufficient to join a row to a known SID. Never count
        # the same name twice when a SID is missing or different in another copy.
        if dn:
            previous = by_name.setdefault(dn, key)
            if previous != key:
                uncertain.update((previous, key))
        for field, value in (("domain", domain), ("dn", dn)):
            if value and contexts.setdefault((key, field), value) != value:
                uncertain.add(key)
        if key in by_id:
            if not sid:
                # A repeated name with no SID on either row is not a verified duplicate.
                uncertain.add(key)
            if _one(by_id[key].get("sd")) != _one(row.get("sd")):
                conflicts.add(key)
        else:
            by_id[key] = row
    for key in uncertain:
        del by_id[key]
    return by_id, conflicts, sum(occurrences[key] for key in uncertain)


def build_payload(
    objs,
    domain,
    creds,
    attrmap,
    rightsmap,
    paths=True,
    objects=True,
    read_acls=True,
    threads=8,
    gpo_scripts=None,
    identity_key=None,
):
    nodes, edges, seen = [], [], set()
    paths_seen = {}
    path_reasons = {}
    observations = []
    # Only the source CLI persists a seed, and only for an explicitly requested audit.
    seed = identity_key if identity_key is not None else secrets.token_bytes(32)
    space = pseudonym(seed, "identity-space")
    duplicates = 0
    by_id, conflicts, ambiguous = _object_records(objs) if objects else ({}, set(), 0)
    path_ids = {}

    def record(scope, uid, reason):
        label = ("Path " if scope is Subject.PATH else "Object ") + uid[:16]
        observations.append(Observation(label, scope, reason, uid))

    def add_edge(edge):
        declaration = edge["kind"] == "LogonPath_UsedBy"
        edge.setdefault("properties", {}).update(
            {
                "confidence": Confidence.CONFIRMED.value
                if declaration
                else Confidence.POTENTIAL.value,
                "evidence": "declared_reference" if declaration else "allow_entry",
            }
        )
        key = json.dumps(edge, sort_keys=True)
        if key not in seen:
            seen.add(key)
            edges.append(edge)

    remote = []

    def target_node(unc, source_attr, detail, dom, local, subject=""):
        # A local declaration belongs to one source context, even for equal strings.
        parts = [_canonical(unc)]
        if local:
            parts.extend((_canonical(dom), _canonical(subject)))
        key = nid("logonpath", json.dumps(parts) if local else parts[0])
        if key not in paths_seen:
            path_ids[key] = pseudonym(seed, "path", *parts)
            paths_seen[key] = {
                "id": key,
                "kinds": ["LogonPath_Target"],
                "properties": {
                    "path": unc,
                    "source_attr": source_attr,
                    "kind_detail": detail,
                    "domain": dom,
                    "local_only": local,
                    "acl_readable": False,
                },
            }
            nodes.append(paths_seen[key])
            path_reasons[key] = Reason.LOCAL if local else Reason.SKIPPED
            if not local and read_acls:
                remote.append((key, unc))
        return key

    # ---- 1. chemins declares sur les objets
    if paths:
        for o in objs:
            sid = sid_to_str(o.get("sid")).strip()
            if not sid:
                if o.get("paths"):
                    raise AuditError("Unattributable path reference. Audit incomplete.")
                continue
            dom = o.get("domain") or domain
            for attr, value in (o.get("paths") or {}).items():
                unc, local = normalize_unc(value, dom)
                key = target_node(unc, attr, PATH_ATTRS[attr], dom, local, sid)
                add_edge(
                    {
                        "kind": "LogonPath_UsedBy",
                        "start": {"match_by": "id", "value": key},
                        "end": matcher(sid, "User"),
                    }
                )

    # ---- 2. scripts pousses par GPO
    for g in (gpo_scripts or []) if paths and read_acls else []:
        unc = g["unc"]
        key = target_node(
            unc, "gpoScriptsIni", g.get("kind", "logon"), g.get("domain") or domain, False
        )
        node = paths_seen[key]
        if g.get("gpo_name") and not node["properties"].get("gpo"):
            node["properties"]["gpo"] = g["gpo_name"]
        if g.get("gpo_guid"):
            add_edge(
                {
                    "kind": "LogonPath_UsedBy",
                    "start": {"match_by": "id", "value": key},
                    "end": matcher(g["gpo_guid"], "GPO"),
                }
            )

    # ---- 3. ACL des fichiers, en parallele
    if remote:
        pool = SmbPool(creds)
        try:
            with ThreadPoolExecutor(max_workers=max(1, threads)) as ex:
                results = list(
                    ex.map(
                        lambda item: (item[0], read_file_aces(item[1], pool)),
                        remote,
                    )
                )
        finally:
            pool.close()
        for key, (aces, error) in results:
            node = paths_seen[key]
            if aces is None or error:
                path_reasons[key] = Reason.UNREADABLE
                continue
            node["properties"]["acl_readable"] = True
            candidates = [entry for entry in aces if bits(entry[2], FILE_WRITE_MASKS)]
            principals = {entry[0] for entry in candidates if entry[1]}
            reason = assessment(
                has_allow=bool(principals),
                has_deny=any(not entry[1] for entry in candidates),
                incomplete=any(entry[3] for entry in candidates),
            )
            path_reasons[key] = reason
            if reason not in (Reason.ALLOW, Reason.NO_MATCH):
                continue
            node["properties"]["observed_allow_count"] = len(principals)
            for asid, allow, mask, _g, inherited in candidates:
                if not allow:
                    continue
                rights = bits(mask, FILE_WRITE_MASKS)
                add_edge(
                    {
                        "kind": "LogonPath_Write",
                        "start": matcher(asid),
                        "end": {"match_by": "id", "value": key},
                        "properties": {"rights": ",".join(rights), "inherited": inherited},
                    }
                )

    for key, node in paths_seen.items():
        record(Subject.PATH, path_ids[key], path_reasons[key])
        node["properties"].update(observations[-1].annotations())

    if objects:
        duplicates = len(objs) - ambiguous - len(by_id)
        for obj_key, o in by_id.items():
            uid = pseudonym(seed, "object", *obj_key)
            sid = sid_to_str(o.get("sid")).strip()
            if obj_key in conflicts or not sid:
                record(Subject.OBJECT, uid, Reason.PARTIAL)
                continue
            if not o.get("sd"):
                record(Subject.OBJECT, uid, Reason.MISSING)
                continue
            try:
                aces = parse_dacl(_one(o["sd"]))
            except ImportError:
                raise
            except Exception:
                record(Subject.OBJECT, uid, Reason.PARSE_ERROR)
                continue
            candidates = [entry for entry in aces if bits(entry[2], AD_WRITE_MASKS)]
            reason = assessment(
                has_allow=any(entry[1] for entry in candidates),
                has_deny=any(not entry[1] for entry in candidates),
                incomplete=any(
                    asid == sid or (guid and guid not in attrmap and guid not in rightsmap)
                    for asid, _, _, guid, _ in candidates
                ),
            )
            record(Subject.OBJECT, uid, reason)
            if reason is not Reason.ALLOW:
                continue
            for asid, allow, mask, obj_guid, inherited in aces:
                if not allow or asid == sid:
                    continue
                if obj_guid:
                    if obj_guid in attrmap:
                        if not mask & (ADS_WRITE_PROP | 0x10000000 | 0x40000000):
                            continue
                        attr = attrmap[obj_guid]
                        add_edge(
                            {
                                "kind": "LogonPath_WriteAttr",
                                "start": matcher(asid),
                                "end": matcher(sid),
                                "properties": {"attribute": attr, "inherited": inherited},
                            }
                        )
                    elif obj_guid in rightsmap:
                        if not mask & (ADS_CONTROL_ACCESS | 0x10000000):
                            continue
                        add_edge(
                            {
                                "kind": "LogonPath_ExtendedRight",
                                "start": matcher(asid),
                                "end": matcher(sid),
                                "properties": {
                                    "right": rightsmap[obj_guid],
                                    "inherited": inherited,
                                },
                            }
                        )
                    continue
                rights = bits(mask, AD_WRITE_MASKS)
                if not rights:
                    continue
                add_edge(
                    {
                        "kind": "LogonPath_WriteObject",
                        "start": matcher(asid),
                        "end": matcher(sid),
                        "properties": {"rights": ",".join(rights), "inherited": inherited},
                    }
                )

    report = Report(
        tuple(observations),
        identity_space=space,
        collection=Collection.COMPLETE,
        duplicates=duplicates,
        ambiguous_records=ambiguous,
    )
    return {"graph": {"nodes": nodes, "edges": edges}}, report
