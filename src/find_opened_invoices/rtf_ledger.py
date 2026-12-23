"""Parse a Hashavshevet ledger card (כרטסת הנהלת חשבונות) exported as RTF.

The RTF that Hashavshevet prints is a page layout, not a table: every line is a
paragraph with right-aligned tab stops (``\\tqr\\txNNNN``), and each tab-separated
field sits on one stop. Empty columns are simply missing, together with their
tab stop, so the field order alone is not enough: a field's column is the tab
stop it sits on. The header row of each page names the columns at their stops.

Debit or credit is not printed. It is worked out from how each line moves the
running balance, and checked against the account's printed totals.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from .models import Account, Movement, Side

# Column positions seen in Hashavshevet's landscape ledger card. Used when a
# file has no header row we can read.
DEFAULT_COLUMNS: dict[int, str] = {
    1813: "balance",
    3627: "amount",
    4477: "cost",
    6971: "details",
    7934: "ref2",
    8897: "ref",
    9747: "value_date",
    10597: "doc_date",
    11957: "contra",
    12580: "doc_type",
    13260: "batch",
    14167: "movement_id",
    14960: "header_id",
}

# Header captions → field names. Checked in order; first hit wins.
HEADER_KEYWORDS: list[tuple[str, str]] = [
    ("יתרה", "balance"),
    ("חובה", "amount"),
    ("תמחיר", "cost"),
    ("פרטים", "details"),
    ("ת.ערך", "value_date"),
    ("ת.אסמכ", "doc_date"),
    ("2", "ref2"),  # אסמ'2
    ("אסמ", "ref"),
    ("נגדי", "contra"),
    ('ס"ת', "doc_type"),
    ("מנה", "batch"),
    ("התאמה", "match_id"),
    ("תנועה", "movement_id"),
    ("כותרת", "header_id"),
]

_UNICODE_ESCAPE = re.compile(r"\\u(-?\d+)\s?(?:\\'[0-9a-fA-F]{2}|\?)?")
_HEX_ESCAPE = re.compile(r"\\'([0-9a-fA-F]{2})")
_CONTROL_WORD = re.compile(r"\\[a-zA-Z]+-?\d* ?")
_TAB_STOP = re.compile(r"\\tx(\d+)")
_NUMBER = re.compile(r"^-?[\d,]+(?:\.\d+)?-?$")


class LedgerParseError(ValueError):
    pass


# ---------------------------------------------------------------- RTF basics
def _decode_text(rtf: str) -> str:
    def uni(m: re.Match[str]) -> str:
        code = int(m.group(1))
        return chr(code + 65536 if code < 0 else code)

    # Drop \ucN first: otherwise "\uc1" + a decoded digit reads as "\uc12".
    text = re.sub(r"\\uc\d+ ?", "", rtf)
    text = _UNICODE_ESCAPE.sub(uni, text)
    text = _HEX_ESCAPE.sub(lambda m: bytes([int(m.group(1), 16)]).decode("cp1255", "replace"), text)
    text = text.replace("\\tab", "\t")
    text = _CONTROL_WORD.sub("", text)
    text = text.replace("{", "").replace("}", "")
    # Direction marks (LRM/RLM) are layout, not content.
    return text.replace("\u200e", "").replace("\u200f", "")


def _strip_font_table(rtf: str) -> str:
    return re.sub(r"\{\\fonttbl.*?\}\}", "", rtf, count=1, flags=re.S)


def _paragraphs(rtf: str) -> list[tuple[list[int], list[str]]]:
    """Split the document into (tab stops, fields) per printed line."""
    rtf = _strip_font_table(rtf)
    lines: list[tuple[list[int], list[str]]] = []
    for raw in re.split(r"\\par\b", rtf):
        stops = [int(x) for x in _TAB_STOP.findall(raw)]
        text = _decode_text(raw)
        parts = [p.strip() for p in text.split("\t")]
        fields = parts[1:] if len(parts) > 1 else [p for p in parts if p]
        if any(fields):
            lines.append((stops, fields))
    return lines


# ---------------------------------------------------------------- values
def parse_number(text: str) -> float | None:
    text = text.strip().replace("\u00a0", "")
    if not text or not _NUMBER.match(text):
        return None
    negative = text.startswith("-") or text.endswith("-")
    value = float(text.strip("-").replace(",", ""))
    return -value if negative else value


def parse_date(text: str) -> date | None:
    text = text.strip()
    for fmt in ("%d/%m/%y", "%d/%m/%Y", "%d.%m.%y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _leading_number(text: str) -> float | None:
    m = re.match(r"^\s*(-?[\d,]+\.\d+-?)", text)
    return parse_number(m.group(1)) if m else None


# ---------------------------------------------------------------- columns
def _header_columns(stops: list[int], fields: list[str]) -> dict[int, str] | None:
    if len(stops) != len(fields) or not any("כותרת" in f for f in fields):
        return None
    columns: dict[int, str] = {}
    for stop, caption in zip(stops, fields):
        for keyword, name in HEADER_KEYWORDS:
            if keyword in caption and name not in columns.values():
                columns[stop] = name
                break
    return columns if "balance" in columns.values() and "amount" in columns.values() else None


def _map_fields(stops: list[int], fields: list[str], columns: dict[int, str]) -> dict[str, str]:
    """Put each field on the header column nearest to its tab stop."""
    positions = sorted(columns)
    row: dict[str, str] = {}
    amount_pos = next(p for p, n in columns.items() if n == "amount")
    for stop, value in zip(stops, fields):
        nearest = min(positions, key=lambda p: abs(p - stop))
        name = columns[nearest]
        if name == "amount":
            # A credit is printed on a stop left of the debit stop.
            row["amount_hint"] = "credit" if stop < amount_pos else "debit"
        row.setdefault(name, value)
    return row


# ---------------------------------------------------------------- parsing
def parse_ledger_rtf(source: str | Path | bytes) -> list[Account]:
    """Read every customer account on a ledger card RTF."""
    if isinstance(source, Path) or (isinstance(source, str) and not source.lstrip().startswith("{\\rtf")):
        raw = Path(source).read_bytes()
    elif isinstance(source, bytes):
        raw = source
    else:
        raw = source.encode("latin-1", "replace")
    rtf = raw.decode("latin-1")
    if not rtf.lstrip().startswith("{\\rtf"):
        raise LedgerParseError("not an RTF file")

    columns = dict(DEFAULT_COLUMNS)
    accounts: list[Account] = []
    rows_by_account: dict[str, list[dict[str, str]]] = {}
    current: Account | None = None
    opening: dict[str, float] = {}
    pending_totals: Account | None = None

    for stops, fields in _paragraphs(rtf):
        header = _header_columns(stops, fields)
        if header:
            columns = header
            continue

        joined = " ".join(fields)

        if pending_totals is not None:
            value = _leading_number(joined)
            if value is not None and "זכות" in joined:
                pending_totals.printed_credit_total = abs(value)
                continue
            if value is not None and "הפרש" in joined:
                pending_totals = None
                continue

        if 'סה"כ מפתח חשבון' in joined and current is not None:
            for f in fields:
                if "חובה" in f:
                    value = _leading_number(f)
                    if value is not None:
                        current.printed_debit_total = abs(value)
            first = parse_number(fields[0]) if fields else None
            if first is not None:
                current.printed_balance = first
            pending_totals = current
            continue

        # Account heading: sort code, account key, name.
        if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit() and not parse_date(fields[1]):
            key = fields[1]
            existing = next((a for a in accounts if a.key == key), None)
            if existing is None:
                existing = Account(key=key, name=fields[2], sort_code=fields[0])
                accounts.append(existing)
                rows_by_account[key] = []
            current = existing
            continue

        if current is None:
            continue

        if "יתרת פתיחה" in joined:
            value = parse_number(fields[0])
            if value is not None:
                opening[current.key] = value
            continue

        row = _map_fields(stops, fields, columns)
        if parse_number(row.get("balance", "")) is None or parse_number(row.get("amount", "")) is None:
            continue
        if not (parse_date(row.get("doc_date", "")) or parse_date(row.get("value_date", ""))):
            continue
        rows_by_account[current.key].append(row)

    for account in accounts:
        _build_movements(account, rows_by_account[account.key], opening.get(account.key, 0.0))
    return accounts


def _build_movements(account: Account, rows: list[dict[str, str]], opening_printed: float) -> None:
    # 1. Direction of each line from the running balance.
    steps: list[int | None] = []
    previous = opening_printed
    for row in rows:
        balance = parse_number(row["balance"])
        amount = abs(parse_number(row["amount"]) or 0.0)
        delta = round(balance - previous, 2)
        if amount and abs(abs(delta) - amount) < 0.005:
            steps.append(1 if delta > 0 else -1)
        else:
            steps.append(None)
        previous = balance

    # 2. Which printed direction means debit (the card may print debts as negative).
    debit_sign = _debit_sign(account, rows, steps)

    def side_of(row: dict[str, str], step: int | None) -> Side:
        if step is not None:
            return Side.DEBIT if step == debit_sign else Side.CREDIT
        return Side.CREDIT if row.get("amount_hint") == "credit" else Side.DEBIT

    opening_debt = round(opening_printed * debit_sign, 2)
    if opening_debt:
        account.movements.append(
            Movement(
                account=account.key,
                side=Side.DEBIT if opening_debt > 0 else Side.CREDIT,
                amount=abs(opening_debt),
                doc_date=None,
                value_date=None,
                details="יתרת פתיחה",
                is_opening=True,
            )
        )

    for row, step in zip(rows, steps):
        balance = parse_number(row["balance"])
        account.movements.append(
            Movement(
                account=account.key,
                side=side_of(row, step),
                amount=abs(parse_number(row["amount"]) or 0.0),
                doc_date=parse_date(row.get("doc_date", "")),
                value_date=parse_date(row.get("value_date", "")),
                ref=row.get("ref", ""),
                ref2=row.get("ref2", ""),
                details=row.get("details", ""),
                doc_type=row.get("doc_type", ""),
                contra=row.get("contra", ""),
                batch=row.get("batch", ""),
                movement_id=row.get("movement_id", ""),
                header_id=row.get("header_id", ""),
                match_id=row.get("match_id", ""),
                balance=None if balance is None else round(balance * debit_sign, 2),
            )
        )

    if account.printed_balance is not None:
        account.printed_balance = round(account.printed_balance * debit_sign, 2)
    elif account.movements and account.movements[-1].balance is not None:
        account.printed_balance = account.movements[-1].balance


def _debit_sign(account: Account, rows: list[dict[str, str]], steps: list[int | None]) -> int:
    amounts = [abs(parse_number(r["amount"]) or 0.0) for r in rows]
    if account.printed_debit_total is not None:
        for sign in (1, -1):
            total = sum(a for a, s in zip(amounts, steps) if s == sign)
            if abs(total - account.printed_debit_total) < 0.005:
                return sign
    votes = {1: 0, -1: 0}
    for row, step in zip(rows, steps):
        if step is not None and row.get("amount_hint") in ("credit", "debit"):
            is_debit = row["amount_hint"] == "debit"
            votes[step if is_debit else -step] += 1
    if votes[1] != votes[-1]:
        return 1 if votes[1] > votes[-1] else -1
    return -1  # Hashavshevet's Hebrew ledger card prints customer debt as negative
