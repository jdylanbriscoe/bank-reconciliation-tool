# Bank Statement Parser & Reconciliation Tool

A Python + Streamlit tool that parses bank statement PDFs, verifies running-balance integrity, reconciles transactions against a growing master ledger, and outputs a classified Excel exception report.
![Streamlit UI Screenshot](screenshot.png)
## Features

- **PDF Parsing**: Extracts transactions from bank statement PDFs (handles multi-line descriptions and footer noise).
- **Running Balance Verification**: Validates cumulative arithmetic against printed balance anchors in the statement.
- **Master Ledger Workflow**: Filters the ledger to the statement date window, reconciles month-over-month, and appends verified `MISSING_IN_LEDGER` bank items with sequential `LEDGER-XXXX` IDs.
- **Exception Classification**:
  - `AMOUNT_MISMATCH` — same transaction, different amount
  - `MISSING_IN_LEDGER` — on the bank statement, not yet recorded in the internal ledger
  - `MISSING_IN_BANK` — in the ledger, not on the bank statement
  - `PRIOR_PERIOD_CUTOFF` — ledger item dated before the statement start date (timing overlap from prior month)
- **Streamlit UI**: Upload a PDF, optionally upload or reuse a local `internal_ledger.csv`, run reconciliation, append missing entries, and download `exception_report.xlsx`.

## Pipeline

```text
Bank PDF → parse transactions → verify running balance → filter master ledger to date window
         → reconcile → classify exceptions → append missing items → Excel report
```

## How to Run

```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

Open `http://localhost:8501`, upload a bank statement PDF, and optionally upload a master ledger CSV (or let it use the local `internal_ledger.csv`).

## Demo Data

Synthetic sample files live in `sample_data/`:

```bash
python generate_sample_data.py
```

Then upload `sample_data/sample_statement_1.pdf` with `sample_data/sample_ledger.csv` (or bootstrap a fresh ledger from Statement 1), then run `sample_statement_2.pdf` to test the month-over-month append flow.

## Limitations & Next Steps

- Parsing currently expects a text-based `MM-DD-YY` layout; scanned/image PDFs require OCR.
- Matching uses greedy date/amount pairing; ambiguous identical transactions could benefit from min-cost bipartite matching.
- Future improvements: support multiple bank layouts via coordinate-based parsing, SQLite persistence, and an audit log of appended entries.