"""Source checkout only. Keep the offline CLI independent of network libraries."""

import getpass
import json
import sys
import warnings
from dataclasses import replace
from datetime import date
from pathlib import Path

from logondigest.arguments import SafeParser
from logondigest.comparison import summarize
from logondigest.config import Scope, check_dc, local_path, require_https
from logondigest.exceptions import AuditError
from logondigest.models import AuditContext
from logondigest.reporting.files import check_outputs, write_text
from logondigest.validation import encode_report

from . import legacy
from .archive import write_zips, zip_paths
from .graph import build_payload
from .identity import load_identity_key, pseudonym
from .ingestion import bh_install_schema, bh_login, bh_upload

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "schema.json"


def _collect_target(args, target, scope, password):
    domain = args.domain or legacy.discover_domain(target)
    if not domain:
        raise AuditError("No directory context available through LDAPS.")
    conn = legacy.ldap_bind(target, args.user, password, domain)
    try:
        return _collect_bound(args, conn, scope, domain, password)
    finally:
        conn.unbind()


def _collect_bound(args, conn, scope, domain, password):
    base_dn, cfg_nc, _root = legacy.discover_contexts(conn)
    attrmap, rightsmap = {}, {}
    if scope.objects:
        attrmap = legacy.load_attribute_map(conn, cfg_nc)
        rightsmap = legacy.load_rights_map(conn, cfg_nc)
    objs, ldif = legacy.collect_objects(conn, base_dn, include_ldif=bool(args.ldif))
    for o in objs:
        o["domain"] = domain
    gpo_scripts = []
    if scope.read_gpo:
        creds = {
            "domain": domain,
            "user": args.user,
            "password": password,
        }
        pool = legacy.SmbPool(creds)
        try:
            gpo_scripts = legacy.collect_gpo_scripts(conn, base_dn, pool)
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


def _secret(label: str) -> str:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass(label)
    except (getpass.GetPassWarning, OSError, EOFError, KeyboardInterrupt):
        raise AuditError("A private terminal is required for secret input.") from None
    if not value.strip():
        raise AuditError("Empty secret. Review cancelled.")
    return value


def parser():
    ap = SafeParser(
        description="Authorized directory review. Credentials use masked prompts.",
        epilog="Offline commands: demo, report, compare, track. Run <command> --help for options.",
        allow_abbrev=False,
    )
    ap.add_argument("--dc", help="Directory host names separated by commas")
    ap.add_argument("--domain", help="Directory domain")
    ap.add_argument("-u", "--user")
    ap.add_argument("--ldaps", action="store_true", help="LDAPS is always required")
    ap.add_argument("--threads", type=int, default=8, help="File review workers")
    ap.add_argument("--no-gpo", action="store_true", help="Exclude policy files")
    ap.add_argument("--mode", choices=["paths", "objects", "all"], default="all")
    ap.add_argument("--no-acl", action="store_true", help="Disable all SMB reads")
    ap.add_argument("--audit", type=Path, help="Write a pseudonymous local audit")
    ap.add_argument("--out", type=Path, help="Write the detailed graph (sensitive)")
    ap.add_argument("--ldif", type=Path, help="Write a separate LDIF (sensitive)")
    ap.add_argument("--zip", action="store_true", help="Also write two ZIP archives")
    ap.add_argument("--schema", type=Path, default=SCHEMA_PATH, help="Extension definition")
    ap.add_argument("--bloodhound", help="Optional HTTPS service")
    auth = ap.add_mutually_exclusive_group()
    auth.add_argument("--bh-user", help="API account. Prompts for the API password")
    auth.add_argument(
        "--prompt-token", action="store_true", help="Prompt privately for an API token"
    )
    return ap


def run(args):
    if not args.dc or not args.user:
        raise AuditError("Directory host and user are required.")
    targets = [t for t in args.dc.replace(",", " ").split() if t]
    if not targets:
        raise AuditError("Missing directory host.")
    for target in targets:
        check_dc(target)
    out = args.out if args.audit else args.out or Path("payload.json")
    schema = local_path(args.schema)
    if args.bloodhound is not None:
        require_https(args.bloodhound)
        if not (args.bh_user or args.prompt_token):
            raise AuditError("Choose an API authentication prompt.")
    elif args.bh_user or args.prompt_token:
        raise AuditError("An API prompt requires an explicit HTTPS destination.")
    if not out and (args.zip or args.bloodhound):
        raise AuditError("Explicit --out is required with --audit for ZIP or API export.")
    check_outputs(args.audit, out, args.ldif, *(zip_paths(out) if args.zip else ()))
    if (args.bloodhound or args.zip) and not schema.is_file():
        raise AuditError("Extension definition is unavailable.")
    scope = Scope.from_flags(args.mode, no_acl=args.no_acl, no_gpo=args.no_gpo)
    key = load_identity_key() if args.audit else None
    password = _secret("Directory password: ")
    results = [_collect_target(args, target, scope, password) for target in targets]
    objs, ldifs, gpos, attrmap, rightsmap = [], [], [], {}, {}
    for r in results:
        objs += r["objs"]
        ldifs.append(r["ldif"])
        gpos += r["gpo"]
        attrmap.update(r["attrmap"])
        rightsmap.update(r["rightsmap"])
    domain = results[0]["domain"]
    creds = {
        "domain": domain,
        "user": args.user,
        "password": password,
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
        identity_key=key,
    )
    if args.audit:
        assert key is not None
        # Domain sets are independent of host order and replica choice.
        domains = sorted({r["domain"].strip().casefold() for r in results})
        context = AuditContext(
            date.today().isoformat(),
            pseudonym(key, "source-domains", *domains),
            args.mode,
            scope.read_acls,
            scope.read_gpo,
        )
        report = replace(report, context=context)
        write_text(args.audit, encode_report(report))
        print("Local audit written.")
    if out:
        text = json.dumps(payload, indent=2)
        write_text(out, text)
    counts = summarize(report)
    if report.ambiguous_records:
        print(f"Warning: {report.ambiguous_records} records excluded due to ambiguous identities.")
    print(
        f"ACL reviews: {counts.confirmed} confirmed, {counts.potential} potential, "
        f"{counts.indeterminate} indeterminate."
    )
    if args.ldif:
        write_text(args.ldif, "\n".join(ldifs))
    if not out:
        return
    if args.zip:
        write_zips(out, text, schema)
    graph = payload["graph"]
    print(f"Local export: {len(graph['nodes'])} nodes, {len(graph['edges'])} relationships.")
    if args.bloodhound:
        base = args.bloodhound.rstrip("/")
        token = (
            _secret("API token: ")
            if args.prompt_token
            else bh_login(base, args.bh_user, _secret("API password: "))
        )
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
