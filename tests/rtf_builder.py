"""Build synthetic ledger cards in Hashavshevet's RTF layout.

Tests never use real customer data: every file is generated here, with
invented names, numbers and amounts.
"""

from __future__ import annotations

from dataclasses import dataclass

HEADER_STOPS = [1813, 3627, 4477, 6971, 7934, 8897, 9747, 10597, 11957, 12580, 13260, 14167, 14960]
HEADER_CAPTIONS = ["(יתרה (שקל", "(חובה / זכות (שקל", "תמחיר", "פרטים", "אסמ'2", "'אסמ", "ת.ערך",
                   "ת.אסמכ", "ח-ן נגדי", 'ס"ת', "מנה", "תנועה", "כותרת"]
CREDIT_STOP = 3227


def esc(text: str) -> str:
    """Encode text the way Hashavshevet does: \\uc1\\uN\\'xx for every character."""
    out = []
    for ch in text:
        try:
            byte = ch.encode("cp1255")[0]
        except UnicodeEncodeError:
            byte = ord("?")
        out.append(f"\\uc1\\u{ord(ch)}\\'{byte:02X}")
    return "".join(out)


def money(value: float) -> str:
    return f"{value:,.2f}"


def line(stops: list[int], fields: list[str], fmt: str = "\\f4\\fs18\\b0") -> str:
    tabs = "".join(f"\\tqr\\tx{s}" for s in stops)
    body = "".join("\t" + esc(f) for f in fields)
    return f"\\pard\\sb34{tabs}{fmt}{body}\\par\n"


@dataclass
class Row:
    side: str  # "D" debit or "C" credit
    amount: float
    date: str  # dd/mm/yy
    ref: str = ""
    ref2: str = ""
    details: str = ""
    doc_type: str = ""
    contra: str = "600100"
    movement: str = ""


def build_card(accounts: list[dict], debt_negative: bool = True) -> bytes:
    """accounts: [{"key", "name", "opening", "rows": [Row, ...]}]."""
    sign = -1 if debt_negative else 1
    parts = ["{\\rtf1\\ansi\\ansicpg1255\\deff0{\\fonttbl {\\f0\\fnil\\charset177 Arial;}}\n"]
    parts.append(line([40, 14980], ["01/01/2027 10:00", 'חברה לדוגמה בע"מ'], "\\f1\\fs16"))
    parts.append(line([14970], ["כרטסת הנהלת חשבונות"], "\\f0\\fs42"))
    parts.append(line(HEADER_STOPS, HEADER_CAPTIONS, "\\f3\\fs20"))
    movement_no = 1000
    for acct in accounts:
        parts.append(line([5458, 7460, 14960], ["150", acct["key"], acct["name"]], "\\f2\\fs24\\b"))
        debt = acct.get("opening", 0.0)
        if debt:
            parts.append(line([1813, 14960], [money(debt * sign), " יתרת פתיחה"]))
        debit_total = credit_total = 0.0
        for row in acct["rows"]:
            movement_no += 1
            if row.side == "D":
                debt += row.amount
                debit_total += row.amount
            else:
                debt -= row.amount
                credit_total += row.amount
            values = {
                1813: money(debt * sign),
                3627 if row.side == "D" else CREDIT_STOP: money(row.amount),
                6971: row.details,
                7934: row.ref2,
                8897: row.ref,
                9747: row.date,
                10597: row.date,
                11957: row.contra,
                12580: row.doc_type,
                13260: "9999",
                14167: row.movement or str(movement_no),
                14960: str(movement_no + 50000),
            }
            stops = sorted(s for s, v in values.items() if v)
            parts.append(line(stops, [values[s] for s in stops]))
        parts.append(
            line([1813, 3627, 10960, 12960, 14960],
                 [money(debt * sign), f"{money(debit_total)}   חובה", acct["name"], acct["key"], 'סה"כ מפתח חשבון'])
        )
        parts.append(line([3627], [f"{money(credit_total)}    זכות"]))
        parts.append(line([3627], [f"{money(debit_total - credit_total)}  הפרש"]))
    parts.append("}\n")
    return "".join(parts).encode("latin-1")
