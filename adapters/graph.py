"""Serialization of existing observations."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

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
    return "%s-%s" % (prefix, hashlib.sha1(value.lower().encode()).hexdigest()[:16])


def matcher(sid, kind=None):
    m = {
        "match_by": "property",
        "property_matchers": [{"key": "objectid", "operator": "equals", "value": sid}],
    }
    if kind:
        m["kind"] = kind
    return m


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
):
    nodes, edges, seen = [], [], set()
    paths_seen = {}
    name_to_sid = {}
    for o in objs:
        sam = (o.get("sam") or "").lower()
        sid = sid_to_str(o.get("sid"))
        if sam and sid:
            name_to_sid[sam] = sid

    def add_edge(edge):
        key = json.dumps(edge, sort_keys=True)
        if key not in seen:
            seen.add(key)
            edges.append(edge)

    remote = []

    def target_node(unc, source_attr, detail, dom, local):
        key = nid("logonpath", unc)
        if key not in paths_seen:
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
                    "writable_by": 0,
                    "writable_sids": [],
                },
            }
            nodes.append(paths_seen[key])
            if not local and read_acls:
                remote.append((key, unc))
        return key

    # ---- 1. chemins declares sur les objets
    if paths:
        for o in objs:
            sid = sid_to_str(o.get("sid"))
            if not sid:
                continue
            dom = o.get("domain") or domain
            for attr, value in (o.get("paths") or {}).items():
                unc, local = normalize_unc(value, dom)
                key = target_node(unc, attr, PATH_ATTRS[attr], dom, local)
                add_edge(
                    {
                        "kind": "LogonPath_UsedBy",
                        "start": {"match_by": "id", "value": key},
                        "end": matcher(sid, "User"),
                    }
                )

    # ---- 2. scripts pousses par GPO
    for g in gpo_scripts or []:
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
                        lambda item: (item[0], read_file_aces(item[1], creds, name_to_sid, pool)),
                        remote,
                    )
                )
        finally:
            pool.close()
        for key, (aces, err) in results:
            node = paths_seen[key]
            if aces is None:
                node["properties"]["acl_error"] = (err or "")[:200]
                continue
            node["properties"]["acl_readable"] = True
            for asid, allow, mask, _g, inherited in aces:
                if not allow:
                    continue
                rights = bits(mask, FILE_WRITE_MASKS)
                if not rights:
                    continue
                node["properties"]["writable_by"] += 1
                node["properties"]["writable_sids"].append(asid)
                add_edge(
                    {
                        "kind": "LogonPath_Write",
                        "start": matcher(asid),
                        "end": {"match_by": "id", "value": key},
                        "properties": {"rights": ",".join(rights), "inherited": inherited},
                    }
                )

    # ---- 4. ACL objet-level
    if objects:
        for o in objs:
            sid = sid_to_str(o.get("sid"))
            if not sid or not o.get("sd"):
                continue
            try:
                aces = parse_dacl(_one(o["sd"]))
            except Exception:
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

    for n in paths_seen.values():
        n["properties"]["writable_sids"] = sorted(set(n["properties"]["writable_sids"]))
    return {"graph": {"nodes": nodes, "edges": edges}}, paths_seen
