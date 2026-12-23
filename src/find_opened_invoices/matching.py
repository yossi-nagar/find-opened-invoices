"""Decide which invoices are still open by allocating credits to debits.

Credits (receipts, credit notes) are allocated to debits (invoices, opening
balance) in passes, from the most to the least certain:

1. EXISTING  – lines that already share a match number in Hashavshevet.
2. REFERENCE – the credit's reference or details name the invoice number.
3. AMOUNT    – the credit equals the sum of one combination of open invoices
               issued before it, and only one combination of amounts fits.
               Among invoices of the same amount, MatchSettings.prefer decides
               (default: the latest one before the payment).
4. ESTIMATED – whatever is left is allocated oldest invoice first.

The sum of what stays open, minus credits left unallocated, plus rounding
written off, always equals the account balance; the report checks this.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from datetime import date

from .models import (
    Account,
    AccountResult,
    Allocation,
    Confidence,
    Movement,
    OpenItem,
    ReviewNote,
    Side,
)

_CONFIDENCE_ORDER = [Confidence.EXISTING, Confidence.REFERENCE, Confidence.AMOUNT, Confidence.ESTIMATED]


@dataclass
class MatchSettings:
    tolerance: float = 1.0  # ₪ difference accepted as rounding in an amount match
    max_combination: int = 4  # largest number of invoices one payment may cover
    max_candidates: int = 30  # open invoices considered for combinations
    # Among invoices of the same amount, which one a payment closes:
    # "recent" = the latest one issued before the payment (fits customers who pay
    # last month's bill), "oldest" = first in, first out.
    prefer: str = "recent"


@dataclass
class _Open:
    movement: Movement
    remaining: float

    @property
    def is_open(self) -> bool:
        return self.remaining > 0.005


def _sort_key(m: Movement) -> tuple[int, date, str]:
    # Opening balance first, then by date, then by Hashavshevet's movement number.
    if m.is_opening:
        return (0, date.min, "")
    return (1, m.date or date.min, m.movement_id.zfill(12))


def _numbers(*texts: str) -> set[str]:
    found: set[str] = set()
    for text in texts:
        found.update(re.findall(r"\d{4,}", text or ""))
    return found


class _Ledger:
    def __init__(self, account: Account, settings: MatchSettings):
        self.account = account
        self.settings = settings
        ordered = sorted(account.movements, key=_sort_key)
        self.debits = [_Open(m, m.amount) for m in ordered if m.side is Side.DEBIT]
        self.credits = [_Open(m, m.amount) for m in ordered if m.side is Side.CREDIT]
        self.allocations: list[Allocation] = []
        self.review: list[ReviewNote] = []
        self.rounding = 0.0

    def allocate(self, credit: _Open, debit: _Open, confidence: Confidence, note: str = "") -> None:
        amount = round(min(credit.remaining, debit.remaining), 2)
        if amount <= 0:
            return
        credit.remaining = round(credit.remaining - amount, 2)
        debit.remaining = round(debit.remaining - amount, 2)
        self.allocations.append(Allocation(credit.movement, debit.movement, amount, confidence, note))

    def write_off(self, item: _Open, note: str) -> None:
        """Close a left-over within tolerance as a rounding difference."""
        if 0.005 < item.remaining <= self.settings.tolerance + 0.005:
            sign = 1 if item.movement.side is Side.DEBIT else -1
            self.rounding = round(self.rounding + sign * item.remaining, 2)
            self.review.append(
                ReviewNote(self.account.key, item.movement, f"הפרש של {item.remaining:.2f} ₪ נסגר כהפרש עיגול ({note})")
            )
            item.remaining = 0.0

    # -------------------------------------------------------------- passes
    def match_existing(self) -> None:
        groups: dict[str, tuple[list[_Open], list[_Open]]] = {}
        for item in self.debits:
            if item.movement.match_id:
                groups.setdefault(item.movement.match_id, ([], []))[0].append(item)
        for item in self.credits:
            if item.movement.match_id:
                groups.setdefault(item.movement.match_id, ([], []))[1].append(item)
        for match_id, (debits, credits) in groups.items():
            for credit in credits:
                for debit in debits:
                    if credit.is_open and debit.is_open:
                        self.allocate(credit, debit, Confidence.EXISTING, f"התאמה {match_id}")

    def match_references(self) -> None:
        for credit in self.credits:
            if not credit.is_open:
                continue
            own = {credit.movement.ref, credit.movement.ref2} - {""}
            named = _numbers(credit.movement.ref, credit.movement.ref2, credit.movement.details) - own
            if not named:
                continue
            for debit in self.debits:
                if debit.is_open and credit.is_open and debit.movement.ref in named:
                    self.allocate(credit, debit, Confidence.REFERENCE, f"אסמכתא {debit.movement.ref}")
                    self.write_off(debit, "התאמה לפי מספר חשבונית")

    def match_amounts(self) -> None:
        for credit in self.credits:
            if not credit.is_open:
                continue
            candidates = [
                d
                for d in self.debits
                if d.is_open and (d.movement.is_opening or not credit.movement.date or (d.movement.date or date.min) <= credit.movement.date)
            ]
            if self.settings.prefer == "recent":
                candidates = candidates[::-1]
            candidates = candidates[: self.settings.max_candidates]
            combination = self._unique_combination(credit, candidates)
            if combination is None:
                continue
            for debit in combination:
                self.allocate(credit, debit, Confidence.AMOUNT, f"צירוף של {len(combination)} חשבוניות")
            for debit in combination:
                self.write_off(debit, "התאמה לפי סכום")
            self.write_off(credit, "התאמה לפי סכום")

    def _unique_combination(self, credit: _Open, candidates: list[_Open]) -> list[_Open] | None:
        target = credit.remaining
        exact: dict[tuple[float, ...], list[_Open]] = {}
        close: dict[tuple[float, ...], list[_Open]] = {}
        for size in range(1, self.settings.max_combination + 1):
            for combo in itertools.combinations(candidates, size):
                total = sum(d.remaining for d in combo)
                diff = abs(total - target)
                if diff > self.settings.tolerance + 0.005:
                    continue
                shape = tuple(sorted(round(d.remaining, 2) for d in combo))
                bucket = exact if diff < 0.005 else close
                # combinations() keeps the candidates' order, so the first combo per
                # shape is the one preferred by settings.prefer.
                bucket.setdefault(shape, list(combo))
        bucket = exact or close
        if len(bucket) == 1:
            return next(iter(bucket.values()))
        if len(bucket) > 1:
            shapes = "; ".join(" + ".join(f"{a:,.2f}" for a in shape) for shape in list(bucket)[:4])
            self.review.append(
                ReviewNote(
                    self.account.key,
                    credit.movement,
                    f"התקבול של {target:,.2f} ₪ מתאים לכמה צירופים של חשבוניות ({shapes}). שויך לפי ותק – לבדוק.",
                )
            )
        return None

    def match_oldest_first(self) -> None:
        for credit in self.credits:
            if not credit.is_open:
                continue
            for debit in self.debits:
                if credit.is_open and debit.is_open:
                    self.allocate(credit, debit, Confidence.ESTIMATED, "לפי ותק")

    # -------------------------------------------------------------- result
    def result(self) -> AccountResult:
        used = {a.confidence for a in self.allocations}
        account_confidence = next(
            (c for c in reversed(_CONFIDENCE_ORDER) if c in used), Confidence.EXISTING
        )
        open_items = [
            OpenItem(debit=d.movement, open_amount=d.remaining, confidence=account_confidence)
            for d in self.debits
            if d.is_open
        ]
        unapplied = [(c.movement, c.remaining) for c in self.credits if c.is_open]
        return AccountResult(
            account=self.account,
            open_items=open_items,
            unapplied_credits=unapplied,
            allocations=self.allocations,
            review=self.review,
            rounding=self.rounding,
        )


def match_account(account: Account, settings: MatchSettings | None = None) -> AccountResult:
    ledger = _Ledger(account, settings or MatchSettings())
    ledger.match_existing()
    ledger.match_references()
    ledger.match_amounts()
    ledger.match_oldest_first()
    result = ledger.result()
    if not result.reconciles:
        result.review.append(
            ReviewNote(
                account.key,
                account.movements[-1] if account.movements else None,  # type: ignore[arg-type]
                f"אזהרה: החישוב ({result.computed_balance:,.2f}) לא שווה ליתרה בכרטסת ({account.printed_balance:,.2f})",
            )
        )
    return result
