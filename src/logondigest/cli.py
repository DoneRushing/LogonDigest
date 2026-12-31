"""Offline commands, installed with pipx."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .comparison import summarize
from .demo import demo
from .exceptions import AuditError
from .models import Collection
from .reporting.files import check_outputs, write_text
from .reporting.large import write_html
from .validation import encode_report, load_report


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="logondigest", description="Review local ACL evidence.")
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = root.add_subparsers(dest="command", required=True)
    for name, description in (
        ("demo", "Review a fictional dataset."),
        ("report", "Validate a local audit and show coverage."),
    ):
        command = commands.add_parser(name, help=description, allow_abbrev=False)
        if name == "report":
            command.add_argument("input", type=Path, help="Local audit JSON (v1 or v2)")
        else:
            command.add_argument("--json", type=Path, help="Write fictional observations")
        command.add_argument(
            "--html", type=Path, help="Write HTML, with local detail pages above 10,000 rows"
        )
        command.add_argument(
            "--lang", choices=["en", "fr"], default="en", help="Report and demo language"
        )
    return root


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        check_outputs(getattr(args, "json", None), args.html)
        report = demo(args.lang) if args.command == "demo" else load_report(args.input)
        if args.command == "demo" and args.json:
            write_text(args.json, encode_report(report))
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
    if report.duplicates:
        print(f"Excluded duplicate object records: {report.duplicates}")
    print(f"Coverage {counts.assessed}/{counts.total} ({counts.coverage})")
    return 1 if report.collection is Collection.PARTIAL else 0
