import os
import pandas as pd
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT_DIR = "sample_data"
os.makedirs(OUT_DIR, exist_ok=True)

# Synthetic Month 1 transactions (fake)
month1 = [
    ("01-05-26", "01-05-26", "-", 120.00, "OFFICE SUPPLY STORE INVOICE 1001", 880.00),
    ("01-08-26", "01-08-26", "-", 45.50, "CLOUD HOSTING MONTHLY FEE", None),
    ("01-10-26", "01-10-26", "+", 500.00, "CLIENT PAYMENT ACH 8821", 1334.50),
]

# Synthetic Month 2 transactions (overlapping last day + new month)
month2 = [
    ("01-10-26", "01-10-26", "+", 500.00, "CLIENT PAYMENT ACH 8821", None),
    ("01-18-26", "01-18-26", "-", 64.20, "SOFTWARE SUBSCRIPTION RENEWAL", 1270.30),
    ("01-22-26", "01-22-26", "+", 750.00, "CLIENT PAYMENT ACH 9012", 2020.30),
]


def build_pdf(path, rows, starting_balance=1000.00, account_name="Sample Business Checking"):
    c = canvas.Canvas(path, pagesize=letter)
    width, height = letter

    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, height - 50, "SAMPLE BANK STATEMENT (SYNTHETIC DEMO DATA)")
    c.setFont("Helvetica", 10)
    c.drawString(50, height - 70, f"Account: {account_name}   |   Statement Period: Jan 2026")

    y = height - 110
    c.setFont("Helvetica-Bold", 9)
    c.drawString(50, y, "Posted Date")
    c.drawString(120, y, "Effective Date")
    c.drawString(210, y, "+/-")
    c.drawString(240, y, "Amount")
    c.drawString(300, y, "Transaction Description")
    c.drawString(500, y, "Ending Balance")

    c.setFont("Helvetica", 9)
    y -= 22
    bal = starting_balance

    for posted, eff, sign, amt, desc, printed_bal in rows:
        delta = -amt if sign == "-" else amt
        bal = round(bal + delta, 2)
        shown_bal = printed_bal if printed_bal is not None else bal

        c.drawString(50, y, posted)
        c.drawString(120, y, eff)
        c.drawString(210, y, sign)
        c.drawString(240, y, f"{amt:.2f}")
        c.drawString(300, y, desc)
        if printed_bal is not None:
            c.drawString(500, y, f"{printed_bal:.2f}")
        y -= 20

    c.save()
    print(f"Wrote {path}")


build_pdf(os.path.join(OUT_DIR, "sample_statement_1.pdf"), month1, starting_balance=1000.00)
build_pdf(os.path.join(OUT_DIR, "sample_statement_2.pdf"), month2, starting_balance=834.50)


def ledger_from_rows(rows):
    return pd.DataFrame([
        {
            "ref_id": f"LEDGER-{i:04d}",
            "date": posted,
            "amount": amt if sign == "-" else -amt,
            "description": desc[:80],
        }
        for i, (posted, eff, sign, amt, desc, _) in enumerate(rows)
    ])


ledger_from_rows(month1).to_csv(os.path.join(OUT_DIR, "sample_ledger.csv"), index=False)
print(f"Wrote {OUT_DIR}/sample_ledger.csv")