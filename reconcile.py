import os
import re
import shutil
from datetime import datetime, timedelta
from datetime import datetime as dt
from difflib import SequenceMatcher
import pandas as pd

AUDIT_LOG_PATH = "audit_log.csv"
BACKUP_DIR = "backups"


def parse_date(s: str) -> datetime:
    return datetime.strptime(str(s).strip(), "%m-%d-%y")


def load_bank_df(df: pd.DataFrame) -> pd.DataFrame:
    """Add natural signed bank_amount column: outflow (-) negative, inflow (+) positive."""
    df = df.copy()
    df["bank_amount"] = df.apply(
        lambda r: -r["amount"] if r["sign"] == "-" else r["amount"], axis=1
    )
    return df


def load_bank(path):
    return load_bank_df(pd.read_csv(path))


def load_ledger(path):
    return pd.read_csv(path)


def filter_ledger_by_bank_dates(
    ledger: pd.DataFrame, bank: pd.DataFrame, buffer_days: int = 5
) -> pd.DataFrame:
    """
    Keep:
      1) ledger entries inside the bank statement date range (+/- buffer_days), AND
      2) any older ledger entries whose status is NOT 'CLEARED' (carry-forward
         uncleared/outstanding items across months).
    """
    if bank.empty or ledger.empty:
        return ledger.copy()

    bank_dates = [parse_date(d) for d in bank["posted_date"]]
    min_d = min(bank_dates) - timedelta(days=buffer_days)
    max_d = max(bank_dates) + timedelta(days=buffer_days)

    def in_range(s):
        try:
            d = parse_date(s)
            return min_d <= d <= max_d
        except Exception:
            return False

    date_mask = ledger["date"].apply(in_range)
    if "status" in ledger.columns:
        uncleared_mask = ledger["status"].fillna("UNRECONCILED").str.upper() != "CLEARED"
    else:
        uncleared_mask = pd.Series(False, index=ledger.index)

    # Old items that cleared on this statement must stay visible on a re-run
    cleared_here = pd.Series(False, index=ledger.index)
    if "cleared_date" in ledger.columns:
        cleared_here = ledger["cleared_date"].apply(in_range)

    return ledger[date_mask | uncleared_mask | cleared_here].reset_index(drop=True)


CHECK_RE = re.compile(r"(?:CHECK|CHK)\s*#?\s*(\d+)", re.I)


def check_no(text):
    m = CHECK_RE.search(str(text))
    return m.group(1) if m else None


