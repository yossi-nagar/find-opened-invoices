from datetime import date

import pytest

from find_opened_invoices.models import Side
from find_opened_invoices.rtf_ledger import LedgerParseError, parse_date, parse_ledger_rtf, parse_number
from rtf_builder import Row, build_card


def sample(debt_negative=True):
    return build_card(
        [
            {
                "key": "900001",
                "name": 'לקוח א בע"מ',
                "opening": 500.0,
                "rows": [
                    Row("D", 1200.0, "05/01/26", ref="10001", ref2="7001", details="תעודת משלוח 7001", doc_type="חל"),
                    Row("D", 300.0, "20/01/26", ref="10002", details="שירות חודשי 01.2026", doc_type="חל"),
                    Row("C", 1200.0, "01/02/26", ref2="5001", details='לקוח א בע"מ', contra="300200"),
                ],
            },
            {
                "key": "900002",
                "name": 'לקוח ב בע"מ',
                "rows": [Row("D", 99.9, "03/03/26", ref="10003", doc_type="חל")],
            },
        ],
        debt_negative=debt_negative,
    )


@pytest.mark.parametrize("debt_negative", [True, False])
def test_reads_accounts_movements_and_sides(debt_negative):
    accounts = parse_ledger_rtf(sample(debt_negative))
    assert [a.key for a in accounts] == ["900001", "900002"]
    a = accounts[0]
    assert a.name == 'לקוח א בע"מ'
    opening, inv1, inv2, rcpt = a.movements
    assert opening.is_opening and opening.side is Side.DEBIT and opening.amount == 500.0
    assert (inv1.side, inv1.amount, inv1.ref, inv1.ref2, inv1.doc_type) == (Side.DEBIT, 1200.0, "10001", "7001", "חל")
    assert inv1.doc_date == date(2026, 1, 5)
    assert inv2.ref2 == "" and inv2.details == "שירות חודשי 01.2026"
    assert rcpt.side is Side.CREDIT and rcpt.ref2 == "5001" and rcpt.contra == "300200"
    assert a.balance == 800.0
    assert a.printed_balance == 800.0
    assert a.printed_debit_total == 1500.0 and a.printed_credit_total == 1200.0
    assert accounts[1].balance == pytest.approx(99.9)


def test_rejects_non_rtf():
    with pytest.raises(LedgerParseError):
        parse_ledger_rtf(b"hello")


def test_values():
    assert parse_number("-2,985.00") == -2985.0
    assert parse_number("2,985.00-") == -2985.0
    assert parse_number("1,250.00") == 1250.0
    assert parse_number("abc") is None
    assert parse_date("27/01/25") == date(2025, 1, 27)
    assert parse_date("27/01/2025") == date(2025, 1, 27)
    assert parse_date("x") is None
