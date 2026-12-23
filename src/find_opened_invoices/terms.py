"""Credit terms (תנאי אשראי) → due dates.

Accepted forms:
    "שוטף+30", "שוטף 30", "net+30", "eom+30"  – end of the invoice's month, then N days
    "30", "+30"                               – N days from the invoice date
    "שוטף", "eom"                             – end of the invoice's month
    "מזומן", "0"                              – due on the invoice date

Per-customer terms come from a CSV with the columns ``account,terms``.
"""

from __future__ import annotations

import calendar
import csv
import re
from datetime import date, timedelta
from pathlib import Path

_EOM_WORDS = ("שוטף", "eom", "net")


def due_date(invoice_date: date | None, terms: str) -> date | None:
    if invoice_date is None:
        return None
    text = (terms or "").strip().lower().replace(" ", "")
    if text in ("", "0", "מזומן", "cash"):
        return invoice_date
    days_match = re.search(r"(\d+)", text)
    days = int(days_match.group(1)) if days_match else 0
    if any(word in text for word in _EOM_WORDS):
        last = calendar.monthrange(invoice_date.year, invoice_date.month)[1]
        return invoice_date.replace(day=last) + timedelta(days=days)
    if days_match:
        return invoice_date + timedelta(days=days)
    raise ValueError(f"unknown credit terms: {terms!r}")


def load_terms(path: str | Path) -> dict[str, str]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = csv.DictReader(handle)
        if not rows.fieldnames or not {"account", "terms"} <= set(rows.fieldnames):
            raise ValueError("terms CSV needs the columns: account,terms")
        return {row["account"].strip(): row["terms"].strip() for row in rows if row["account"].strip()}
