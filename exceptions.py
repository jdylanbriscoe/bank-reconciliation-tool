"""Exception review queue: aging, dispositions, journal entries, persistence."""
import os
import pandas as pd
from categorize_ledger import categorize_transactions
from reconcile import append_to_master_ledger, bank_key, parse_date

PATH = "exceptions.csv"
DISPOSITIONS = ["POST_TO_LEDGER", "OUTSTANDING", "INVESTIGATE", "BANK_ERROR"]
ALLOWED = {
    "MISSING_IN_LEDGER": {"POST_TO_LEDGER", "INVESTIGATE", "BANK_ERROR"},
    "AMOUNT_MISMATCH": {"POST_TO_LEDGER", "INVESTIGATE", "BANK_ERROR"},
    "NEEDS_CONFIRMATION": {"POST_TO_LEDGER", "INVESTIGATE", "BANK_ERROR"},
    "MISSING_IN_BANK": {"OUTSTANDING", "INVESTIGATE"},
    "CARRIED_FORWARD_OUTSTANDING": {"OUTSTANDING", "INVESTIGATE"},
}
COLS = ["key", "type", "txn_date", "age_days", "age_bucket", "amount", "ledger_ref",
        "bank_amount", "description", "disposition", "note"]
ACCOUNTS = {"Client / Business Income": "Accounts Receivable", "Bank Fees": "Bank Service Charges",
            "Office & Supplies": "Office Supplies Expense", "UNCATEGORIZED": "Suspense"}


def age_bucket(days):
    return "0-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "90+"


def load_exceptions(path=PATH):
    if not os.path.exists(path):
        return pd.DataFrame(columns=COLS)
    return pd.read_csv(path, dtype={"note": str, "ledger_ref": str}).fillna({"note": "", "ledger_ref": ""})


def build_queue(classified, as_of, path=PATH):
    """Age is measured from the transaction date to the statement end date."""
    saved = load_exceptions(path).set_index("key")
    rows = []
    for _, r in classified.iterrows():
        on_bank = pd.notna(r["bank_date"])
        date = r["bank_date"] if on_bank else r["ledger_date"]
        key = bank_key(date, r["bank_amount"], r["description"]) if on_bank else f"L|{r['ledger_ref']}"
        amount = r["diff"] if r["type"] == "AMOUNT_MISMATCH" else r["bank_amount"] if on_bank else r["ledger_amount"]
        days = (parse_date(as_of) - parse_date(date)).days
        default = "INVESTIGATE"
        if r["type"] == "MISSING_IN_LEDGER" and any(k in str(r["description"]).lower() for k in
                ("fee", "interest", "dividend", "service charge", "overdraft")):
            default = "POST_TO_LEDGER"
        old = saved.loc[key] if key in saved.index else None
        rows.append([key, r["type"], date, days, age_bucket(days), float(amount),
                     r["ledger_ref"] if pd.notna(r["ledger_ref"]) else "",
                     r["bank_amount"] if on_bank else None, r["description"],
                     old["disposition"] if old is not None else default,
                     old["note"] if old is not None else ""])
    return pd.DataFrame(rows, columns=COLS)


def validate(queue):
    problems = []
    for _, r in queue.iterrows():
        if r["disposition"] not in ALLOWED[r["type"]]:
            problems.append(f"{r['description']}: {r['disposition']} is not valid for {r['type']}")
        needs_note = r["disposition"] == "BANK_ERROR" or (
            r["type"] == "NEEDS_CONFIRMATION" and r["disposition"] == "POST_TO_LEDGER")
        if needs_note and not str(r["note"]).strip():
            problems.append(f"{r['description']}: add a note explaining {r['disposition']}")
    return problems


def save_queue(queue, path=PATH):
    old = load_exceptions(path)
    old = old[~old["key"].isin(queue["key"])]
    frames = [f for f in (old, queue) if len(f)]
    if frames:
        pd.concat(frames, ignore_index=True)[COLS].to_csv(path, index=False)


def propose_entries(queue, rules):
    post = queue[queue["disposition"] == "POST_TO_LEDGER"]
    cols = ["key", "date", "memo", "debit_account", "credit_account", "amount"]
    if post.empty:
        return pd.DataFrame(columns=cols)
    categorized = categorize_transactions(post[["description", "amount"]], rules)
    cats = categorized["category"]
    flow_by_category = {}
    if rules is not None and len(rules) and "flow" in rules.columns:
        flow_by_category = rules.drop_duplicates("category").set_index("category")["flow"].to_dict()
    rows = []
    for (_, r), cat in zip(post.iterrows(), cats):
        flow = str(flow_by_category.get(cat, "")).lower()
        if flow == "income" or "interest" in str(cat).lower() or "dividend" in str(cat).lower():
            revenue = "Interest & Dividends Revenue" if "interest" in str(cat).lower() or "dividend" in str(cat).lower() else f"{cat} Revenue"
            debit, credit = ("Cash", revenue) if r["amount"] > 0 else (revenue, "Cash")
        elif flow == "transfer" or "transfer" in str(cat).lower():
            debit, credit = ("Cash", "Transfer Clearing") if r["amount"] > 0 else ("Transfer Clearing", "Cash")
        else:
            other = ACCOUNTS.get(cat, f"{cat} Expense")
            debit, credit = (other, "Cash") if r["amount"] < 0 else ("Cash", other)
        rows.append([r["key"], r["txn_date"], r["description"], debit, credit, abs(round(r["amount"], 2))])
    return pd.DataFrame(rows, columns=cols)


def clear_bank_errors(ledger, queue):
    """A mismatched item the bank got wrong has still cleared: record the bank's amount."""
    ledger = ledger.copy()
    hit = queue[(queue["type"] == "AMOUNT_MISMATCH") & (queue["disposition"] == "BANK_ERROR")]
    for _, r in hit.iterrows():
        m = ledger["ref_id"] == r["ledger_ref"]
        ledger.loc[m, "status"] = "CLEARED"
        ledger.loc[m, "cleared_date"] = r["txn_date"]
        ledger.loc[m, "cleared_amount"] = r["bank_amount"]
    return ledger


def post_to_ledger(ledger, queue):
    post = queue[queue["disposition"] == "POST_TO_LEDGER"]
    ledger = ledger.copy()
    for _, r in post[post["type"] == "AMOUNT_MISMATCH"].iterrows():
        m = ledger["ref_id"] == r["ledger_ref"]
        ledger.loc[m, "original_amount"] = ledger.loc[m, "amount"]
        ledger.loc[m, "amount"] = r["bank_amount"]
        ledger.loc[m, "status"] = "CLEARED"
        ledger.loc[m, "cleared_date"] = r["txn_date"]
    new = post[post["type"] != "AMOUNT_MISMATCH"].rename(columns={"txn_date": "bank_date"})
    return append_to_master_ledger(ledger, None, new)


def confirm_match(ledger, ref_id, cleared_date):
    ledger = ledger.copy()
    m = ledger["ref_id"] == ref_id
    ledger.loc[m, "status"] = "CLEARED"
    ledger.loc[m, "cleared_date"] = cleared_date
    return ledger
