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

# Synthetic Month 2 transactions (outstanding check #1042 clears here)
month2 = [
    ("01-16-26", "01-16-26", "-", 250.00, "CHECK 1042 OFFICE SUPPLIES", 1084.50),
    ("01-18-26", "01-18-26", "-", 64.20, "SOFTWARE SUBSCRIPTION RENEWAL", 1020.30),
    ("01-22-26", "01-22-26", "+", 750.00, "CLIENT PAYMENT ACH 9012", 1770.30),
]


month3 = [
    ("02-05-26", "02-05-26", "+", 150.00, "MOBILE DEPOSIT CLIENT PAYMENT", 1920.30),
    ("02-10-26", "02-10-26", "-", 15.00, "MONTHLY SERVICE FEE", 1905.30),
]


def build_pdf(path, rows, starting_balance=1000.00, account_name="Sample Business Checking", period="Jan 2026"):
    c = canvas.Canvas(path, pagesize=letter)
    width, height = letter

    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, height - 50, "SAMPLE BANK STATEMENT (SYNTHETIC DEMO DATA)")
    c.setFont("Helvetica", 10)
    c.drawString(50, height - 70, f"Account: {account_name}   |   Statement Period: {period}")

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
build_pdf(os.path.join(OUT_DIR, "sample_statement_2.pdf"), month2, starting_balance=1334.50)


build_pdf(os.path.join(OUT_DIR, "sample_statement_3.pdf"), month3, starting_balance=1770.30, period="Feb 2026")


def ledger_from_rows(rows):
    return pd.DataFrame([
        {
            "ref_id": f"LEDGER-{i:04d}",
            "date": posted,
            "amount": -amt if sign == "-" else amt,
            "description": desc[:80],
            "status": "CLEARED",
            "cleared_date": posted,
        }
        for i, (posted, eff, sign, amt, desc, _) in enumerate(rows)
    ])


ledger_m1 = ledger_from_rows(month1)

# Add 2 book items that have not yet cleared the bank statement
outstanding_items = pd.DataFrame([
    {
        "ref_id": f"LEDGER-{len(ledger_m1):04d}",
        "date": "01-09-26",
        "amount": -250.00,
        "description": "OUTSTANDING CHECK #1042 - OFFICE SUPPLIES",
        "status": "UNRECONCILED",
        "cleared_date": "",
    },
    {
        "ref_id": f"LEDGER-{len(ledger_m1) + 1:04d}",
        "date": "01-10-26",
        "amount": 150.00,
        "description": "DEPOSIT IN TRANSIT - CLIENT PAYMENT",
        "status": "UNRECONCILED",
        "cleared_date": "",
    },
])

ledger_m1 = pd.concat([ledger_m1, outstanding_items], ignore_index=True)
ledger_m1.to_csv(os.path.join(OUT_DIR, "sample_ledger.csv"), index=False)
print(f"Wrote {OUT_DIR}/sample_ledger.csv ({len(ledger_m1)} rows incl. 2 outstanding items)")
