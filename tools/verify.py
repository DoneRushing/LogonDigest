"""Run local checks, then build and exercise the offline wheel in a clean environment."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def run(*command: str, cwd: Path = ROOT) -> None:
    print("+", *command, flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def tool(module: str, *args: str) -> None:
    run(sys.executable, "-m", module, *args)


def verify_wheel(work: Path) -> None:
    tool("build", "--no-isolation", "--outdir", str(work / "dist"))
    (wheel,) = (work / "dist").glob("*.whl")
    env = work / "clean"
    tool("venv", str(env))
    windows = os.name == "nt"
    root = env / ("Scripts" if windows else "bin")
    python = str(root / ("python.exe" if windows else "python"))
    cli = str(root / ("logondigest.exe" if windows else "logondigest"))
    run(python, "-I", "-m", "pip", "install", "--no-index", "--no-deps", str(wheel), cwd=work)
    run(cli, "--version", cwd=work)
    run(
        cli,
        "demo",
        "--json",
        "audit.json",
        "--after-json",
        "audit-after.json",
        "--html",
        "report.html",
        cwd=work,
    )
    run(cli, "demo", "--lang", "fr", "--html", "report-fr.html", cwd=work)
    run(cli, "report", "audit.json", "--html", "reloaded.html", cwd=work)
    pair = [cli, "compare", "audit.json", "audit-after.json", "--as-of", "2026-12-31"]
    run(*pair, "--save-tracking", "blank.json", cwd=work)
    run(
        cli,
        "track",
        "blank.json",
        "--id",
        f"{1:032x}",
        "--owner",
        "Studio operations",
        "--status",
        "in_review",
        "--next-review",
        "2027-01-15",
        "--justification",
        "The allow entry is gone. Check effective access with the folder owner.",
        "--out",
        "tracking.json",
        cwd=work,
    )
    run(*pair, "--tracking", "tracking.json", "--html", "comparison.html", cwd=work)
    run(
        cli,
        "track",
        "tracking.json",
        "--id",
        f"{1:032x}",
        "--status",
        "resolved",
        "--justification",
        "The owner confirmed the change.",
        "--out",
        "closed.json",
        cwd=work,
    )
    # Reuse the initial audit as a third snapshot where the allow entry returns.
    run(
        cli,
        "compare",
        "audit-after.json",
        "audit.json",
        "--tracking",
        "closed.json",
        "--as-of",
        "2027-01-16",
        "--html",
        "review.html",
        cwd=work,
    )
    for name in (
        "audit.json",
        "audit-after.json",
        "tracking.json",
        "report.html",
        "report-fr.html",
        "comparison.html",
        "review.html",
        "reloaded.html",
    ):
        expected = EXAMPLES / ("report.html" if name == "reloaded.html" else name)
        if (work / name).read_bytes() != expected.read_bytes():
            raise SystemExit(f"Generated example differs from {expected.relative_to(ROOT)}")


def main() -> None:
    # Do not let a checkout on PYTHONPATH shadow the installed wheel.
    os.environ.pop("PYTHONPATH", None)
    os.environ["PIP_NO_INDEX"] = "1"
    os.environ["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    with tempfile.TemporaryDirectory(prefix="logondigest-verify-") as name:
        work = Path(name)
        os.environ["COVERAGE_FILE"] = str(work / ".coverage")
        tool("ruff", "check", ".")
        tool("ruff", "format", "--check", ".")
        tool("mypy")
        tool("pytest", "-q", "--cov", "--cov-report=term:skip-covered", "--cov-fail-under=100")
        for target in ("src/logondigest/*", "adapters/legacy.py"):
            tool("coverage", "report", f"--include={target}", "--fail-under=100")
        verify_wheel(work)
    print("All local checks passed. The installed wheel reproduced every example.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
