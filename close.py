"""Period close register and posting lock."""
from pathlib import Path
import pandas as pd
from datetime import datetime
PATH = Path("periods.csv")
COLS = ["period", "adjusted_bank_balance", "adjusted_book_balance", "open_item_count",
        "preparer", "reviewer", "close_date", "status", "reopen_reason", "reopen_date"]

def load_periods():
    if not PATH.exists(): return pd.DataFrame(columns=COLS)
    df = pd.read_csv(PATH)
    for c in COLS:
        if c not in df: df[c] = ""
    return df[COLS]

def close_period(as_of, res, opening, preparer="", reviewer=""):
    from reconcile import build_two_sided_reconciliation
    from exceptions import load_exceptions
    bank_raw = res["bank_raw"]
    proof = build_two_sided_reconciliation(bank_raw, res["ledger_df"], res["classified"], opening, load_exceptions())
    vals = dict(zip(proof.line, proof.amount))
    dt = datetime.strptime(as_of, "%m-%d-%y")
    df = load_periods()
    df = df[df.period != dt.strftime("%Y-%m")]
    row = dict(period=dt.strftime("%Y-%m"), adjusted_bank_balance=vals.get("= Adjusted Bank Balance", 0),
               adjusted_book_balance=vals.get("= Adjusted Book Balance", 0),
               open_item_count=len(res["classified"]), preparer=preparer, reviewer=reviewer,
               close_date=datetime.now().strftime("%m/%d/%Y"), status="CLOSED", reopen_reason="", reopen_date="")
    pd.concat([df, pd.DataFrame([row])], ignore_index=True).to_csv(PATH, index=False)

def is_period_closed(as_of):
    try: period = datetime.strptime(as_of, "%m-%d-%y").strftime("%Y-%m")
    except Exception: period = str(as_of)[:7]
    df = load_periods()
    return bool(len(df) and ((df.period == period) & (df.status == "CLOSED")).any())

def reopen_period(period, reason):
    df = load_periods()
    m = df.period == period
    df.loc[m, "status"] = "REOPENED"
    df.loc[m, "reopen_reason"] = reason
    df.loc[m, "reopen_date"] = datetime.now().strftime("%m/%d/%Y")
    df.to_csv(PATH, index=False)
