from datetime import date

import pytest

from find_opened_invoices.matching import MatchSettings, match_account
from find_opened_invoices.models import Account, Confidence, Movement, Side
from find_opened_invoices.terms import due_date

_counter = iter(range(1, 10_000))


def mv(side, amount, day, ref="", ref2="", details="", match_id="", opening=False):
    n = next(_counter)
    return Movement(
        account="1", side=Side.DEBIT if side == "D" else Side.CREDIT, amount=amount,
        doc_date=None if opening else date.fromisoformat(day), value_date=None,
        ref=ref, ref2=ref2, details=details, match_id=match_id, movement_id=str(n), is_opening=opening,
    )


def account(*movements):
    a = Account(key="1", name="לקוח")
    a.movements = list(movements)
    a.printed_balance = a.balance
    return a


def open_refs(result):
    return {(i.debit.label, i.open_amount) for i in result.open_items}


def test_reference_in_receipt_closes_that_invoice():
    r = match_account(account(
        mv("D", 100, "2026-01-01", ref="A1"),
        mv("D", 100, "2026-01-02", ref="20002"),
        mv("C", 100, "2026-02-01", details="תשלום חשבונית 20002"),
    ))
    assert open_refs(r) == {("A1", 100)}
    assert r.allocations[0].confidence is Confidence.REFERENCE
    assert r.reconciles


def test_existing_match_number_wins():
    r = match_account(account(
        mv("D", 100, "2026-01-01", ref="1"),
        mv("D", 100, "2026-01-02", ref="2", match_id="77"),
        mv("C", 100, "2026-02-01", match_id="77"),
    ))
    assert open_refs(r) == {("1", 100)}
    assert r.allocations[0].confidence is Confidence.EXISTING


def test_unique_combination_of_amounts():
    r = match_account(account(
        mv("D", 1250, "2026-01-05", ref="1"),
        mv("D", 840, "2026-01-27", ref="2"),
        mv("D", 500, "2026-01-28", ref="3"),
        mv("C", 2090, "2026-02-05"),
    ))
    assert open_refs(r) == {("3", 500)}
    assert {a.confidence for a in r.allocations} == {Confidence.AMOUNT}


def test_same_amount_prefers_latest_before_payment_by_default():
    movements = [
        mv("D", 840, "2026-01-27", ref="jan"),
        mv("D", 840, "2026-02-27", ref="feb"),
        mv("C", 840, "2026-03-05"),
        mv("D", 840, "2026-03-27", ref="mar"),  # after the payment: not a candidate
    ]
    assert open_refs(match_account(account(*movements))) == {("jan", 840), ("mar", 840)}
    oldest = match_account(account(*movements), MatchSettings(prefer="oldest"))
    assert open_refs(oldest) == {("feb", 840), ("mar", 840)}


def test_rounding_difference_is_closed_and_still_reconciles():
    r = match_account(account(mv("D", 841, "2026-01-27", ref="1"), mv("C", 840, "2026-02-05")))
    assert r.open_items == []
    assert r.rounding == 1.0
    assert r.reconciles
    assert any("עיגול" in n.message for n in r.review)


def test_ambiguous_payment_is_flagged_and_estimated():
    r = match_account(account(
        mv("D", 300, "2026-01-01", ref="1"),
        mv("D", 200, "2026-01-02", ref="2"),
        mv("D", 100, "2026-01-03", ref="3"),
        mv("D", 400, "2026-01-04", ref="4"),
        mv("C", 500, "2026-02-01"),  # 300+200 or 100+400
    ))
    assert any("כמה צירופים" in n.message for n in r.review)
    assert {a.confidence for a in r.allocations} == {Confidence.ESTIMATED}
    assert open_refs(r) == {("3", 100), ("4", 400)}  # oldest first
    assert all(i.confidence is Confidence.ESTIMATED for i in r.open_items)
    assert r.reconciles


def test_opening_balance_and_unapplied_credit():
    r = match_account(account(
        mv("D", 50, "", opening=True),
        mv("C", 80, "2026-01-01"),
    ))
    assert r.open_items == []
    assert r.unapplied_total == 30
    assert r.reconciles


def test_partial_payment_leaves_remainder_open():
    r = match_account(account(mv("D", 1000, "2026-01-01", ref="1"), mv("C", 400, "2026-02-01")))
    assert open_refs(r) == {("1", 600)}


@pytest.mark.parametrize(
    "terms,expected",
    [("0", date(2026, 11, 10)), ("שוטף+30", date(2026, 12, 30)), ("שוטף 60", date(2027, 1, 29)),
     ("30", date(2026, 12, 10)), ("שוטף", date(2026, 11, 30)), ("מזומן", date(2026, 11, 10))],
)
def test_due_dates(terms, expected):
    assert due_date(date(2026, 11, 10), terms) == expected
