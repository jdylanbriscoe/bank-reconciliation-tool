import os
import pandas as pd

DEFAULT_RULES_PATH = "category_rules.csv"

# Starter rules based on common bank descriptions + standard accounting buckets
DEFAULT_RULES = [
    # Income & Deposits
    {"keyword": "PAYROLL", "category": "Payroll / Wages", "flow": "Income"},
    {"keyword": "DIRECT DEPOSIT", "category": "Payroll / Wages", "flow": "Income"},
    {"keyword": "CLIENT PAYMENT", "category": "Client / Business Income", "flow": "Income"},
    {"keyword": "INVOICE", "category": "Client / Business Income", "flow": "Income"},
    {"keyword": "DIVIDEND", "category": "Interest & Dividends", "flow": "Income"},
    {"keyword": "INTEREST EARNED", "category": "Interest & Dividends", "flow": "Income"},
    {"keyword": "REFUND", "category": "Refunds & Reimbursements", "flow": "Income"},

    # Debt & Transfers
    {"keyword": "CREDIT CARD PAYMENT", "category": "Credit Card Payment", "flow": "Transfer"},
    {"keyword": "CARD PAYMENT", "category": "Credit Card Payment", "flow": "Transfer"},
    {"keyword": "ATM", "category": "Cash / ATM", "flow": "Transfer"},
    {"keyword": "CASH WITHDRAWAL", "category": "Cash / ATM", "flow": "Transfer"},
    {"keyword": "TRANSFER", "category": "Internal Transfer", "flow": "Transfer"},

    # Bank Fees
    {"keyword": "INTERNATIONAL TRANSACTION FEE", "category": "Bank Fees", "flow": "Expense"},
    {"keyword": "OVERDRAFT FEE", "category": "Bank Fees", "flow": "Expense"},
    {"keyword": "SERVICE FEE", "category": "Bank Fees", "flow": "Expense"},
    {"keyword": "MONTHLY FEE", "category": "Bank Fees", "flow": "Expense"},
    {"keyword": "WIRE FEE", "category": "Bank Fees", "flow": "Expense"},

    # Software & Subscriptions
    {"keyword": "SOFTWARE", "category": "Software & Subscriptions", "flow": "Expense"},
    {"keyword": "SUBSCRIPTION", "category": "Software & Subscriptions", "flow": "Expense"},
    {"keyword": "CLOUD HOSTING", "category": "Software & Subscriptions", "flow": "Expense"},
    {"keyword": "SAAS", "category": "Software & Subscriptions", "flow": "Expense"},
    {"keyword": "STREAMING", "category": "Software & Subscriptions", "flow": "Expense"},

    # Housing & Utilities
    {"keyword": "RENT", "category": "Rent / Housing", "flow": "Expense"},
    {"keyword": "MORTGAGE", "category": "Rent / Housing", "flow": "Expense"},
    {"keyword": "UTILITY", "category": "Utilities", "flow": "Expense"},
    {"keyword": "ELECTRIC", "category": "Utilities", "flow": "Expense"},
    {"keyword": "WATER BILL", "category": "Utilities", "flow": "Expense"},
    {"keyword": "INTERNET", "category": "Utilities", "flow": "Expense"},
    {"keyword": "PHONE BILL", "category": "Utilities", "flow": "Expense"},

    # Food & Groceries
    {"keyword": "GROCERY", "category": "Groceries / Food", "flow": "Expense"},
    {"keyword": "SUPERMARKET", "category": "Groceries / Food", "flow": "Expense"},
    {"keyword": "RESTAURANT", "category": "Dining & Restaurants", "flow": "Expense"},
    {"keyword": "COFFEE", "category": "Dining & Restaurants", "flow": "Expense"},

    # Auto & Travel
    {"keyword": "FUEL", "category": "Fuel & Auto", "flow": "Expense"},
    {"keyword": "GAS STATION", "category": "Fuel & Auto", "flow": "Expense"},
    {"keyword": "PARKING", "category": "Fuel & Auto", "flow": "Expense"},
    {"keyword": "TOLL", "category": "Tolls & Travel", "flow": "Expense"},
    {"keyword": "AIRLINE", "category": "Tolls & Travel", "flow": "Expense"},
    {"keyword": "HOTEL", "category": "Tolls & Travel", "flow": "Expense"},

    # Business & Office
    {"keyword": "OFFICE SUPPLY", "category": "Office & Supplies", "flow": "Expense"},
    {"keyword": "SHIPPING", "category": "Office & Supplies", "flow": "Expense"},
    {"keyword": "POSTAGE", "category": "Office & Supplies", "flow": "Expense"},
    {"keyword": "INSURANCE", "category": "Insurance", "flow": "Expense"},

    # Education & Giving
    {"keyword": "TUITION", "category": "Education", "flow": "Expense"},
    {"keyword": "UNIVERSITY", "category": "Education", "flow": "Expense"},
    {"keyword": "COLLEGE", "category": "Education", "flow": "Expense"},
    {"keyword": "DONATION", "category": "Charitable / Giving", "flow": "Expense"},
]


