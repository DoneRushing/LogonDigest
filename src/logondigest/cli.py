"""Offline commands, installed with pipx."""

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from . import __version__
from .arguments import SafeParser
from .comparison import summarize
from .comparison.changes import Comparison, Kind, compare
from .comparison.tracking import Due, Status, carry_forward, load_tracking
from .demo import demo, later_demo
from .exceptions import AuditError
from .models import Collection
from .reporting.changes import LABELS, write_comparison
from .reporting.files import check_outputs, write_text
from .reporting.large import write_html
from .reporting.pages import INLINE_LIMIT, bundle_paths
from .reporting.views import Review, percent
from .validation import encode_report, load_report, parse_date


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
        if name != "demo":
            command.add_argument(
                "--as-of", help="Review deadlines as of YYYY-MM-DD (default: local date)"
            )
            command.add_argument(
                "--tracking", type=Path, help="Read decisions to show in HTML or carry forward"
            )
            command.add_argument(
                "--save-tracking", type=Path, help="Create a new local tracking file"
            )
        command.add_argument(
            "--html", type=Path, help="Write HTML, adding local pages and a ZIP above 10,000 rows"
        )
        command.add_argument(
            "--lang", choices=["en", "fr"], default="en", help="Report and demo language"
        )
    track = commands.add_parser(
        "track", help="Update a decision in a new tracking file.", allow_abbrev=False
    )
    track.add_argument("input", type=Path, help="Tracking file created by report or compare")
    track.add_argument("--id", required=True, help="Full 32-character resource ID")
    track.add_argument("--owner", help="Reviewer or team")
    track.add_argument(
        "--status", choices=[status.value for status in Status if status is not Status.REVALIDATE]
    )
    track.add_argument("--justification", help="Reason for the decision")
    track.add_argument("--as-of", help="Decision date YYYY-MM-DD (default: local date)")
    track.add_argument("--next-review", help="Review date in YYYY-MM-DD or an empty string")
    track.add_argument("--out", type=Path, required=True, help="New tracking JSON file")
    return root


def _track(args: argparse.Namespace) -> int:
    check_outputs(args.out)
    today = parse_date(args.as_of) if args.as_of is not None else date.today()
    register = load_tracking(args.input)
    register.update(
        args.id,
        owner=args.owner,
        status=args.status,
        justification=args.justification,
        next_review=args.next_review,
        on=today,
    )
    write_text(args.out, register.to_json())
    print("Review decision saved. The original tracking file is unchanged.")
    if register.items[args.id].due(today) is Due.OVERDUE:
        print("Warning: this review is overdue.")
    return 0


def _review(args: argparse.Namespace, result: Comparison, today: date) -> Review:
    prior = load_tracking(args.tracking) if args.tracking else None
    return Review(carry_forward(result, prior, as_of=today), today, result)


def _compare(args: argparse.Namespace) -> int:
    today = parse_date(args.as_of) if args.as_of is not None else date.today()
    fr = args.lang == "fr"
    result = compare(load_report(args.before), load_report(args.after))
    extras = bundle_paths(args.html) if args.html and len(result.items) > INLINE_LIMIT else ()
    check_outputs(args.json, args.html, args.save_tracking, *extras)
    register = (
        _review(args, result, today).register if args.tracking or args.save_tracking else None
    )
    saved = register.to_json() if register and args.save_tracking else None
    if args.html:
        write_comparison(args.html, result, args.lang, register, as_of=today)
    if args.json:
        write_text(args.json, result.to_json())
    if saved is not None:
        write_text(args.save_tracking, saved)
    counts = result.counts
    print(f"{len(result.items)} {'ressources' if fr else 'resources'}")
    overlap = percent(result.overlap, fr)
    print(f"{'Recouvrement' if fr else 'Overlap'} {result.common}/{len(result.items)} ({overlap})")
    print("  |  ".join(result.scope_summary(fr)))
    joint = percent(result.joint_coverage, fr)
    ratio = f"{result.jointly_assessed}/{result.common} ({joint})" if result.common else joint
    print(f"{'Évaluables aux deux dates' if fr else 'Assessed in both'} {ratio}")
    note = result.scope_note(fr)
    if note:
        print(note)
    if extras:
        print("Offline ZIP saved alongside the HTML report.")
    for kind in Kind:
        print(f"{LABELS[kind][int(args.lang == 'fr')]}: {counts[kind]}")
    if register:
        print(f"{'Date de référence' if fr else 'Review date'} {today.isoformat()}")
        alerts = register.alerts(result, today, fr)
        if alerts:
            print(alerts)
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
        review = None
        saved = None
        if args.command == "report":
            today = parse_date(args.as_of) if args.as_of is not None else date.today()
            if args.tracking or args.save_tracking:
                # A single snapshot has no prior trend. Reuse the comparison
                # safety checks and the same register format for future pairs.
                extras = (
                    bundle_paths(args.html)
                    if args.html and len(report.items) > INLINE_LIMIT
                    else ()
                )
                check_outputs(args.html, args.save_tracking, *extras)
                review = _review(args, compare(report, report), today)
                if args.save_tracking:
                    saved = review.register.to_json()
                alerts = review.register.alerts(review.result, today, args.lang == "fr")
                if alerts:
                    print(alerts)
        if args.command == "demo" and args.json:
            write_text(args.json, encode_report(report))
        if args.command == "demo" and args.after_json:
            write_text(args.after_json, encode_report(later_demo(args.lang)))
        if args.html:
            write_html(args.html, report, args.lang, review=review)
            if len(report.items) > INLINE_LIMIT:
                print("Offline ZIP saved alongside the HTML report.")
        if saved is not None:
            write_text(args.save_tracking, saved)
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
    if report.ambiguous_records:
        print(
            f"Warning: {report.ambiguous_records} records excluded due to ambiguous identities. Coverage applies only to remaining observations."
        )
    print(f"Coverage {counts.assessed}/{counts.total} ({counts.coverage})")
    return 1 if report.collection is Collection.PARTIAL else 0
