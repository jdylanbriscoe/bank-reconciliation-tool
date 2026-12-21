import pandas as pd
from datetime import datetime, timedelta
from difflib import SequenceMatcher


def parse_date(s: str) -> datetime:
    return datetime.strptime(str(s).strip(), "%m-%d-%y")


def load_bank_df(df: pd.DataFrame) -> pd.DataFrame:
    """Add signed bank_amount column to an already-loaded DataFrame."""
    df = df.copy()
    df["bank_amount"] = df.apply(
        lambda r: r["amount"] if r["sign"] == "-" else -r["amount"], axis=1
    )
    return df


def load_bank(path):
    return load_bank_df(pd.read_csv(path))


def load_ledger(path):
    return pd.read_csv(path)


def filter_ledger_by_bank_dates(ledger: pd.DataFrame, bank: pd.DataFrame, buffer_days: int = 5) -> pd.DataFrame:
    """
    Keep only ledger entries whose date falls within the bank statement's
    date range (+/- buffer_days) so previous months don't clutter the exceptions.
    """
    if bank.empty or ledger.empty:
        return ledger.copy()

    bank_dates = [parse_date(d) for d in bank["posted_date"]]
    min_d, max_d = min(bank_dates) - timedelta(days=buffer_days), max(bank_dates) + timedelta(days=buffer_days)

    def in_range(s):
        try:
            d = parse_date(s)
            return min_d <= d <= max_d
        except Exception:
            return False

    return ledger[ledger["date"].apply(in_range)].reset_index(drop=True)

def reconcile(bank, ledger, date_tolerance_days=2, amount_tolerance=0.01):
    """
    Match bank transactions to ledger entries.
    Ledger amounts use signed convention: debit positive, credit negative,
    matching bank_amount.
    """
    bank = bank.copy()
    ledger = ledger.copy()

    bank["matched"] = False
    ledger["matched"] = False
    bank["match_ref"] = None

    def parse_date(s):
        return datetime.strptime(s, "%m-%d-%y")

    bank_dates = [parse_date(d) for d in bank["posted_date"]]
    ledger_dates = [parse_date(d) for d in ledger["date"]]

    for bi, brow in bank.iterrows():
        best = None
        for li, lrow in ledger.iterrows():
            if ledger.at[li, "matched"]:
                continue
            if abs(brow["bank_amount"] - lrow["amount"]) > amount_tolerance:
                continue
            if abs((bank_dates[bi] - ledger_dates[li]).days) > date_tolerance_days:
                continue
            best = li
            break

        if best is not None:
            bank.at[bi, "matched"] = True
            ledger.at[best, "matched"] = True
            bank.at[bi, "match_ref"] = ledger.at[best, "ref_id"]

    unmatched_bank = bank[~bank["matched"]]
    unmatched_ledger = ledger[~ledger["matched"]]

    return bank, ledger, unmatched_bank, unmatched_ledger

from difflib import SequenceMatcher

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
        best_li = None
        best_score = 0.0
        for li, lrow in ul.iterrows():
            if ul.at[li, "paired_with"] is not None:
                continue
            # Date proximity
            d_bank = datetime.strptime(brow["posted_date"], "%m-%d-%y")
            d_led = datetime.strptime(lrow["date"], "%m-%d-%y")
            if abs((d_bank - d_led).days) > date_tol_days:
                continue
            # Description similarity
            sim = similarity(brow["description"], lrow["description"])
            if sim < 0.6:
                continue
            # Prefer closest amount
            diff = abs(brow["bank_amount"] - lrow["amount"])
            score = sim - diff / max(brow["bank_amount"], 1)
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

    # Anything still unpaired in ledger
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
                exc_type = "PRIOR_PERIOD_CUTOFF"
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
    
    """
    Pair unmatched bank rows with unmatched ledger rows where plausible,
    then classify each exception by type.
    """
    ul = ul.copy()
    ul["paired_with"] = None
    results = []

    for bi, brow in ub.iterrows():
        best_li = None
        best_score = 0.0
        for li, lrow in ul.iterrows():
            if ul.at[li, "paired_with"] is not None:
                continue
            # Date proximity
            d_bank = datetime.strptime(brow["posted_date"], "%m-%d-%y")
            d_led = datetime.strptime(lrow["date"], "%m-%d-%y")
            if abs((d_bank - d_led).days) > date_tol_days:
                continue
            # Description similarity
            sim = similarity(brow["description"], lrow["description"])
            if sim < 0.6:
                continue
            # Prefer closest amount
            diff = abs(brow["bank_amount"] - lrow["amount"])
            score = sim - diff / max(brow["bank_amount"], 1)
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

    # Anything still unpaired in ledger is MISSING_IN_BANK
    for li, lrow in ul.iterrows():
        if lrow["paired_with"] is None:
            results.append({
                "type": "MISSING_IN_BANK",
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
    """
    Append bank transactions that were classified as MISSING_IN_LEDGER
    into the master ledger, assigning new sequential ref_ids.
    """
    ledger = master_ledger.copy()
    if missing_rows.empty:
        return ledger

    # Determine next numeric ref_id
    existing_nums = []
    for ref in ledger["ref_id"].astype(str):
        if ref.startswith("LEDGER-") and ref[7:].isdigit():
            existing_nums.append(int(ref[7:]))
    next_num = max(existing_nums, default=-1) + 1

    new_rows = []
    # missing_rows comes from classify_exceptions (has bank_date, bank_amount, description)
    for _, r in missing_rows.iterrows():
        if pd.isna(r["bank_date"]):
            continue
        new_rows.append({
            "ref_id": f"LEDGER-{next_num:04d}",
            "date": r["bank_date"],
            # Convert signed bank_amount back to ledger convention:
            # if bank_amount > 0 it's a debit => positive in ledger;
            # if bank_amount < 0 it's a credit => negative in ledger.
            "amount": float(r["bank_amount"]),
            "description": r["description"],
        })
        next_num += 1

    if new_rows:
        ledger = pd.concat([ledger, pd.DataFrame(new_rows)], ignore_index=True)

    return ledger

