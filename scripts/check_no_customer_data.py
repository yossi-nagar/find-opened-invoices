"""Refuse to commit or push customer data, secrets or personal details.

This repository is public. The guard runs as the pre-commit and pre-push git
hooks (enable once per clone: git config core.hooksPath .githooks) and in CI.

Blocked files:
  * ledger exports and reports: .rtf .xls* .csv .pdf .dat .zip (examples/*.example.* are allowed)
  * settings and logs: .ini .env .log, private keys and certificates
  * anything under data/, output/ or private/
  * notebooks saved with outputs (they can show real ledger lines)

Blocked content, in every text file and in commit messages:
  * passwords and secrets assigned in config-like text, private keys, API tokens
  * email addresses, except placeholder domains (example.*, test.*) and no-reply addresses
  * Israeli phone numbers and ID numbers (valid check digit)
  * personal Windows paths (C:\\Users\\<name>\\...)
  * every word or phrase in your private list: private/sensitive-words.txt
    (one per line: customer names, your own email, phone...). git ignores private/.

A line that is a deliberate exception can end with the marker  guard: allow

Usage: python scripts/check_no_customer_data.py           # staged files (pre-commit)
       python scripts/check_no_customer_data.py --push    # commits being pushed (pre-push, reads stdin)
       python scripts/check_no_customer_data.py --all     # every tracked file (CI)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

BLOCKED_SUFFIXES = {".rtf", ".xls", ".xlsx", ".xlsm", ".csv", ".pdf", ".dat", ".zip",
                    ".ini", ".env", ".log", ".pem", ".key", ".p12", ".pfx"}
BLOCKED_NAMES = {".env", "id_rsa", "id_ed25519", ".netrc", ".pypirc"}
BLOCKED_DIRS = {"data", "output", "private"}
ALLOW_MARKER = "guard: allow"
WORDS_FILE = Path("private/sensitive-words.txt")
ZERO = "0" * 40

EMAIL = re.compile(r"\b[\w.+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)\b")
SAFE_EMAIL_DOMAIN = re.compile(r"^(example|test)\.|\.(example|test|invalid|localhost)$|(^|\.)example\.(com|org|net)$"
                               r"|^users\.noreply\.github\.com$", re.I)
SAFE_EMAIL_USER = re.compile(r"^(no-?reply|noreply\+.*)$", re.I)

SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,})\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("API secret key", re.compile(r"\bsk-(ant-)?[A-Za-z0-9_-]{20,}")),
    ("Israeli phone number", re.compile(r"(?<![\d.])(?:\+972[-\s]?|0)5\d[-\s]?\d{3}[-\s]?\d{4}(?![\d.])")),
    ("personal Windows path", re.compile(r"\b[A-Za-z]:[\\/]{1,2}Users[\\/]{1,2}(?!Public\b|Default\b|<|%|\$|\{)[^\\/\s\"']+", re.I)),
]
# key = value in config-like text; key: "value" / key = "value" in code.
SECRET_KEY = r"(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret)"
CONFIG_SECRET = re.compile(rf"^\s*{SECRET_KEY}\s*[=:][ \t]*(?P<v>[^#;\r\n]*[^\s#;])", re.I | re.M)
CODE_SECRET = re.compile(rf"\b{SECRET_KEY}\b[\"']?\s*[=:]\s*[\"'](?P<v>[^\"'\s]{{6,}})[\"']", re.I)
PLACEHOLDER = re.compile(r"^(<.*>|\$\{?\w+\}?|%\w+%|x+|\*+|changeme|your[_-].*|\.\.\.)$", re.I)
CONFIG_SUFFIXES = {"", ".ini", ".cfg", ".conf", ".env", ".toml", ".yaml", ".yml", ".properties", ".txt", ".md"}
ISRAELI_ID = re.compile(r"(?<![\d.,/-])\d{9}(?![\d.,/-])")


def git(*args: str, stdin: str | None = None) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True, input=stdin).stdout


def git_bytes(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def valid_israeli_id(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(digits):
        n = int(ch) * (1 + i % 2)
        total += n - 9 if n > 9 else n
    return total % 10 == 0 and len(set(digits)) > 2


def sensitive_words() -> list[str]:
    words = []
    if WORDS_FILE.exists():
        for line in WORDS_FILE.read_text(encoding="utf-8").splitlines():
            if (w := line.strip()) and not w.startswith("#"):
                words.append(w)
    try:
        if email := git("config", "user.email").strip():
            words.append(email)
    except subprocess.CalledProcessError:
        pass
    return words


def name_problem(name: str) -> str | None:
    path = PurePosixPath(name)
    if BLOCKED_DIRS & set(path.parts[:-1]):
        return "inside a data folder"
    if path.name in BLOCKED_NAMES:
        return "secrets file"
    suffix = path.suffix.lower()
    if suffix in BLOCKED_SUFFIXES and not (path.parts[0] == "examples" and ".example." in path.name):
        return f"{suffix} files may hold customer data or secrets"
    return None


def content_problems(name: str, text: str, words: list[str]) -> list[str]:
    problems = []
    suffix = PurePosixPath(name).suffix.lower()
    if suffix == ".ipynb":
        try:
            nb = json.loads(text)
            if any(c.get("outputs") or c.get("execution_count") for c in nb.get("cells", [])):
                problems.append("notebook has outputs – clear them (Jupyter: Clear All Outputs) before committing")
        except ValueError:
            pass

    lowered_words = [(w, w.casefold()) for w in words]
    for lineno, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARKER in line:
            continue
        where = f"line {lineno}"
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                problems.append(f"{where}: {label}")
        secret = CODE_SECRET.search(line) or (CONFIG_SECRET.search(line) if suffix in CONFIG_SUFFIXES else None)
        if secret and not PLACEHOLDER.match(secret.group("v")):
            problems.append(f"{where}: password or secret value")
        for m in EMAIL.finditer(line):
            user = m.group(0).split("@")[0]
            if not (SAFE_EMAIL_DOMAIN.search(m.group(1)) or SAFE_EMAIL_USER.match(user)):
                problems.append(f"{where}: email address {m.group(0)}")
        for m in ISRAELI_ID.finditer(line):
            if valid_israeli_id(m.group(0)):
                problems.append(f"{where}: looks like an Israeli ID number ({m.group(0)[:3]}…)")
        folded = line.casefold()
        for word, low in lowered_words:
            if low in folded:
                problems.append(f"{where}: contains a word from {WORDS_FILE} ({word[:2]}…)")
    return problems


def decode(data: bytes) -> str | None:
    if b"\0" in data[:8000]:
        return None  # binary
    return data.decode("utf-8", errors="replace")


def check_blob(name: str, data: bytes, words: list[str]) -> list[str]:
    if reason := name_problem(name):
        return [reason]
    text = decode(data)
    if text is None:
        return []
    return content_problems(name, text, words)


def staged() -> list[tuple[str, list[str]]]:
    words = sensitive_words()
    names = [f for f in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0") if f]
    return [(f, check_blob(f, git_bytes("show", f":{f}"), words)) for f in names]


def tracked() -> list[tuple[str, list[str]]]:
    words = sensitive_words()
    names = [f for f in git("ls-files", "-z").split("\0") if f]
    return [(f, check_blob(f, Path(f).read_bytes(), words)) for f in names if Path(f).is_file()]


def pushed(stdin: str) -> list[tuple[str, list[str]]]:
    """pre-push gives lines: <local ref> <local sha> <remote ref> <remote sha>."""
    words = sensitive_words()
    results = []
    for line in stdin.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO:
            continue  # deleting a remote branch
        local, remote = parts[1], parts[3]
        revs = [local, f"^{remote}"] if remote != ZERO else [local, "--not", "--remotes"]
        for commit in git("rev-list", *revs).split():
            short = commit[:8]
            message = git("log", "-1", "--format=%B", commit)
            msg_problems = content_problems("COMMIT_MSG", message, words)
            if msg_problems:
                results.append((f"{short} commit message", msg_problems))
            names = git("diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z",
                        "--diff-filter=ACMR", commit).split("\0")
            for f in filter(None, names):
                results.append((f"{short} {f}", check_blob(f, git_bytes("show", f"{commit}:{f}"), words)))
    return results


def main() -> int:
    if "--push" in sys.argv:
        results = pushed(sys.stdin.read())
    elif "--all" in sys.argv:
        results = tracked()
    else:
        results = staged()
    bad = [(name, probs) for name, probs in results if probs]
    for name, probs in bad:
        for p in probs:
            print(f"BLOCKED {name}: {p}", file=sys.stderr)
    if bad:
        print("\nThis repository is public: remove the data above before committing or pushing.\n"
              f"If a line is a deliberate exception, end it with '{ALLOW_MARKER}'.", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
