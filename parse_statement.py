import argparse
import re
import pdfplumber
import pandas as pd



DATE_RE = re.compile(
    r"^(\d{2}-\d{2}-\d{2})\s+(\d{2}-\d{2}-\d{2})\s+([+-])\s+([\d,]+\.\d{2}|\.\d{2})\s+(.*)$"
)
BALANCE_AT_END_RE = re.compile(r"^(.*?)\s+([\d,]+\.\d{2})$")

FOOTER_PATTERNS = [
    r"Statement is continued on next page",
    r"continued on next page",
    r"Page \d+ of \d+",
]


def is_footer(line: str) -> bool:
    return any(re.search(p, line, re.IGNORECASE) for p in FOOTER_PATTERNS)


def parse_amount(s: str) -> float:
    return float(s.replace(",", ""))


def parse_page_lines(lines):
    """Parse extracted text lines into transaction dicts."""
    transactions = []
    current = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        m = DATE_RE.match(line)
        if m:
            if current:
                transactions.append(current)

            posted, effective, sign, amount, rest = m.groups()

            desc = rest
            ending_balance = None
            bm = BALANCE_AT_END_RE.match(rest)
            if bm:
                maybe_desc, maybe_bal = bm.groups()
                if maybe_desc.strip():
                    desc = maybe_desc
                    ending_balance = parse_amount(maybe_bal)

            current = {
                "posted_date": posted,
                "effective_date": effective,
                "sign": sign,
                "amount": parse_amount(amount),
                "description": desc.strip(),
                "ending_balance": ending_balance,
            }
        else:
            if current is not None and not is_footer(line):
                current["description"] += " " + line

    if current:
        transactions.append(current)

    return transactions


def verify_running_balance(df: pd.DataFrame):
    """
    Verify that cumulative arithmetic from each printed balance anchor
    matches the next printed balance.
    """
    discrepancies = []
    running = None

    for idx, row in df.iterrows():
        amount = row["amount"]
        sign = row["sign"]
        delta = -amount if sign == "-" else amount

        if running is not None:
            running += delta

        if pd.notna(row["ending_balance"]):
            printed = row["ending_balance"]
            if running is None:
                running = printed
            else:
                if abs(running - printed) > 0.005:
                    discrepancies.append(
                        {
                            "row": idx,
                            "posted_date": row["posted_date"],
                            "expected": round(running, 2),
                            "printed": printed,
                            "diff": round(running - printed, 2),
                            "description": row["description"][:60],
                        }
                    )
                running = printed

    return discrepancies


def parse_pdf(pdf_path: str) -> pd.DataFrame:
    all_transactions = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            lines = page.extract_text().split("\n")
            page_tx = parse_page_lines(lines)
            print(f"Page {i + 1}: parsed {len(page_tx)} transactions")
            all_transactions.extend(page_tx)
    return pd.DataFrame(all_transactions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Parse a bank statement PDF into a CSV.")
    parser.add_argument("pdf", help="Path to the bank statement PDF")
    parser.add_argument(
        "--out",
        default="parsed_transactions.csv",
        help="Output CSV path (default: parsed_transactions.csv)",
    )
    args = parser.parse_args()

    df = parse_pdf(args.pdf)
    print(df.to_string())
    df.to_csv(args.out, index=False)
    print(f"\nSaved {len(df)} transactions to {args.out}")

    disc = verify_running_balance(df)
    if disc:
        print("\n=== DISCREPANCIES FOUND ===")
        for d in disc:
            print(d)
    else:
        print("\nAll printed balance anchors reconcile.")