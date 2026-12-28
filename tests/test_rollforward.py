"""Run from the repo root: python generate_sample_data.py && python tests/test_rollforward.py"""
import io, os, sys, tempfile
sys.path.insert(0, os.getcwd())
import pandas as pd
from openpyxl import load_workbook
import exceptions as ex
from categorize_ledger import DEFAULT_RULES
from parse_statement import parse_pdf
from reconcile import *
from report import build_package

S = [parse_pdf(f"sample_data/sample_statement_{i}.pdf") for i in (1, 2, 3)]
os.environ.setdefault("OUT", tempfile.mkdtemp())
store = os.path.join(tempfile.mkdtemp(), "exceptions.csv")


def run(raw, ledger):
    bank = load_bank_df(raw)
    bm, lm, ub, ul = reconcile(bank, filter_ledger_by_bank_dates(ledger, bank), date_tolerance_days=4)
    look = lm.set_index("ref_id")
    ledger = ledger.copy()
    for col in ["status", "cleared_date"]:
        ledger[col] = ledger["ref_id"].map(look[col]).fillna(ledger[col])
    return ledger, classify_exceptions(ub, ul, min(map(parse_date, raw.posted_date)))


def diff(raw, ledger, c):
    t = build_two_sided_reconciliation(raw, ledger, c, 1000, ex.load_exceptions(store))
    v = dict(zip(t.line, t.amount))
    return v["= Adjusted Bank Balance"], v["Unexplained Difference (Adjusted Bank - Adjusted Book)"]


ledger = pd.read_csv("sample_data/sample_ledger.csv", dtype={"cleared_date": str})
for n, (raw, expected) in enumerate(zip(S, [1234.5, 1920.3, 1905.3]), 1):
    ledger, c = run(raw, ledger)
    q = ex.build_queue(c, max(raw.posted_date, key=parse_date), store)
    q.loc[q.type == "MISSING_IN_LEDGER", "disposition"] = "POST_TO_LEDGER"
    assert not ex.validate(q)
    ex.save_queue(q, store)
    entries = ex.propose_entries(q, pd.DataFrame(DEFAULT_RULES))
    ledger, c = run(raw, ex.post_to_ledger(ledger, q))
    bal, d = diff(raw, ledger, c)
    assert (bal, d) == (expected, 0), (n, bal, d, c)
    pkg = build_package(raw, ledger, c, ex.load_exceptions(store), 1000, "Sample")
    open(f"{os.environ['OUT']}/package_{n}.xlsx", "wb").write(pkg)
    print(f"Statement {n}: adjusted {bal:,.2f}, difference {d:.2f}, posted {len(entries)}")

base = dict(status="UNRECONCILED", cleared_date="")
two = pd.DataFrame([dict(ref_id=f"L{i}", date=d, amount=-150.0, description="VENDOR", **base)
                    for i, d in enumerate(["01-02-26", "01-03-26"])])
bank = load_bank_df(pd.DataFrame([dict(posted_date="02-20-26", sign="-", amount=150.0, description="DEBIT")]))
assert reconcile(bank, two)[0].candidates[0] == "L0;L1"
assert reconcile(bank, ex.confirm_match(two, "L1", "02-20-26"))[0].match_ref[0] == "L1"
print("Ambiguous match waits for confirmation: ok")

# mismatch: books say 46.20, bank says 64.20
raw = pd.DataFrame([dict(posted_date="01-18-26", sign="-", amount=64.2, description="SOFTWARE RENEWAL", ending_balance=935.8)])
for choice in ["POST_TO_LEDGER", "BANK_ERROR"]:
    store = os.path.join(tempfile.mkdtemp(), "exceptions.csv")
    led = pd.DataFrame([dict(ref_id="LEDGER-0000", date="01-18-26", amount=-46.2, description="SOFTWARE RENEWAL", **base)])
    led, c = run(raw, led)
    q = ex.build_queue(c, "01-18-26", store)
    assert list(q.type) == ["AMOUNT_MISMATCH"]
    q["disposition"], q["note"] = choice, "test"
    ex.save_queue(q, store)
    led = ex.clear_bank_errors(led, q)
    if choice == "POST_TO_LEDGER":
        led = ex.post_to_ledger(led, q)
    led, c = run(raw, led)
    assert c.empty and diff(raw, led, c)[1] == 0, (choice, c)
    print(f"Mismatch -> {choice}: ok")
