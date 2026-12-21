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