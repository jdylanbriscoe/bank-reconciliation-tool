"""Regression coverage for account mapping, defaults and period controls."""
import os, tempfile, sys
sys.path.insert(0, os.getcwd())
import pandas as pd
import exceptions as ex
from close import close_period, is_period_closed, reopen_period, load_periods

def test_journal_mapping():
    rules = pd.DataFrame([
        {"keyword":"INTEREST EARNED","category":"Interest & Dividends","flow":"Income"},
        {"keyword":"SERVICE FEE","category":"Bank Fees","flow":"Expense"},
        {"keyword":"TRANSFER","category":"Internal Transfer","flow":"Transfer"},
    ])
    q = pd.DataFrame([
        {"key":"1","disposition":"POST_TO_LEDGER","txn_date":"01-01-26","description":"INTEREST EARNED","amount":10},
        {"key":"2","disposition":"POST_TO_LEDGER","txn_date":"01-02-26","description":"SERVICE FEE","amount":-5},
        {"key":"3","disposition":"POST_TO_LEDGER","txn_date":"01-03-26","description":"TRANSFER IN","amount":20},
    ])
    je = ex.propose_entries(q, rules)
    assert je.iloc[0].credit_account == "Interest & Dividends Revenue"
    assert je.iloc[1].debit_account == "Bank Service Charges"
    assert "Transfer Clearing" in (je.iloc[2].debit_account, je.iloc[2].credit_account)

def test_defaults_and_export_sheets():
    classified = pd.DataFrame([
        {"type":"MISSING_IN_LEDGER","bank_date":"01-10-26","bank_amount":-15.0,"ledger_ref":None,
         "ledger_date":None,"ledger_amount":None,"diff":None,"description":"MONTHLY SERVICE FEE"},
        {"type":"MISSING_IN_LEDGER","bank_date":"01-11-26","bank_amount":5.0,"ledger_ref":None,
         "ledger_date":None,"ledger_amount":None,"diff":None,"description":"INTEREST EARNED"},
        {"type":"MISSING_IN_LEDGER","bank_date":"01-12-26","bank_amount":-20.0,"ledger_ref":None,
         "ledger_date":None,"ledger_amount":None,"diff":None,"description":"UNKNOWN MERCHANT"},
    ])
    q = ex.build_queue(classified, "01-31-26", tempfile.mktemp(suffix=".csv"))
    assert list(q.disposition) == ["POST_TO_LEDGER", "POST_TO_LEDGER", "INVESTIGATE"]
    from parse_statement import parse_pdf
    from report import build_package
    from openpyxl import load_workbook
    raw = parse_pdf("sample_data/sample_statement_1.pdf")
    saved = ex.load_exceptions(tempfile.mktemp(suffix=".csv"))
    blob = build_package(raw, pd.read_csv("sample_data/sample_ledger.csv"), classified, saved, 1000, "Test")
    wb = load_workbook(__import__("io").BytesIO(blob), read_only=True)
    assert {"Reconciliation", "Ledger_Detail", "Journal Entries", "Exceptions"}.issubset(wb.sheetnames)

def test_period_close_lock():
    import close
    old = close.PATH
    close.PATH = __import__("pathlib").Path(tempfile.mkdtemp()) / "periods.csv"
    try:
        from parse_statement import parse_pdf
        res = {"bank_raw":parse_pdf("sample_data/sample_statement_1.pdf"),
               "ledger_df":pd.read_csv("sample_data/sample_ledger.csv"),
               "classified":pd.DataFrame(columns=["type","bank_date","bank_amount","ledger_ref","ledger_date","ledger_amount","diff","description"])}
        close.close_period("01-31-26", res, 1000, "Prep", "Review")
        assert close.is_period_closed("01-31-26")
        close.reopen_period("2026-01", "Correcting an adjustment")
        assert not close.is_period_closed("01-31-26")
        assert close.load_periods().iloc[0].reopen_reason
    finally:
        close.PATH = old

if __name__ == "__main__":
    test_journal_mapping()
    test_defaults_and_export_sheets()
    test_period_close_lock()
    print("Upgrade tests: ok")