def load_or_create_rules(path: str = DEFAULT_RULES_PATH) -> pd.DataFrame:
    """Load rules from CSV, or create the default starter rules file."""
    if os.path.exists(path):
        df = pd.read_csv(path)
        # Ensure required columns exist
        for col in ["keyword", "category", "flow"]:
            if col not in df.columns:
                df[col] = ""
        return df.fillna("")
    df = pd.DataFrame(DEFAULT_RULES)
    df.to_csv(path, index=False)
    return df


def save_rules(rules_df: pd.DataFrame, path: str = DEFAULT_RULES_PATH) -> None:
    rules_df.to_csv(path, index=False)


def categorize_transactions(
    ledger_df: pd.DataFrame,
    rules_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Assign a category and flow to each ledger transaction based on keyword matching.
    Rules are sorted by keyword length descending so more specific keywords win.
    """
    df = ledger_df.copy()

    # Ensure description is string and uppercase for matching
    df["description_clean"] = df["description"].astype(str).str.upper()

    # Sort rules so longer keywords match first
    rules = rules_df.copy()
    rules["keyword_clean"] = rules["keyword"].astype(str).str.strip().str.upper()
    rules = rules[rules["keyword_clean"] != ""]
    rules = rules.sort_values(by="keyword_clean", key=lambda s: s.str.len(), ascending=False)

    categories = []
    flows = []
    matched_rules = []

    for _, row in df.iterrows():
        desc = row["description_clean"]
        matched_cat = "UNCATEGORIZED"
        matched_flow = "Unclassified"
        matched_kw = ""

        for _, rule in rules.iterrows():
            kw = rule["keyword_clean"]
            if kw and kw in desc:
                matched_cat = rule["category"]
                matched_flow = rule["flow"]
                matched_kw = rule["keyword"]
                break

        # Fallback based on sign if no keyword matched
        if matched_cat == "UNCATEGORIZED":
            amt = row["amount"]
            if amt > 0:
                matched_flow = "Income / Deposit (Unverified)"
            else:
                matched_flow = "Expense (Unclassified)"

        categories.append(matched_cat)
        flows.append(matched_flow)
        matched_rules.append(matched_kw)

    df["category"] = categories
    df["flow"] = flows
    df["matched_rule"] = matched_rules

    # Drop temporary helper column
    df = df.drop(columns=["description_clean"])
    return df


def build_category_summary(categorized_df: pd.DataFrame) -> pd.DataFrame:
    """Create a summary table of totals by category and flow."""
    if categorized_df.empty:
        return pd.DataFrame(columns=["category", "flow", "count", "total_amount"])

    summary = (
        categorized_df.groupby(["category", "flow"], dropna=False)
        .agg(
            count=("amount", "count"),
            total_amount=("amount", "sum"),
        )
        .reset_index()
        .sort_values(by="total_amount", ascending=True)
    )
    summary["total_amount"] = summary["total_amount"].round(2)
    return summary

def prepare_explorer_df(categorized_df: pd.DataFrame, overrides_df: pd.DataFrame = None) -> pd.DataFrame:
    """
    Prepare categorized transactions for Tab 3 with override support.
    """
    df = categorized_df.copy().reset_index(drop=True)
    if df.empty:
        return df

    if overrides_df is None:
        overrides_df = load_overrides()
    df = apply_overrides(df, overrides_df)

    df["include"] = True
    df["deduction_amount"] = df["amount"].abs()
    df["tx_id"] = [f"TX-{i:04d}" for i in range(len(df))]
    return df


def summarize_explorer_df(
    explorer_df: pd.DataFrame,
    selected_categories: list[str],
    selected_flows: list[str],
) -> pd.DataFrame:
    """
    Filter explorer_df by chosen categories/flows, apply the 'include' toggle,
    and return a summary table of totals by category.
    """
    if explorer_df.empty:
        return pd.DataFrame(columns=["category", "included_count", "excluded_count", "deduction_total"])

    mask = pd.Series(True, index=explorer_df.index)
    if selected_categories:
        mask &= explorer_df["category"].isin(selected_categories)
    if selected_flows:
        mask &= explorer_df["flow"].isin(selected_flows)

    sub = explorer_df[mask]
    if sub.empty:
        return pd.DataFrame(columns=["category", "included_count", "excluded_count", "deduction_total"])

    rows = []
    for cat, grp in sub.groupby("category"):
        inc = grp[grp["include"] == True]
        exc = grp[grp["include"] == False]
        rows.append({
            "category": cat,
            "included_count": len(inc),
            "excluded_count": len(exc),
            "deduction_total": round(float(inc["deduction_amount"].sum()), 2),
        })

    return pd.DataFrame(rows).sort_values("deduction_total", ascending=False)


OVERRIDES_PATH = "manual_overrides.csv"


def load_overrides(path: str = OVERRIDES_PATH) -> pd.DataFrame:
    """Load manual overrides keyed by tx_id (date + amount + description hash)."""
    cols = ["tx_key", "manual_category", "memo"]
    if os.path.exists(path):
        df = pd.read_csv(path)
        for c in cols:
            if c not in df.columns:
                df[c] = ""
        return df[cols].fillna("")
    df = pd.DataFrame(columns=cols)
    df.to_csv(path, index=False)
    return df


def save_overrides(df: pd.DataFrame, path: str = OVERRIDES_PATH) -> None:
    df[["tx_key", "manual_category", "memo"]].fillna("").to_csv(path, index=False)


def build_tx_key(df: pd.DataFrame) -> pd.Series:
    """Stable key across re-categorizations: date + amount + description."""
    return (
        df["date"].astype(str).str.strip()
        + "|"
        + df["amount"].round(2).astype(str)
        + "|"
        + df["description"].astype(str).str.strip().str[:60]
    )


def apply_overrides(categorized_df: pd.DataFrame, overrides_df: pd.DataFrame) -> pd.DataFrame:
    """
    Merge manual_category and memo into categorized_df by tx_key.
    Adds columns: tx_key, auto_category, manual_category, memo, final_category.
    final_category uses manual_category if non-empty, else auto_category.
    """
    df = categorized_df.copy().reset_index(drop=True)
    if "tx_key" not in df.columns:
        df["tx_key"] = build_tx_key(df)

    df["auto_category"] = df["category"]

    ov = overrides_df.copy().fillna("")
    if not ov.empty:
        ov = ov.drop_duplicates(subset=["tx_key"], keep="last")
        df = df.merge(ov, on="tx_key", how="left")
    else:
        df["manual_category"] = ""
        df["memo"] = ""

    df["manual_category"] = df.get("manual_category", "").fillna("")
    df["memo"] = df.get("memo", "").fillna("")
    df["final_category"] = df.apply(
        lambda r: r["manual_category"].strip() if str(r["manual_category"]).strip() else r["auto_category"],
        axis=1,
    )
    return df

BUDGET_PATH = "budget.csv"


def load_budget(categories: list[str], path: str = BUDGET_PATH) -> pd.DataFrame:
    """
    Load budget.csv (category, budget) or initialize a blank/default budget
    for all known categories.
    """
    if os.path.exists(path):
        df = pd.read_csv(path)
        if "category" not in df.columns:
            df["category"] = ""
        if "budget" not in df.columns:
            df["budget"] = 0.0
        df["budget"] = pd.to_numeric(df["budget"], errors="coerce").fillna(0.0)
        # Ensure all current categories exist in the budget table
        existing = set(df["category"].astype(str))
        missing = [c for c in categories if c not in existing]
        if missing:
            extra = pd.DataFrame({"category": missing, "budget": 0.0})
            df = pd.concat([df, extra], ignore_index=True)
        return df[["category", "budget"]]
    df = pd.DataFrame({"category": categories, "budget": 0.0})
    df.to_csv(path, index=False)
    return df


def save_budget(df: pd.DataFrame, path: str = BUDGET_PATH) -> None:
    df[["category", "budget"]].to_csv(path, index=False)


def build_budget_vs_actual(
    active_df: pd.DataFrame,
    budget_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Compare included deduction totals per final_category against budgets.
    Returns columns: category, budget, actual_included, variance, variance_pct, status
    """
    cols = ["category", "budget", "actual_included", "variance", "variance_pct", "status"]
    if active_df.empty:
        return pd.DataFrame(columns=cols)

    included = active_df[active_df["include"] == True]
    actual_by_cat = (
        included.groupby("final_category")["deduction_amount"]
        .sum()
        .round(2)
        .to_dict()
    )

    rows = []
    for _, brow in budget_df.iterrows():
        cat = str(brow["category"])
        budget = float(brow["budget"] or 0.0)
        actual = float(actual_by_cat.get(cat, 0.0))
        variance = round(budget - actual, 2)
        if budget > 0:
            variance_pct = round((variance / budget) * 100, 1)
            if actual > budget:
                status = "OVER BUDGET"
            elif actual >= budget * 0.9:
                status = "NEAR LIMIT"
            else:
                status = "UNDER"
        else:
            variance_pct = None
            status = "NO BUDGET" if actual > 0 else "—"

        rows.append({
            "category": cat,
            "budget": round(budget, 2),
            "actual_included": round(actual, 2),
            "variance": variance,
            "variance_pct": variance_pct,
            "status": status,
        })

    return pd.DataFrame(rows, columns=cols)