def reconcile(bank, ledger, date_tolerance_days=2, amount_tolerance=0.01):
    """
    Pass 1: amount + date window (or a row already cleared on that bank date).
    Pass 2: uncleared items up to 180 days old, by check number or a unique amount.
    Ambiguous late matches are listed in bank['candidates'] for manual confirmation.
    """
    bank, ledger = bank.copy(), ledger.copy()
    bank["matched"], ledger["matched"] = False, False
    bank["match_ref"], bank["candidates"] = None, ""
    for col, default in [("status", "UNRECONCILED"), ("cleared_date", "")]:
        ledger[col] = ledger[col].fillna(default) if col in ledger.columns else default
    cleared = ledger["status"].str.upper() == "CLEARED"
    # cleared_amount is set when the bank cleared an item at the wrong amount
    target = ledger["amount"]
    if "cleared_amount" in ledger.columns:
        target = pd.to_numeric(ledger["cleared_amount"], errors="coerce").fillna(target)

    def same(bi, li):
        a, b = check_no(bank.at[bi, "description"]), check_no(ledger.at[li, "description"])
        return abs(bank.at[bi, "bank_amount"] - target[li]) <= amount_tolerance and not (a and b and a != b)

    def gap(bi, li):
        return (parse_date(bank.at[bi, "posted_date"]) - parse_date(ledger.at[li, "date"])).days

    def take(bi, li):
        bank.at[bi, "matched"] = ledger.at[li, "matched"] = True
        bank.at[bi, "match_ref"] = ledger.at[li, "ref_id"]
        ledger.at[li, "status"] = "CLEARED"
        ledger.at[li, "cleared_date"] = bank.at[bi, "posted_date"]

    for bi in bank.index:
        for li in ledger.index:
            if ledger.at[li, "matched"] or not same(bi, li):
                continue
            if cleared[li]:
                d = str(ledger.at[li, "cleared_date"])
                ok = d == bank.at[bi, "posted_date"] or (not d and abs(gap(bi, li)) <= date_tolerance_days)
            else:
                ok = abs(gap(bi, li)) <= date_tolerance_days
            if ok:
                take(bi, li)
                break

    late = {
        bi: [li for li in ledger.index
             if not cleared[li] and not ledger.at[li, "matched"] and same(bi, li) and 0 < gap(bi, li) <= 180]
        for bi in bank.index[~bank["matched"]]
    }
    for bi, c in late.items():
        number = check_no(bank.at[bi, "description"])
        exact = [li for li in c if number and check_no(ledger.at[li, "description"]) == number]
        c = exact or c
        rivals = [x for x, other in late.items() if x != bi and set(c) & set(other)]
        if len(c) == 1 and not ledger.at[c[0], "matched"] and (exact or not rivals):
            take(bi, c[0])
        elif c:
            bank.at[bi, "candidates"] = ";".join(str(ledger.at[li, "ref_id"]) for li in c)

    unmatched_ledger = ledger[~ledger["matched"] & (ledger["status"].str.upper() != "CLEARED")]
    return bank, ledger, bank[~bank["matched"]], unmatched_ledger


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a[:60], b[:60]).ratio()


def classify_exceptions(
    ub: pd.DataFrame,
    ul: pd.DataFrame,
    earliest_bank_date=None,
    date_tol_days=5,
):
    """
    Pair unmatched bank rows with unmatched ledger rows where plausible,
    then classify each exception by type.
    If earliest_bank_date is provided, ledger items dated before it are tagged
    as PRIOR_PERIOD_CUTOFF instead of MISSING_IN_BANK.
    """
    ul = ul.copy()
    ul["paired_with"] = None
    results = []

    for bi, brow in ub.iterrows():
        if brow.get("candidates", ""):
            results.append({
                "type": "NEEDS_CONFIRMATION", "bank_date": brow["posted_date"],
                "bank_amount": brow["bank_amount"], "ledger_ref": None, "ledger_date": None,
                "ledger_amount": None, "diff": None, "description": brow["description"][:70],
                "candidates": brow["candidates"],
            })
            continue
        best_li = None
        best_score = 0.0
        for li, lrow in ul.iterrows():
            if ul.at[li, "paired_with"] is not None:
                continue
            d_bank = datetime.strptime(brow["posted_date"], "%m-%d-%y")
            d_led = datetime.strptime(lrow["date"], "%m-%d-%y")
            if abs((d_bank - d_led).days) > date_tol_days:
                continue
            sim = similarity(brow["description"], lrow["description"])
            if sim < 0.6:
                continue
            diff = abs(brow["bank_amount"] - lrow["amount"])
            score = sim - diff / max(abs(brow["bank_amount"]), 1)
            if score > best_score:
                best_score = score
                best_li = li

        if best_li is not None:
            lrow = ul.loc[best_li]
            results.append({
                "type": "AMOUNT_MISMATCH",
                "bank_date": brow["posted_date"],
                "bank_amount": brow["bank_amount"],
                "ledger_ref": lrow["ref_id"],
                "ledger_date": lrow["date"],
                "ledger_amount": lrow["amount"],
                "diff": round(brow["bank_amount"] - lrow["amount"], 2),
                "description": brow["description"][:70],
            })
            ul.at[best_li, "paired_with"] = bi
        else:
            results.append({
                "type": "MISSING_IN_LEDGER",
                "bank_date": brow["posted_date"],
                "bank_amount": brow["bank_amount"],
                "ledger_ref": None,
                "ledger_date": None,
                "ledger_amount": None,
                "diff": None,
                "description": brow["description"][:70],
            })

    cutoff_date = None
    if earliest_bank_date is not None:
        cutoff_date = (
            datetime.strptime(earliest_bank_date, "%m-%d-%y")
            if isinstance(earliest_bank_date, str)
            else earliest_bank_date
        )

    for li, lrow in ul.iterrows():
        if lrow["paired_with"] is None:
            ledger_dt = datetime.strptime(lrow["date"], "%m-%d-%y")
            if cutoff_date is not None and ledger_dt < cutoff_date:
                exc_type = "CARRIED_FORWARD_OUTSTANDING"
            else:
                exc_type = "MISSING_IN_BANK"

            results.append({
                "type": exc_type,
                "bank_date": None,
                "bank_amount": None,
                "ledger_ref": lrow["ref_id"],
                "ledger_date": lrow["date"],
                "ledger_amount": lrow["amount"],
                "diff": None,
                "description": lrow["description"][:70],
            })

    return pd.DataFrame(results)


