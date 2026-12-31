"""Offline commands, installed with pipx."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .arguments import SafeParser
from .comparison import summarize
from .comparison.changes import Kind, compare
from .comparison.tracking import Status, carry_forward, load_tracking
from .demo import demo, later_demo
from .exceptions import AuditError
from .models import Collection
from .reporting.changes import LABELS, write_comparison
from .reporting.files import check_outputs, write_text
from .reporting.large import write_html
from .reporting.pages import INLINE_LIMIT
from .validation import encode_report, load_report


def parser() -> argparse.ArgumentParser:
    root = SafeParser(
        prog="logondigest", description="Review local ACL evidence.", allow_abbrev=False
    )
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = root.add_subparsers(dest="command", required=True)
    for name, description in (
        ("demo", "Review a fictional dataset."),
        ("report", "Validate a local audit and show coverage."),
        ("compare", "Compare two complete v2 audits by stable resource ID."),
    ):
        command = commands.add_parser(name, help=description, allow_abbrev=False)
        if name == "report":
            command.add_argument("input", type=Path, help="Local audit JSON (v1 or v2)")
        elif name == "demo":
            command.add_argument("--json", type=Path, help="Write fictional observations")
            command.add_argument(
                "--after-json", type=Path, help="Write the second fictional audit for comparison"
            )
        else:
            command.add_argument("before", type=Path, help="Earlier audit JSON")
            command.add_argument("after", type=Path, help="Later audit JSON")
            command.add_argument("--json", type=Path, help="Write changes without private notes")
            command.add_argument(
                "--tracking", type=Path, help="Read decisions to show in HTML or carry forward"
            )
            command.add_argument(
                "--save-tracking", type=Path, help="Create a new local tracking file"
            )
        command.add_argument(
            "--html", type=Path, help="Write HTML, with local detail pages above 10,000 rows"
        )
        command.add_argument(
            "--lang", choices=["en", "fr"], default="en", help="Report and demo language"
        )
    track = commands.add_parser(
        "track", help="Update a decision in a new tracking file.", allow_abbrev=False
    )
    track.add_argument("input", type=Path, help="Tracking file created by compare")
    track.add_argument("--id", required=True, help="Full 32-character resource ID")
    track.add_argument("--owner", help="Reviewer or team")
    track.add_argument("--status", choices=[status.value for status in Status])
    track.add_argument("--justification", help="Reason for the decision")
    track.add_argument("--next-review", help="Review date in YYYY-MM-DD or an empty string")
    track.add_argument("--out", type=Path, required=True, help="New tracking JSON file")
    return root


def _track(args: argparse.Namespace) -> int:
    check_outputs(args.out)
    register = load_tracking(args.input)
    register.update(
        args.id,
        owner=args.owner,
        status=args.status,
        justification=args.justification,
        next_review=args.next_review,
    )
    write_text(args.out, register.to_json())
    print("Review decision saved. The original tracking file is unchanged.")
    return 0


def _compare(args: argparse.Namespace) -> int:
    result = compare(load_report(args.before), load_report(args.after))
    folder = None
    if args.html and len(result.items) > INLINE_LIMIT:
        folder = args.html.with_name(args.html.name + ".pages")
    check_outputs(args.json, args.html, folder, args.save_tracking)
    register = None
    if args.tracking or args.save_tracking:
        prior = load_tracking(args.tracking) if args.tracking else None
        register = carry_forward(result, prior)
    saved = register.to_json() if register and args.save_tracking else None
    if args.html:
        write_comparison(args.html, result, args.lang, register)
    if args.json:
        write_text(args.json, result.to_json())
    if saved is not None:
        write_text(args.save_tracking, saved)
    counts = result.counts
    print(f"{len(result.items)} resources")
    for kind in Kind:
        print(f"{LABELS[kind][int(args.lang == 'fr')]}: {counts[kind]}")
    if register:
        statuses = [register.items[row.resource_id].status for row in result.items]
        print(" | ".join(f"{status.value}: {statuses.count(status)}" for status in Status))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "track":
            return _track(args)
        if args.command == "compare":
            return _compare(args)
        check_outputs(getattr(args, "json", None), getattr(args, "after_json", None), args.html)
        report = demo(args.lang) if args.command == "demo" else load_report(args.input)
        if args.command == "demo" and args.json:
            write_text(args.json, encode_report(report))
        if args.command == "demo" and args.after_json:
            write_text(args.after_json, encode_report(later_demo(args.lang)))
        if args.html:
            write_html(args.html, report, args.lang)
    except AuditError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except OSError:
        print("Cannot read or write the local file.", file=sys.stderr)
        return 1
    counts = summarize(report)
    print(
        f"{counts.total} observations | {counts.confirmed} confirmed | "
        f"{counts.potential} potential | {counts.indeterminate} indeterminate"
    )
    if report.collection is not Collection.COMPLETE:
        print(f"Collection: {report.collection.value}. Coverage applies to supplied rows only.")
        if report.collection is Collection.UNKNOWN:
            print("Distinct resource count unknown for legacy audits.")
    if report.duplicates:
        print(f"Excluded duplicate object records: {report.duplicates}")
    print(f"Coverage {counts.assessed}/{counts.total} ({counts.coverage})")
    return 1 if report.collection is Collection.PARTIAL else 0
