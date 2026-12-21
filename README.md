# Bank Statement Parser, Reconciliation & Ledger Analyzer

A Python + Streamlit toolkit that parses bank statement PDFs, verifies running-balance integrity, reconciles transactions against a growing master ledger, and categorizes/analyzes ledger transactions with editable rules and Excel exports.

## Screenshots

### Bank Reconciliation Tab
![Reconciliation UI](screenshot.png)

### Ledger Analyzer Tab
![Ledger Analyzer UI](screenshot_analyzer.png)


## Features

- **PDF Parsing**: Extracts transactions from bank statement PDFs (handles multi-line descriptions and footer noise).
- **Running Balance Verification**: Validates cumulative arithmetic against printed balance anchors in the statement.
- **Master Ledger Workflow**: Filters the ledger to the statement date window, reconciles month-over-month, and appends verified `MISSING_IN_LEDGER` bank items with sequential `LEDGER-XXXX` IDs.
- **Exception Classification**: `AMOUNT_MISMATCH`, `MISSING_IN_LEDGER`, `MISSING_IN_BANK`, `PRIOR_PERIOD_CUTOFF`.
- **Ledger Analyzer & Categorizer**:
  - Rule-based transaction categorization using editable keyword rules (`category_rules.csv`).
  - Starter category set + ability to add/edit/reset rules in the Streamlit UI.
  - Category summary table with counts, total amounts, and inflow/outflow metrics.
  - Flags `UNCATEGORIZED` items for review.
- **Excel Exports**: Multi-sheet exception report and categorized ledger workbook (`categorized_ledger.xlsx`).

## Pipeline

```text
Bank PDF → parse transactions → verify running balance → filter master ledger to date window
         → reconcile → classify exceptions → append missing items → Excel report

Ledger Analysis: Ledger CSV → apply keyword rules → categorize → summarize
                 → flag uncategorized → categorized_ledger.xlsx
```

## How to Run

```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

Open `http://localhost:8501`. Use the **Bank Reconciliation** tab to parse statements and update the master ledger, and the **Ledger Analyzer** tab to categorize and analyze ledger transactions.

## Demo Data

Synthetic sample files live in `sample_data/`:

```bash
python generate_sample_data.py
```

Then upload `sample_data/sample_statement_1.pdf` with `sample_data/sample_ledger.csv` (or bootstrap a fresh ledger from Statement 1), then run `sample_statement_2.pdf` to test the month-over-month append flow.

## Limitations & Next Steps

- Parsing currently expects a text-based `MM-DD-YY` layout; scanned/image PDFs require OCR.
- Matching uses greedy date/amount pairing; ambiguous identical transactions could benefit from min-cost bipartite matching.
- Categorization uses deterministic keyword rules; future versions could add fuzzy/AI-assisted merchant normalization and manual overrides persisted to the ledger.
- Future improvements: support multiple bank layouts via coordinate-based parsing, SQLite persistence, and an audit log of appended entries.