def append_to_master_ledger(
    master_ledger: pd.DataFrame,
    bank: pd.DataFrame,
    missing_rows: pd.DataFrame,
) -> pd.DataFrame:
    ledger = master_ledger.copy()
    if missing_rows.empty:
        return ledger

    if "status" not in ledger.columns:
        ledger["status"] = "UNRECONCILED"
    if "cleared_date" not in ledger.columns:
        ledger["cleared_date"] = ""

    existing_nums = []
    for ref in ledger["ref_id"].astype(str):
        if ref.startswith("LEDGER-") and ref[7:].isdigit():
            existing_nums.append(int(ref[7:]))
    next_num = max(existing_nums, default=-1) + 1

    new_rows = []
    for _, r in missing_rows.iterrows():
        if pd.isna(r["bank_date"]):
            continue
        new_rows.append({
            "ref_id": f"LEDGER-{next_num:04d}",
            "date": r["bank_date"],
            "amount": float(r["bank_amount"]),
            "description": r["description"],
            "status": "CLEARED",
            "cleared_date": r["bank_date"],
        })
        next_num += 1

    if new_rows:
        ledger = pd.concat([ledger, pd.DataFrame(new_rows)], ignore_index=True)

    return ledger


def init_audit_log(path: str = AUDIT_LOG_PATH) -> pd.DataFrame:
    cols = ["timestamp", "action", "details", "backup_file", "active"]
    if os.path.exists(path):
        return pd.read_csv(path)
    df = pd.DataFrame(columns=cols)
    df.to_csv(path, index=False)
    return df


def log_action(
    action: str,
    details: str,
    backup_file: str = "",
    path: str = AUDIT_LOG_PATH,
):
    df = init_audit_log(path)
    new_row = {
        "timestamp": dt.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "details": details,
        "backup_file": backup_file,
        "active": True,
    }
    df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
    df.to_csv(path, index=False)
    return df


def backup_ledger_file(
    ledger_path: str = "internal_ledger.csv",
    backup_dir: str = BACKUP_DIR,
) -> str:
    """Copy the current ledger to backups/ before mutating it. Returns backup path."""
    os.makedirs(backup_dir, exist_ok=True)
    ts = dt.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(backup_dir, f"internal_ledger_{ts}.csv")
    if os.path.exists(ledger_path):
        shutil.copy2(ledger_path, backup_path)
    return backup_path


def can_undo_last_append(
    audit_path: str = AUDIT_LOG_PATH,
) -> tuple[bool, str | None]:
    """
    Returns (can_undo, backup_file_path) if the most recent active action
    was APPEND_LEDGER.
    """
    df = init_audit_log(audit_path)
    if df.empty:
        return False, None

    last = df.iloc[-1]
    if last["action"] == "APPEND_LEDGER" and bool(last["active"]):
        bf = str(last["backup_file"]) if pd.notna(last["backup_file"]) else ""
        if bf and os.path.exists(bf):
            return True, bf
    return False, None


