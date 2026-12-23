"""Refuse to commit files that may hold customer data.

Runs as a git pre-commit hook (see README) and in CI. Blocks:
  * ledger exports and reports: .rtf .xls* .csv (except examples/*.example.csv) .pdf .dat .zip
  * email settings and logs: .ini (except examples/*.example.ini) .log
  * anything under data/, output/ or private/
  * notebooks saved with outputs (they can show real ledger lines)

Usage: python scripts/check_no_customer_data.py            # staged files
       python scripts/check_no_customer_data.py --all      # every tracked file (CI)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import PurePosixPath

BLOCKED_SUFFIXES = {".rtf", ".xls", ".xlsx", ".xlsm", ".csv", ".pdf", ".dat", ".zip", ".ini", ".log"}
BLOCKED_DIRS = {"data", "output", "private"}


def files(all_tracked: bool) -> list[str]:
    cmd = ["git", "ls-files"] if all_tracked else ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"]
    return [f for f in subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.splitlines() if f]


def problem(name: str) -> str | None:
    path = PurePosixPath(name)
    if BLOCKED_DIRS & set(path.parts[:-1]):
        return "inside a data folder"
    suffix = path.suffix.lower()
    if suffix in BLOCKED_SUFFIXES and not (path.parts[0] == "examples" and path.name.endswith((".example.csv", ".example.ini"))):
        return f"{suffix} files may hold customer data"
    if suffix == ".ipynb":
        try:
            nb = json.loads(open(name, encoding="utf-8").read())
        except (OSError, ValueError):
            return None
        if any(c.get("outputs") or c.get("execution_count") for c in nb.get("cells", [])):
            return "notebook has outputs – clear them (Jupyter: Clear All Outputs) before committing"
    return None


def main() -> int:
    bad = [(f, p) for f in files("--all" in sys.argv) if (p := problem(f))]
    for name, reason in bad:
        print(f"BLOCKED {name}: {reason}", file=sys.stderr)
    if bad:
        print("This repository is public. Keep customer files out of git.", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
