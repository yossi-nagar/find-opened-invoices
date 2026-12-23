"""Data types shared by the parser, the matcher and the report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum


class Side(str, Enum):
    DEBIT = "debit"  # חובה: invoice, delivery note, returned check
    CREDIT = "credit"  # זכות: receipt, credit note


class Confidence(str, Enum):
    """How sure we are that a payment belongs to a given invoice."""

    EXISTING = "existing"  # matched already in Hashavshevet (התאמה)
    REFERENCE = "reference"  # the receipt names the invoice number
    AMOUNT = "amount"  # amounts match one way only
    ESTIMATED = "estimated"  # oldest-first fallback; check before collecting

    @property
    def label_he(self) -> str:
        return {
            Confidence.EXISTING: "מותאם בחשבשבת",
            Confidence.REFERENCE: "לפי מספר חשבונית",
            Confidence.AMOUNT: "לפי סכום",
            Confidence.ESTIMATED: "משוער",
        }[self]


@dataclass
class Movement:
    """One ledger line (תנועה) of a customer account."""

    account: str
    side: Side
    amount: float
    doc_date: date | None
    value_date: date | None
    ref: str = ""  # אסמכתא
    ref2: str = ""  # אסמכתא 2
    details: str = ""  # פרטים
    doc_type: str = ""  # סוג תנועה, e.g. "חל"
    contra: str = ""  # חשבון נגדי
    batch: str = ""  # מנה
    movement_id: str = ""  # מספר תנועה
    header_id: str = ""  # מספר כותרת
    match_id: str = ""  # מספר התאמה, when the export has it
    balance: float | None = None  # running balance as printed
    is_opening: bool = False

    @property
    def date(self) -> date | None:
        return self.doc_date or self.value_date

    @property
    def label(self) -> str:
        if self.is_opening:
            return "יתרת פתיחה"
        return self.ref or self.ref2 or self.movement_id


@dataclass
class Account:
    key: str  # מפתח חשבון
    name: str
    sort_code: str = ""
    movements: list[Movement] = field(default_factory=list)
    printed_balance: float | None = None  # last balance printed on the card
    printed_debit_total: float | None = None
    printed_credit_total: float | None = None

    @property
    def debit_total(self) -> float:
        return round(sum(m.amount for m in self.movements if m.side is Side.DEBIT), 2)

    @property
    def credit_total(self) -> float:
        return round(sum(m.amount for m in self.movements if m.side is Side.CREDIT), 2)

    @property
    def balance(self) -> float:
        """What the customer owes: positive means debt."""
        return round(self.debit_total - self.credit_total, 2)


@dataclass
class Allocation:
    credit: Movement
    debit: Movement
    amount: float
    confidence: Confidence
    note: str = ""


@dataclass
class OpenItem:
    debit: Movement
    open_amount: float
    confidence: Confidence  # weakest confidence of the allocations that touched it
    due_date: date | None = None


@dataclass
class ReviewNote:
    account: str
    movement: Movement
    message: str


@dataclass
class AccountResult:
    account: Account
    open_items: list[OpenItem]
    unapplied_credits: list[tuple[Movement, float]]
    allocations: list[Allocation]
    review: list[ReviewNote]
    # Small differences closed by the tolerance: debit left-overs minus credit left-overs.
    rounding: float

    @property
    def open_total(self) -> float:
        return round(sum(i.open_amount for i in self.open_items), 2)

    @property
    def unapplied_total(self) -> float:
        return round(sum(a for _, a in self.unapplied_credits), 2)

    @property
    def computed_balance(self) -> float:
        return round(self.open_total - self.unapplied_total + self.rounding, 2)

    @property
    def reconciles(self) -> bool:
        """Open invoices − unapplied credits + rounding must equal the card's balance."""
        target = self.account.printed_balance
        if target is None:
            target = self.account.balance
        return abs(self.computed_balance - target) < 0.005