def undo_last_append(
    ledger_path: str = "internal_ledger.csv",
    audit_path: str = AUDIT_LOG_PATH,
) -> tuple[bool, str]:
    """Restore the backup file from the last APPEND_LEDGER action and log the undo."""
    can_undo, backup_file = can_undo_last_append(audit_path)
    if not can_undo or not backup_file:
        return False, "No reversible APPEND_LEDGER action found."

    shutil.copy2(backup_file, ledger_path)

    df = pd.read_csv(audit_path)
    df.loc[df.index[-1], "active"] = False
    df.to_csv(audit_path, index=False)

    log_action(
        "UNDO_APPEND",
        f"Restored ledger from {backup_file}",
        backup_file=backup_file,
        path=audit_path,
    )
    return True, f"Ledger restored from {backup_file}"


def build_reconciliation_proof(bank_raw: pd.DataFrame, bank_m: pd.DataFrame) -> pd.DataFrame:
    """
    Compute a classic bank reconciliation proof from the parsed statement:
    Beginning Balance + Cleared Credits - Cleared Debits = Calculated Ending Balance.
    Correctly derives Beginning Balance by subtracting the cumulative movement of
    ALL transactions up to and including the first printed balance anchor.
    """
    if bank_raw.empty:
        return pd.DataFrame(columns=["line", "amount"])

    anchors = bank_raw[bank_raw["ending_balance"].notna()]
    if anchors.empty:
        return pd.DataFrame(columns=["line", "amount"])

    first_idx = anchors.index[0]
    first_anchor = float(bank_raw.at[first_idx, "ending_balance"])

    # Sum all signed movements from row 0 through the first anchor row
    pre_anchor = bank_raw.loc[:first_idx]
    cumulative_delta = 0.0
    for _, r in pre_anchor.iterrows():
        amt = float(r["amount"])
        cumulative_delta += amt if r["sign"] == "+" else -amt

    beginning_balance = round(first_anchor - cumulative_delta, 2)
    # Roll forward past any rows after the last printed balance
    tail = bank_raw.loc[anchors.index[-1]:].iloc[1:]
    last_anchor = round(float(anchors.iloc[-1]["ending_balance"]) + sum(
        -a if s == "-" else a for a, s in zip(tail["amount"], tail["sign"])), 2)

    matched = bank_m[bank_m["matched"]]
    cleared_credits = float(matched[matched["bank_amount"] > 0]["amount"].sum())
    cleared_debits = float(matched[matched["bank_amount"] < 0]["amount"].sum())

    calculated_ending = round(beginning_balance + cleared_credits - cleared_debits, 2)
    difference = round(calculated_ending - last_anchor, 2)

    proof = pd.DataFrame([
        {"line": "Beginning Balance (derived)", "amount": beginning_balance},
        {"line": "+ Cleared Credits", "amount": cleared_credits},
        {"line": "- Cleared Debits", "amount": cleared_debits},
        {"line": "= Calculated Ending Balance", "amount": calculated_ending},
        {"line": "Printed Statement Ending Balance", "amount": last_anchor},
        {"line": "Difference (Calculated - Printed)", "amount": difference},
    ])
    return proof

