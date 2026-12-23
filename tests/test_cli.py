from openpyxl import load_workbook

from find_opened_invoices.cli import main
from rtf_builder import Row, build_card


def test_end_to_end_report(tmp_path):
    card = tmp_path / "card.rtf"
    card.write_bytes(build_card([
        {
            "key": "900001",
            "name": 'לקוח א בע"מ',
            "rows": [
                Row("D", 1250, "10/10/26", ref="10001", doc_type="חל"),
                Row("D", 840, "27/10/26", ref="10002", doc_type="חל"),
                Row("C", 840, "05/11/26", ref2="5001", contra="300200"),
                Row("D", 841, "27/11/26", ref="10003", doc_type="חל"),
            ],
        }
    ]))
    terms = tmp_path / "terms.csv"
    terms.write_text("account,terms\n900001,שוטף+30\n", encoding="utf-8")
    out = tmp_path / "report.xlsx"

    assert main([str(card), "-o", str(out), "--as-of", "2026-12-20", "--terms", str(terms)]) == 0

    wb = load_workbook(out)
    assert wb.sheetnames == ["סיכום", "חשבוניות פתוחות", "זכות לא משויכת", "לבדיקה", "שיוכים"]
    summary = list(wb["סיכום"].iter_rows(min_row=2, values_only=True))
    assert summary[0][:5] == ("900001", 'לקוח א בע"מ', 2091, 2091, 1250)
    assert summary[0][7] == "תקין"
    items = {r[2]: r for r in wb["חשבוניות פתוחות"].iter_rows(min_row=2, values_only=True)}
    assert set(items) == {"10001", "10003"}
    assert items["10001"][10] == 20 and items["10001"][11] == "1–30"  # שוטף+30: 31/10 + 30 = 30/11
    assert items["10003"][11] == "טרם הגיע המועד"


def test_ledger_excel_lists_every_movement_with_open_amounts(tmp_path):
    card = tmp_path / "card.rtf"
    card.write_bytes(build_card([
        {
            "key": "900001",
            "name": 'לקוח א בע"מ',
            "rows": [
                Row("D", 1250, "10/10/26", ref="10001", doc_type="חל"),
                Row("D", 840, "27/10/26", ref="10002", doc_type="חל"),
                Row("C", 840, "05/11/26", ref2="5001", contra="300200"),
            ],
        }
    ]))
    ledger = tmp_path / "ledger.xlsx"

    assert main([str(card), "-o", str(tmp_path / "r.xlsx"), "--as-of", "2026-12-20", "--ledger", str(ledger)]) == 0

    ws = load_workbook(ledger)["כרטסת"]
    header = [c.value for c in ws[1]]
    rows = [dict(zip(header, r)) for r in ws.iter_rows(min_row=2, values_only=True)]
    assert [(r["אסמכתא"], r["חובה"], r["זכות"], r["יתרה"]) for r in rows[:3]] == [
        ("10001", 1250, None, 1250), ("10002", 840, None, 2090), (None, None, 840, 1250)]
    assert rows[0]["פתוח"] == 1250 and rows[1]["פתוח"] == 0  # 10002 was paid by the receipt
    assert rows[2]["שויך ל"] == "10002"
    assert rows[3]["סוג"] == 'סה"כ' and rows[3]["יתרה"] == 1250 and rows[3]["פתוח"] == 1250
