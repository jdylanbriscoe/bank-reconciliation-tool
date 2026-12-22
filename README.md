# Bank Statement Parser, Reconciliation & Ledger Analyzer

A Python + Streamlit toolkit that parses bank statement PDFs, verifies running-balance integrity, reconciles transactions against a growing master ledger, classifies exceptions, tracks cleared status/audit logs, categorizes ledger activity, and supports deduction/tax-year exploration and batch statement processing.

## Screenshots

### Bank Reconciliation Tab
![Reconciliation UI](screenshot.png)

### Ledger Analyzer Tab
![Ledger Analyzer UI](screenshot_analyzer.png)

### Transaction & Deduction Explorer Tab
![Transaction & Deduction Explorer UI](screenshot_explorer.png)

### Batch PDF Reconciliation Tab
![Batch PDF Reconciliation UI](screenshot_batch.png)

## Features

- **PDF Parsing**: Extracts transactions from bank statement PDFs (handles multi-line descriptions and footer noise).
- **Running Balance Verification**: Validates cumulative arithmetic against printed balance anchors in the statement.
- **Master Ledger Workflow**: Filters the ledger to the statement date window, reconciles month-over-month, and appends verified `MISSING_IN_LEDGER` bank items with sequential `LEDGER-XXXX` IDs.
- **Exception Classification**: `AMOUNT_MISMATCH`, `MISSING_IN_LEDGER`, `MISSING_IN_BANK`, `PRIOR_PERIOD_CUTOFF`.
- **Proof of Reconciliation & Cleared Status**: Computes Beginning Balance + Cleared Credits − Cleared Debits vs. Printed Ending Balance, and tracks `CLEARED` / `UNRECONCILED` status per ledger entry.
- **Audit Log & Undo**: Backs up the ledger before mutations (`CREATE_LEDGER`, `APPEND_LEDGER`, `UNDO_APPEND`), logs actions to `audit_log.csv`, and provides one-click undo for the last append.
- **Ledger Analyzer & Categorizer**:
  - Rule-based transaction categorization using editable keyword rules (`category_rules.csv`).
  - Starter generic category set + ability to add/edit/reset rules in the Streamlit UI.
  - Category summary table with counts, total amounts, and inflow/outflow metrics.
  - Flags `UNCATEGORIZED` items for review.
- **Transaction & Deduction Explorer**:
  - Multi-category and flow filtering, date-range/tax-year presets (`All Dates`, `This Year`, `Current Quarter`, `Last 90 Days`), and description search.
  - Interactive `Include?` toggles to exclude personal/non-deductible items from deduction totals.
  - Manual category overrides and business-purpose memos persisted to `manual_overrides.csv`.
  - Anomaly detection: `POTENTIAL_DUPLICATE`, `AMOUNT_OUTLIER`, `ROUND_DOLLAR_LARGE`.
  - Category-level Budget vs. Actual comparison (`budget.csv`) with variance and over-budget alerts.
- **Batch PDF Reconciliation**:
  - Upload multiple bank statement PDFs at once; statements are sorted chronologically by earliest transaction date.
  - Verifies running balances, reconciles in sequence, auto-appends missing entries, and logs batch audit history.
- **Excel Exports**:
  - Multi-sheet exception report (`exception_report.xlsx`) including `Audit_Log` and `Reconciliation_Proof`.
  - Categorized ledger workbook (`categorized_ledger.xlsx`).
  - Deduction explorer workbook (`deduction_explorer.xlsx`).
  - Batch reconciliation report (`batch_reconciliation_report.xlsx`).
  - Consolidated full close package (`close_package.xlsx`).

## Pipeline

```text
Reconciliation:  Bank PDF → parse → verify running balance → filter ledger → reconcile
                 → classify exceptions → proof of reconciliation → append missing items
                 → audit log + undo support → exception_report.xlsx

Ledger Analysis: Ledger CSV → apply keyword rules → summarize categories
                 → categorize → categorized_ledger.xlsx

Deduction & Tax: Categorized ledger → filter by date/category/flow → uncheck personal items
                 → manual overrides & memos → anomaly check → budget vs actual
                 → deduction_explorer.xlsx / close_package.xlsx

Batch Flow:      Multiple PDFs → sort chronologically → verify each statement
                 → reconcile & auto-append in sequence → batch_reconciliation_report.xlsx
```

## How to Run

```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

Open `http://localhost:8501` and use the four tabs:
1. **Bank Reconciliation**: Parse statements, verify balances, reconcile, append/undo, view audit log, and download exception reports.
2. **Ledger Analyzer**: Edit category rules, run categorization, and view category summaries.
3. **Transaction & Deduction Explorer**: Filter by date/category/flow, uncheck personal items, set manual overrides/memos, run anomaly checks, compare budgets vs. actuals, and build the full close package.
4. **Batch PDF Reconciliation**: Upload multiple PDFs to process statements chronologically in one run.

## Demo Data

Synthetic sample files live in `sample_data/`:

```bash
python generate_sample_data.py
```

Then upload `sample_data/sample_statement_1.pdf` and `sample_data/sample_statement_2.pdf` in the **Batch PDF Reconciliation** tab (or run them sequentially in Tab 1), then switch to Tabs 2 and 3 to test categorization, deduction exclusion, anomaly checks, and budget comparisons.

## Limitations & Next Steps

- Parsing currently expects a text-based `MM-DD-YY` layout; scanned/image PDFs require OCR.
- Matching uses greedy date/amount pairing; ambiguous identical transactions could benefit from min-cost bipartite matching.
- Categorization uses deterministic keyword rules; future versions could add fuzzy/AI-assisted merchant normalization and manual overrides persisted directly to the ledger.
- Future improvements: support multiple bank layouts via coordinate-based parsing, SQLite persistence, and richer 1099/vendor grouping.