def detect_anomalies(
    df: pd.DataFrame,
    amount_col: str = "amount",
    date_col: str = "date",
    desc_col: str = "description",
    category_col: str | None = None,
    duplicate_days: int = 1,
    outlier_multiplier: float = 3.0,
    large_round_threshold: float = 500.0,
) -> pd.DataFrame:
    """
    Scan a ledger or categorized DataFrame for potential anomalies:
    - POTENTIAL_DUPLICATE: same/similar amount, close date, similar description
    - AMOUNT_OUTLIER: abs(amount) > outlier_multiplier * median(abs(amount)) in category
    - ROUND_DOLLAR_LARGE: round dollar amount >= large_round_threshold
    Returns a DataFrame with columns: row_index, anomaly_type, date, amount, category, description, detail
    """
    results = []
    if df.empty:
        return pd.DataFrame(
            columns=["row_index", "anomaly_type", "date", "amount", "category", "description", "detail"]
        )

    work = df.copy().reset_index(drop=True)
    work["_abs_amount"] = work[amount_col].abs()
    work["_parsed_date"] = pd.to_datetime(work[date_col], format="%m-%d-%y", errors="coerce")

    if category_col and category_col in work.columns:
        work["_cat"] = work[category_col].fillna("UNCATEGORIZED")
    else:
        work["_cat"] = "ALL"

    # 1. Duplicate detection
    for i in range(len(work)):
        for j in range(i + 1, len(work)):
            r1, r2 = work.iloc[i], work.iloc[j]
            if pd.isna(r1["_parsed_date"]) or pd.isna(r2["_parsed_date"]):
                continue
            if abs((r1["_parsed_date"] - r2["_parsed_date"]).days) > duplicate_days:
                continue
            if abs(r1["_abs_amount"] - r2["_abs_amount"]) > 0.01:
                continue
            # Sign must match too
            if (r1[amount_col] > 0) != (r2[amount_col] > 0):
                continue
            sim = similarity(str(r1[desc_col]), str(r2[desc_col]))
            if sim >= 0.65:
                detail = f"Matches row {j} ({r2[date_col]} | {r2[amount_col]:.2f} | sim={sim:.2f})"
                results.append({
                    "row_index": i,
                    "anomaly_type": "POTENTIAL_DUPLICATE",
                    "date": r1[date_col],
                    "amount": float(r1[amount_col]),
                    "category": r1["_cat"],
                    "description": str(r1[desc_col])[:70],
                    "detail": detail,
                })

    # 2. Outlier detection by category
    for cat, grp in work.groupby("_cat"):
        med = grp["_abs_amount"].median()
        if pd.isna(med) or med <= 0:
            continue
        threshold = med * outlier_multiplier
        outliers = grp[grp["_abs_amount"] > threshold]
        for idx, row in outliers.iterrows():
            results.append({
                "row_index": idx,
                "anomaly_type": "AMOUNT_OUTLIER",
                "date": row[date_col],
                "amount": float(row[amount_col]),
                "category": cat,
                "description": str(row[desc_col])[:70],
                "detail": f"Abs amount {row['_abs_amount']:.2f} > {outlier_multiplier}x median ({med:.2f})",
            })

    # 3. Large round dollar check
    round_mask = (work["_abs_amount"] >= large_round_threshold) & (
        (work["_abs_amount"] % 1).round(2) == 0.0
    )
    for idx, row in work[round_mask].iterrows():
        results.append({
            "row_index": idx,
            "anomaly_type": "ROUND_DOLLAR_LARGE",
            "date": row[date_col],
            "amount": float(row[amount_col]),
            "category": row["_cat"],
            "description": str(row[desc_col])[:70],
            "detail": f"Large round dollar amount >= ${large_round_threshold:.0f}",
        })

    if not results:
        return pd.DataFrame(
            columns=["row_index", "anomaly_type", "date", "amount", "category", "description", "detail"]
        )

    return pd.DataFrame(results).drop_duplicates(subset=["row_index", "anomaly_type"]).reset_index(drop=True)

def bank_key(date, amount, description):
    return f"B|{date}|{float(amount):.2f}|{str(description)[:40]}"


