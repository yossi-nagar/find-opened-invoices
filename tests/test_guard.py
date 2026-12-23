"""The guard that keeps customer data and secrets out of this public repository.

Sample secrets are assembled at runtime so this file doesn't trip the guard itself.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_no_customer_data.py"
spec = importlib.util.spec_from_file_location("guard", SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

AT = "@"


def _id_with_check_digit(first8: str) -> str:
    return next(first8 + d for d in "0123456789" if guard.valid_israeli_id(first8 + d))


@pytest.mark.parametrize("name, line", [
    ("settings.cfg", "pass" + "word = hunter2hunter"),
    ("app.py", 'login(pass' + 'word="hunter2hunter")'),
    ("config.yaml", "api_" + "key: abcdef123456"),
    ("notes.md", "write to dana.levi" + AT + "gmail.com"),
    ("notes.md", "call 05" + "2-123-4567"),
    ("notes.md", "call +972 5" + "2 123 4567"),
    ("report.py", "open(r'C:" + "\\Users\\dana\\Desktop\\ledger.rtf')"),
    ("key.txt", "-----BEGIN RSA PRIV" + "ATE KEY-----"),
    ("ci.yml", "token: gh" + "p_" + "a" * 36),
    ("data.py", "ID = '" + _id_with_check_digit("01234567") + "'"),
])
def test_sensitive_content_is_blocked(name, line):
    assert guard.content_problems(name, line + "\n", [])


@pytest.mark.parametrize("name, line", [
    ("notify.py", "password=password,"),
    ("notify.py", 'password = os.environ.get("X") or smtp.get("password", "")'),
    ("example.ini", "password ="),
    ("example.ini", "password = <app password>"),
    ("README.md", "to = collections" + AT + "example.com, a" + AT + "test.co.il"),
    ("commit", "Co-Authored-By: Claude <noreply" + AT + "anthropic.com>"),
    ("README.md", r"%APPDATA%\find-opened-invoices\settings.ini and C:\Ledgers"),
    ("matching.py", "total = 1250.00 + 840.00  # account 900001"),
    ("notes.md", "a deliberate exception dana" + AT + "gmail.com  guard: allow"),
])
def test_ordinary_content_passes(name, line):
    assert guard.content_problems(name, line + "\n", []) == []


def test_private_word_list_is_case_insensitive():
    assert guard.content_problems("x.md", "Invoice for ACME Trading\n", ["acme trading"])


@pytest.mark.parametrize("name, blocked", [
    ("data/ledger.txt", True),
    ("ledger.RTF", True),
    ("settings.ini", True),
    (".env", True),
    ("run.log", True),
    ("examples/settings.example.ini", False),
    ("examples/terms.example.csv", False),
    ("src/find_opened_invoices/inbox.py", False),
])
def test_blocked_file_names(name, blocked):
    assert bool(guard.name_problem(name)) is blocked


def test_notebook_with_outputs_is_blocked():
    nb = '{"cells": [{"cell_type": "code", "execution_count": 3, "outputs": [], "source": ""}]}'
    assert guard.content_problems("explore.ipynb", nb, [])


def _git(repo, *args, stdin=None):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, input=stdin).stdout


def test_hooks_block_a_commit_and_a_push(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "dev" + AT + "test.co.il")
    _git(repo, "config", "user.name", "Dev")
    run = lambda *a, stdin=None: subprocess.run(  # noqa: E731
        ["python", str(SCRIPT), *a], cwd=repo, capture_output=True, text=True, input=stdin)

    (repo / "ok.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "ok.py")
    assert run().returncode == 0
    _git(repo, "commit", "-qm", "ok")

    (repo / "leak.cfg").write_text("pass" + "word = hunter2hunter\n", encoding="utf-8")
    _git(repo, "add", "leak.cfg")
    result = run()
    assert result.returncode == 1 and "leak.cfg" in result.stderr

    _git(repo, "commit", "-qm", "leak", "--no-verify")  # as if the hook was skipped
    head = _git(repo, "rev-parse", "HEAD").strip()
    result = run("--push", stdin=f"refs/heads/main {head} refs/heads/main {'0' * 40}\n")
    assert result.returncode == 1 and "leak.cfg" in result.stderr
