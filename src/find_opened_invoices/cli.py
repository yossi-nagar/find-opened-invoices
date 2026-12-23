"""Command line: python -m find_opened_invoices LEDGER.rtf [-o report.xlsx]"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from .matching import MatchSettings, match_account
from .report import write_ledger, write_report
from .rtf_ledger import parse_ledger_rtf
from .terms import load_terms


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="find-opened-invoices",
        description="Find the invoices that are really open on a Hashavshevet ledger card (RTF export).",
    )
    p.add_argument("ledger", nargs="+", type=Path, help="ledger card RTF file(s) exported from Hashavshevet")
    p.add_argument("-o", "--output", type=Path, default=Path("output/open_invoices.xlsx"), help="Excel report path")
    p.add_argument("--ledger", dest="ledger_xlsx", type=Path, help="also write the ledger card itself to this Excel file")
    p.add_argument("--as-of", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), default=date.today(),
                   help="date to count days overdue from (YYYY-MM-DD, default today)")
    p.add_argument("--terms", type=Path, help="CSV with columns account,terms (e.g. 900001,שוטף+30)")
    p.add_argument("--default-terms", default="0", help='terms for accounts not in --terms (default "0" = due on invoice date)')
    p.add_argument("--tolerance", type=float, default=1.0, help="₪ difference accepted as rounding (default 1)")
    p.add_argument("--prefer", choices=["recent", "oldest"], default="recent",
                   help="which of several same-amount invoices a payment closes (default recent)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = MatchSettings(tolerance=args.tolerance, prefer=args.prefer)
    terms = load_terms(args.terms) if args.terms else {}

    results = []
    for path in args.ledger:
        for account in parse_ledger_rtf(path):
            results.append(match_account(account, settings))
    if not results:
        print("No customer accounts found in the file(s).", file=sys.stderr)
        return 1

    out = write_report(results, args.output, as_of=args.as_of, terms=terms, default_terms=args.default_terms)
    if args.ledger_xlsx:
        print(f"Ledger → {write_ledger(results, args.ledger_xlsx)}")
    bad = [r.account.key for r in results if not r.reconciles]
    print(f"{len(results)} account(s), {sum(len(r.open_items) for r in results)} open invoice(s) → {out}")
    if bad:
        print(f"WARNING: totals do not match the ledger balance for: {', '.join(bad)}", file=sys.stderr)
        return 2
    return 0