def rec_items(bank_raw, ledger_full, classified, saved=None):
    """
    Single source for the screen and the Excel package.
    Returns (statement ending balance, ledger rows through period end, reconciling items).
    """
    end = max(parse_date(d) for d in bank_raw["posted_date"])
    anchor = bank_raw["ending_balance"].last_valid_index()
    tail = bank_raw.loc[anchor:].iloc[1:]
    ending = float(bank_raw.at[anchor, "ending_balance"]) + sum(
        -a if s == "-" else a for a, s in zip(tail["amount"], tail["sign"]))
    book = ledger_full[ledger_full["date"].apply(parse_date) <= end]

    errors = {}
    if saved is not None and len(saved):
        for _, r in saved[saved["disposition"] == "BANK_ERROR"].iterrows():
            if parse_date(r["txn_date"]) <= end:
                errors[r["key"]] = r

    items, mismatched = [], set()

    def add(code, key, kind, date, amount, desc):
        items.append({"code": code, "key": key, "type": kind, "txn_date": date,
                      "amount": float(amount), "description": desc})

    for _, r in classified.iterrows():
        if r["type"] == "AMOUNT_MISMATCH":
            mismatched.add(r["ledger_ref"])
        if r["type"] not in ("MISSING_IN_LEDGER", "AMOUNT_MISMATCH"):
            continue
        key = bank_key(r["bank_date"], r["bank_amount"], r["description"])
        if key in errors:
            continue
        if r["type"] == "AMOUNT_MISMATCH":
            add("BOOK_ERR", key, r["type"], r["bank_date"], r["diff"], r["description"])
        else:
            add("UNREC_CR" if r["bank_amount"] > 0 else "UNREC_CH", key, r["type"],
                r["bank_date"], r["bank_amount"], r["description"])

    for _, r in book.iterrows():
        done = str(r.get("status", "")).upper() == "CLEARED" and (
            pd.isna(r.get("cleared_date")) or not str(r.get("cleared_date"))
            or parse_date(r["cleared_date"]) <= end)
        if not done and r["ref_id"] not in mismatched:
            add("DIT" if r["amount"] > 0 else "OC", f"L|{r['ref_id']}", "OUTSTANDING",
                r["date"], r["amount"], r["description"])

    # bank_amount on a saved bank error is the amount the bank got wrong
    for key, r in errors.items():
        add("BANK_ADJ", key, "BANK_ERROR", r["txn_date"], -float(r["amount"]), r["description"])

    cols = ["code", "key", "type", "txn_date", "amount", "description"]
    return round(ending, 2), book, pd.DataFrame(items, columns=cols)


def build_two_sided_reconciliation(bank_raw, ledger_full, classified, opening_book_balance=0.0, saved=None):
    ending, book, items = rec_items(bank_raw, ledger_full, classified, saved)
    total = items.groupby("code")["amount"].sum()
    dit, oc = total.get("DIT", 0.0), -total.get("OC", 0.0)
    cr, ch = total.get("UNREC_CR", 0.0), -total.get("UNREC_CH", 0.0)
    err, adj = total.get("BOOK_ERR", 0.0), total.get("BANK_ADJ", 0.0)
    bal = opening_book_balance + book["amount"].sum()
    adj_bank, adj_book = ending + dit - oc + adj, bal + cr - ch + err
    rows = [
        ("Bank Side", "Statement Ending Balance", ending),
        ("Bank Side", "+ Deposits in Transit", dit),
        ("Bank Side", "- Outstanding Checks/Debits", oc),
        ("Bank Side", "± Bank Errors", adj),
        ("Bank Side", "= Adjusted Bank Balance", adj_bank),
        ("Book Side", "Book Balance (opening + ledger activity)", bal),
        ("Book Side", "+ Unrecorded Credits", cr),
        ("Book Side", "- Unrecorded Charges", ch),
        ("Book Side", "± Book Errors (amount mismatches)", err),
        ("Book Side", "= Adjusted Book Balance", adj_book),
        ("Summary", "Unexplained Difference (Adjusted Bank - Adjusted Book)", adj_bank - adj_book),
    ]
    df = pd.DataFrame(rows, columns=["side", "line", "amount"])
    df["amount"] = df["amount"].astype(float).round(2) + 0.0
    return df
