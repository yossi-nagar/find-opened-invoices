"""Write the collection report to Excel (right-to-left, Hebrew headings)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import AccountResult, Side
from .terms import due_date

AGING_BUCKETS = [(0, "טרם הגיע המועד"), (30, "1–30"), (60, "31–60"), (90, "61–90")]
OVER_LAST = "מעל 90"

_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="305496")
_WARN_FILL = PatternFill("solid", fgColor="FCE4D6")
_MONEY = "#,##0.00"
_DATE = "DD/MM/YYYY"


def aging_bucket(days_overdue: int | None) -> str:
    if days_overdue is None:
        return "ללא תאריך"
    for limit, label in AGING_BUCKETS:
        if days_overdue <= limit:
            return label
    return OVER_LAST


def _sheet(wb: Workbook, title: str, headers: list[str]):
    ws = wb.create_sheet(title)
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for cell in ws[1]:
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    ws.freeze_panes = "A2"
    return ws


def _finish(ws, money_cols: tuple[int, ...] = (), date_cols: tuple[int, ...] = ()) -> None:
    for row in ws.iter_rows(min_row=2):
        for idx in money_cols:
            row[idx - 1].number_format = _MONEY
        for idx in date_cols:
            row[idx - 1].number_format = _DATE
    for col in range(1, ws.max_column + 1):
        width = max(len(str(c.value or "")) for c in ws[get_column_letter(col)])
        ws.column_dimensions[get_column_letter(col)].width = min(max(width + 2, 10), 60)
    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions


def write_report(
    results: list[AccountResult],
    path: str | Path,
    as_of: date,
    terms: dict[str, str] | None = None,
    default_terms: str = "0",
) -> Path:
    terms = terms or {}
    wb = Workbook()
    wb.remove(wb.active)

    summary = _sheet(
        wb,
        "סיכום",
        ["מפתח", "לקוח", "יתרה בכרטסת", "חשבוניות פתוחות", "בפיגור", "זכות לא משויכת", "הפרשי עיגול", "התאמה ליתרה", "רמת ודאות"],
    )
    items = _sheet(
        wb,
        "חשבוניות פתוחות",
        ["מפתח", "לקוח", "חשבונית", "אסמכתא 2", "פרטים", "תאריך", "סכום", "פתוח", "תנאי אשראי", "מועד תשלום", "ימי פיגור", "טווח", "ודאות"],
    )
    credits = _sheet(wb, "זכות לא משויכת", ["מפתח", "לקוח", "אסמכתא", "אסמכתא 2", "פרטים", "תאריך", "סכום", "לא משויך"])
    review = _sheet(wb, "לבדיקה", ["מפתח", "לקוח", "תנועה", "תאריך", "סכום", "הערה"])
    log = _sheet(wb, "שיוכים", ["מפתח", "זכות", "תאריך זכות", "חובה", "תאריך חובה", "סכום ששויך", "שיטה", "הערה"])

    for result in sorted(results, key=lambda r: -r.open_total):
        acct = result.account
        acct_terms = terms.get(acct.key, default_terms)
        overdue_total = 0.0
        for item in result.open_items:
            m = item.debit
            due = due_date(m.date, acct_terms)
            days = (as_of - due).days if due else None
            if days is not None and days > 0:
                overdue_total += item.open_amount
            items.append(
                [acct.key, acct.name, m.label, m.ref2, m.details, m.date, m.amount, item.open_amount,
                 acct_terms, due, days, aging_bucket(days), item.confidence.label_he]
            )
        summary.append(
            [acct.key, acct.name, acct.printed_balance, result.open_total, round(overdue_total, 2),
             result.unapplied_total, result.rounding, "תקין" if result.reconciles else "לא תואם",
             result.open_items[0].confidence.label_he if result.open_items else ""]
        )
        if not result.reconciles:
            for cell in summary[summary.max_row]:
                cell.fill = _WARN_FILL
        for m, remaining in result.unapplied_credits:
            credits.append([acct.key, acct.name, m.ref, m.ref2, m.details, m.date, m.amount, remaining])
        for note in result.review:
            m = note.movement
            review.append([acct.key, acct.name, m.label if m else "", m.date if m else None, m.amount if m else None, note.message])
        for a in result.allocations:
            log.append([acct.key, a.credit.label, a.credit.date, a.debit.label, a.debit.date, a.amount, a.confidence.label_he, a.note])

    _finish(summary, money_cols=(3, 4, 5, 6, 7))
    _finish(items, money_cols=(7, 8), date_cols=(6, 10))
    _finish(credits, money_cols=(7, 8), date_cols=(6,))
    _finish(review, money_cols=(5,), date_cols=(4,))
    _finish(log, money_cols=(6,), date_cols=(3, 5))

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


LEDGER_HEADERS = ["מפתח", "לקוח", "תאריך", "תאריך ערך", "סוג", "אסמכתא", "אסמכתא 2", "פרטים", "ח-ן נגדי",
                  "חובה", "זכות", "יתרה", "פתוח", "שויך ל"]


def write_ledger(results: list[AccountResult], path: str | Path) -> Path:
    """The customer ledger card as a table: every movement, plus what the matching made of it."""
    wb = Workbook()
    wb.remove(wb.active)
    ws = _sheet(wb, "כרטסת", LEDGER_HEADERS)

    for result in sorted(results, key=lambda r: r.account.key):
        acct = result.account
        open_by_debit = {id(i.debit): i.open_amount for i in result.open_items}
        applied_to: dict[int, list[str]] = {}
        for a in result.allocations:
            applied_to.setdefault(id(a.credit), []).append(a.debit.label)
        running = 0.0
        for m in acct.movements:
            debit = m.amount if m.side is Side.DEBIT else None
            credit = m.amount if m.side is Side.CREDIT else None
            running = round(running + (debit or 0) - (credit or 0), 2)
            balance = m.balance if m.balance is not None else running
            if m.side is Side.DEBIT:
                still_open = open_by_debit.get(id(m), 0.0)
                applied = ""
            else:
                still_open = None
                applied = ", ".join(applied_to.get(id(m), []))
            ws.append([acct.key, acct.name, m.doc_date, m.value_date, "יתרת פתיחה" if m.is_opening else m.doc_type,
                       m.ref, m.ref2, m.details, m.contra, debit, credit, balance, still_open, applied])
        ws.append([acct.key, acct.name, None, None, "סה\"כ", None, None, None, None,
                   acct.debit_total, acct.credit_total, acct.balance, result.open_total, None])
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)

    _finish(ws, money_cols=(10, 11, 12, 13), date_cols=(3, 4))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
