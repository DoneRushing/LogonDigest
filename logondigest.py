#!/usr/bin/env python3
"""Compatibility entry point for the source checkout."""

if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    if sys.argv[1:2] in (["demo"], ["report"], ["--version"]):
        from logondigest.cli import main
    else:
        from adapters.cli import main
    raise SystemExit(main())
