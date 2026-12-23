"""Make a report from every ledger export waiting in the inbox folder, then email it.

    python -m find_opened_invoices.inbox [--config SETTINGS.ini] [--pause]

This is what the desktop shortcut runs. The folder, the report options and the
email recipients come from the settings file (see examples/settings.example.ini),
by default %APPDATA%\\find-opened-invoices\\settings.ini.

All RTF files in the folder go into one report:

    FOLDER/reports/open_invoices_<stamp>.xlsx
    FOLDER/reports/ledger_<stamp>.xlsx        the ledger card as a table
    FOLDER/done/<stamp>/      the files, once the report is written
    FOLDER/failed/<stamp>/    files no report could be made from (see run.log)
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import io
import logging
import os
import smtplib
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .cli import main as run_report
from .notify import EmailConfig, SettingsError, email_config, send_email

log = logging.getLogger("find_opened_invoices.inbox")

DEFAULT_SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "find-opened-invoices" / "settings.ini"
SUFFIXES = {".rtf"}
REPORT_OPTIONS = {"terms": "--terms", "default_terms": "--default-terms", "tolerance": "--tolerance",
                  "prefer": "--prefer"}


@dataclass
class Settings:
    folder: Path
    report_args: list[str]
    email: EmailConfig | None


def load_settings(path: Path) -> Settings:
    cp = configparser.ConfigParser(interpolation=None)  # a password may contain %
    if not cp.read(path, encoding="utf-8"):
        raise SettingsError(f"settings file not found: {path}")
    folder = cp.get("folder", "path", fallback="").strip()
    if not folder:
        raise SettingsError("[folder] path is missing")
    report_args = []
    if cp.has_section("report"):
        for key, flag in REPORT_OPTIONS.items():
            if value := cp["report"].get(key, "").strip():
                report_args += [flag, value]
    return Settings(folder=Path(folder), report_args=report_args, email=email_config(cp))


def waiting_files(folder: Path) -> list[Path]:
    return [p for p in sorted(folder.iterdir())
            if p.is_file() and p.suffix.lower() in SUFFIXES and not p.name.startswith(("~", "."))]


def _new_dir(parent: Path, stamp: str) -> Path:
    candidate, n = parent / stamp, 1
    while candidate.exists():
        n += 1
        candidate = parent / f"{stamp}-{n}"
    candidate.mkdir(parents=True)
    return candidate


def process(settings: Settings) -> int:
    """Run the report on the waiting files. 0 = done, 2 = done with warnings, 1 = failed or nothing to do."""
    folder = settings.folder
    files = waiting_files(folder)
    if not files:
        log.info("No RTF files in %s", folder)
        return 1

    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    work = _new_dir(folder / "processing", stamp)
    stamp = work.name
    taken = []
    for f in files:
        try:
            taken.append(f.rename(work / f.name))
        except OSError as e:  # still open in another program
            log.warning("Skipped %s: %s", f.name, e)
    if not taken:
        work.rmdir()
        return 1

    log.info("Files: %s", ", ".join(p.name for p in taken))
    reports = folder / "reports"
    reports.mkdir(exist_ok=True)
    report = reports / f"open_invoices_{stamp}.xlsx"
    ledger = reports / f"ledger_{stamp}.xlsx"
    output = io.StringIO()
    error = ""
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = run_report([*map(str, taken), "-o", str(report), "--ledger", str(ledger), *settings.report_args])
    except SystemExit as e:  # bad report options in the settings
        code = e.code if isinstance(e.code, int) else 1
    except Exception as e:
        log.debug("Report failed", exc_info=True)
        code, error = 1, f"{type(e).__name__}: {e}"
    for line in output.getvalue().splitlines():
        log.info("  %s", line)
    if error:
        log.error("  %s", error)

    ok = code in (0, 2)  # 2 = report written, but some account doesn't add up to its balance
    final = _new_dir(folder / ("done" if ok else "failed"), stamp)
    final.rmdir()
    work.rename(final)
    if code == 0:
        log.info("Report: %s", report)
    elif code == 2:
        log.warning("Report written with warnings, see the לבדיקה sheet: %s", report)
    else:
        log.error("No report could be made. The files were moved to %s", final)

    if settings.email is not None:
        attachments = [f for f in (report, ledger) if f.exists()]
        _mail(settings.email, stamp, code, [p.name for p in taken], output.getvalue(), error, attachments, final)
    return code if ok else 1


def _mail(email: EmailConfig, stamp: str, code: int, names: list[str], output: str, error: str,
          attachments: list[Path], final: Path) -> None:
    files = "\n".join(f"  {n}" for n in names)
    if code in (0, 2):
        subject = stamp + (" – יש לבדוק" if code == 2 else "")
        body = (f"Attached: the open-invoices report and the ledger card as Excel.\n\n"
                f"Files:\n{files}\n\n{output.strip()}\n")
    else:
        subject = f"{stamp} – FAILED"
        body = (f"No report could be made from:\n{files}\n\n{(error or output).strip()}\n\n"
                f"The files were moved to {final}.\n")
        attachments = []
    try:
        send_email(email, subject, body, attachments)
        log.info("Emailed to %s", ", ".join(email.to))
    except smtplib.SMTPAuthenticationError as e:
        log.debug("Email failed", exc_info=True)
        log.error("Could not send the email: the mail server refused the user name or password "
                  "(Gmail needs an app password, not your normal one). Server said: %s",
                  e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else e.smtp_error)
    except Exception as e:  # the report is saved either way
        log.debug("Email failed", exc_info=True)
        log.error("Could not send the email: %s: %s", type(e).__name__, e)


def _setup_logging(log_file: Path | None) -> None:
    log.setLevel(logging.DEBUG)
    for h in list(log.handlers):
        h.close()
        log.removeHandler(h)
    if sys.stdout is not None:
        console = logging.StreamHandler(sys.stdout)
        console.setLevel(logging.INFO)
        console.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(console)
    if log_file is not None:
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="find-opened-invoices-inbox", description=__doc__.splitlines()[0])
    p.add_argument("--config", type=Path, default=DEFAULT_SETTINGS, help=f"settings file (default {DEFAULT_SETTINGS})")
    p.add_argument("--pause", action="store_true", help="wait for Enter before closing (for the desktop shortcut)")
    args = p.parse_args(argv)

    _setup_logging(None)
    try:
        settings = load_settings(args.config)
        settings.folder.mkdir(parents=True, exist_ok=True)
        _setup_logging(settings.folder / "run.log")
        log.info("Folder: %s", settings.folder)
        code = process(settings)
    except SettingsError as e:
        log.error("Settings problem in %s: %s", args.config, e)
        code = 3
    except Exception as e:
        log.error("Error: %s: %s", type(e).__name__, e)
        log.debug("Error", exc_info=True)
        code = 1
    finally:
        for h in list(log.handlers):
            h.close()
    if args.pause:
        input("\nPress Enter to close...")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
