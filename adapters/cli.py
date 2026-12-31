"""Source checkout only. Keep the offline CLI independent of network libraries."""

import argparse
import json
import sys
from pathlib import Path

from logondigest.comparison import summarize
from logondigest.config import Scope, check_dc, local_path, require_https
from logondigest.exceptions import AuditError
from logondigest.reporting.files import write_text

from . import legacy
from .archive import write_zips
from .graph import build_payload
from .ingestion import bh_install_schema, bh_login, bh_upload

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "schema.json"


def _collect_target(args, target, scope):
    domain = args.domain or legacy.discover_domain(target)
    if not domain:
        raise AuditError("No directory context available through LDAPS.")
    conn = legacy.ldap_bind(target, args.user, args.password, domain)
    try:
        return _collect_bound(args, conn, target, scope, domain)
    finally:
        conn.unbind()


def _collect_bound(args, conn, target, scope, domain):
    base_dn, cfg_nc, _root = legacy.discover_contexts(conn)
    attrmap, rightsmap = {}, {}
    if scope.objects:
        attrmap = legacy.load_attribute_map(conn, cfg_nc)
        rightsmap = legacy.load_rights_map(conn, cfg_nc)
    objs, ldif = legacy.collect_objects(conn, base_dn)
    for o in objs:
        o["domain"] = domain
    gpo_scripts = []
    if scope.read_gpo:
        creds = {
            "dc": target,
            "domain": domain,
            "user": args.user,
            "password": args.password,
            "lmhash": args.lmhash,
            "nthash": args.nthash,
        }
        pool = legacy.SmbPool(creds)
        try:
            gpo_scripts = legacy.collect_gpo_scripts(conn, base_dn, creds, pool)
        finally:
            pool.close()
        for g in gpo_scripts:
            g["domain"] = domain
    return {
        "domain": domain,
        "objs": objs,
        "ldif": ldif,
        "attrmap": attrmap,
        "rightsmap": rightsmap,
        "gpo": gpo_scripts,
    }


def parser():
    ap = argparse.ArgumentParser(
        description="Authorized directory audit (LDAPS only).", allow_abbrev=False
    )
    ap.add_argument("--dc", help="IP ou hostname du DC (plusieurs, separes par une virgule)")
    ap.add_argument("--domain", default=None, help="detecte via rootDSE si absent")
    ap.add_argument("-u", "--user")
    ap.add_argument("-p", "--password", default="")
    ap.add_argument("-H", "--hashes", default="", help="LMHASH:NTHASH (SMB)")
    ap.add_argument("--ldaps", action="store_true", help="LDAPS is always required")
    ap.add_argument("--threads", type=int, default=8, help="lectures SMB en parallele")
    ap.add_argument("--no-gpo", action="store_true", help="ignorer les scripts GPO")
    ap.add_argument("--mode", choices=["paths", "objects", "all"], default="all")
    ap.add_argument("--no-acl", action="store_true", help="aucun acces SMB")
    ap.add_argument("--audit", type=Path, help="Local audit JSON without names or SIDs")
    ap.add_argument("--out", default="payload.json")
    ap.add_argument("--ldif", default=None, help="ecrit aussi un dump LDIF")
    ap.add_argument("--zip", action="store_true", help="ecrit aussi les .zip d'ingestion")
    ap.add_argument("--schema", default=SCHEMA_PATH, help="definition de l'extension")
    ap.add_argument("--bloodhound", default=None, help="URL de base, ex https://bh.local")
    ap.add_argument("--bh-user", default=None, help="compte BloodHound")
    ap.add_argument("--bh-pass", default=None, help="mot de passe BloodHound")
    ap.add_argument("--bh-token", default=None, help="JWT deja obtenu (saute le login)")
    return ap


def run(args):
    if not args.dc or not args.user:
        raise AuditError("Directory host and user are required.")
    targets = [t for t in args.dc.replace(",", " ").split() if t]
    if not targets:
        raise AuditError("Missing directory host.")
    for target in targets:
        check_dc(target)
    out = local_path(Path(args.out))
    schema = local_path(Path(args.schema))
    if args.audit:
        local_path(args.audit)
    if args.ldif:
        local_path(Path(args.ldif))
    if args.bloodhound is not None:
        require_https(args.bloodhound)
        if not args.bh_token and not (args.bh_user and args.bh_pass):
            raise AuditError("Missing API credentials.")
    scope = Scope.from_flags(args.mode, no_acl=args.no_acl, no_gpo=args.no_gpo)
    args.lmhash = args.nthash = ""
    if args.hashes:
        parts = args.hashes.split(":")
        if len(parts) != 2:
            raise AuditError("-H attend LMHASH:NTHASH")
        args.lmhash, args.nthash = parts

    results = [_collect_target(args, target, scope) for target in targets]
    objs, ldifs, gpos, attrmap, rightsmap = [], [], [], {}, {}
    for r in results:
        objs += r["objs"]
        ldifs.append(r["ldif"])
        gpos += r["gpo"]
        attrmap.update(r["attrmap"])
        rightsmap.update(r["rightsmap"])
    domain = results[0]["domain"]
    creds = {
        "dc": targets[0],
        "domain": domain,
        "user": args.user,
        "password": args.password,
        "lmhash": args.lmhash,
        "nthash": args.nthash,
    }

    payload, report = build_payload(
        objs,
        domain,
        creds,
        attrmap,
        rightsmap,
        paths=scope.paths,
        objects=scope.objects,
        read_acls=scope.read_acls,
        threads=args.threads,
        gpo_scripts=gpos if scope.read_gpo else [],
    )
    text = json.dumps(payload, indent=2)
    write_text(out, text)
    if args.audit:
        write_text(args.audit, json.dumps(report.as_dict(), indent=2) + "\n")
    counts = summarize(report)
    print(
        f"ACL reviews: {counts.confirmed} confirmed, {counts.potential} potential, "
        f"{counts.indeterminate} indeterminate."
    )
    if args.ldif:
        write_text(Path(args.ldif), "\n".join(ldifs))
    if args.zip:
        write_zips(out, text, schema)
    graph = payload["graph"]
    print(f"Local export: {len(graph['nodes'])} nodes, {len(graph['edges'])} relationships.")
    if args.bloodhound:
        base = args.bloodhound.rstrip("/")
        token = args.bh_token or bh_login(base, args.bh_user, args.bh_pass)
        bh_install_schema(base, token, schema)
        bh_upload(base, token, out.name, text.encode())
        print("Ingestion complete.")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        run(args)
    except AuditError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ImportError:
        print("A source-only dependency is missing.", file=sys.stderr)
        return 1
    except Exception as exc:
        # Remote exceptions can include credentials, full LDAP results or HTTP bodies.
        print(f"Audit stopped ({type(exc).__name__}).", file=sys.stderr)
        return 1
    return 0
