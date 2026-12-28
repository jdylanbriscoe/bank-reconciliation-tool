# Bank Statement Parser, Reconciliation & Ledger Analyzer

A Python + Streamlit toolkit that parses bank statement PDFs, verifies running-balance integrity, reconciles transactions against a growing master ledger, classifies exceptions, tracks cleared status/audit logs, categorizes ledger activity, and supports deduction/tax-year exploration and batch statement processing.

## Screenshots

### Bank Reconciliation Tab
![Reconciliation UI](screenshot.png)

### Ledger Analyzer Tab
![Ledger Analyzer UI](screenshot_analyzer.png)

### Transaction & Deduction Explorer Tab
![Transaction & Deduction Explorer UI](screenshot_explorer.png)

### Batch PDF Reconciliation (direct mode)
![Batch PDF Reconciliation UI](screenshot_batch.png)

## Features

- **PDF Parsing**: Extracts transactions from bank statement PDFs (handles multi-line descriptions and footer noise).
- **Running Balance Verification**: Validates cumulative arithmetic against printed balance anchors in the statement.
- **Master Ledger Workflow**: Filters the ledger to the statement date window, reconciles month-over-month, and appends verified `MISSING_IN_LEDGER` bank items with sequential `LEDGER-XXXX` IDs.
- **Exception Classification**: `AMOUNT_MISMATCH`, `MISSING_IN_LEDGER`, `MISSING_IN_BANK`, `CARRIED_FORWARD_OUTSTANDING`, `NEEDS_CONFIRMATION`.
- **Proof of Reconciliation & Cleared Status**: Computes Beginning Balance + Cleared Credits − Cleared Debits vs. Printed Ending Balance, and tracks `CLEARED` / `UNRECONCILED` status per ledger entry.
- **Audit Log & Undo**: Backs up the ledger before mutations (`CREATE_LEDGER`, `APPEND_LEDGER`, `UNDO_APPEND`), logs actions to `audit_log.csv`, and provides one-click undo for the last append.
- **Exception Review Queue with Aging & Dispositions**:
  - Every unmatched item gets a disposition (`POST_TO_LEDGER`, `OUTSTANDING`, `INVESTIGATE`, `BANK_ERROR`), an age bucket (0–30, 31–60, 61–90, 90+ days as of statement end date), and a note.
  - Proposed journal entries (debit/credit accounts) generated before posting; bank errors require notes.
  - Late-clearing matches up to 180 days by check number or unique amount; ambiguous matches go to manual confirmation (`NEEDS_CONFIRMATION`).
  - Persisted to `exceptions.csv`.
- **Two-Sided Bank Reconciliation & Roll-Forward**:
  - Bank Side: Statement Ending + Deposits in Transit − Outstanding Checks ± Bank Errors = Adjusted Bank Balance.
  - Book Side: Opening Book Balance + Ledger Activity + Unrecorded Credits − Unrecorded Charges ± Book Errors = Adjusted Book Balance.
  - Unexplained Difference shown live; carry-forward keeps older `UNRECONCILED` items visible across months.
- **One-Page Reconciliation Package**:
  - Print-ready `reconciliation_package.xlsx` with live Excel formulas tracing totals, preparer/reviewer sign-off, and open items; persisted opening balance and account name via `account_settings.json`.
- **UI Themes**:
  - Built-in preset switcher (Soft Slate, Navy Financial, Sage Warm) plus a custom color theme builder in the top-right popover.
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
                 → classify exceptions → proof of reconciliation → review queue / append
                 → two-sided rec → audit log + undo → reconciliation_package.xlsx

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

Open `http://localhost:8501`. In the top-right corner, use the **Theme** button to switch between Soft Slate, Navy Financial, Sage Warm, or build a custom palette.

Use the four tabs:
1. **Bank Reconciliation**: Set Account name and **Opening Book Balance** (`$1,000.00` for demo data), upload a statement PDF and ledger CSV, run reconciliation, review dispositions in the **Exception Review Queue**, post approved entries, and download `reconciliation_package.xlsx` or `exception_report.xlsx`.
2. **Ledger Analyzer**: Edit category rules, run categorization, and view category summaries.
3. **Transaction & Deduction Explorer**: Filter by date/category/flow, uncheck personal items, set manual overrides/memos, run anomaly checks, compare budgets vs. actuals, and build the full close package.
4. **Batch PDF Reconciliation (direct mode)**: Upload multiple PDFs to process statements chronologically; this path does not use the interactive review queue.

## Controls

| Risk | Control | Test |
|---|---|---|
| Income incorrectly expensed | Rule flow drives revenue credit mapping; interest/dividends use Interest & Dividends Revenue | `tests/test_upgrades.py::test_journal_mapping` |
| Bank fee omitted from books | Fee/interest exceptions default to Post entry | Review queue default-disposition regression |
| Posting after close | Closed YYYY-MM period blocks posting until reopened with a logged reason | `tests/test_upgrades.py::test_period_close_lock` |
| Unbalanced or untraceable journal | JE register and workbook include debit/credit accounts and JE number | `tests/test_upgrades.py` |
| Incorrect month roll-forward | Persisted ledger and opening balance support sequential statements | `tests/test_rollforward.py` |

## Demo Data

Synthetic sample files live in `sample_data/`:

```bash
python generate_sample_data.py
python tests/test_rollforward.py
```

The test script verifies all three sample months:
- **Statement 1**: Adjusted balance `$1,234.50` (Check #1042 and the `$150` deposit remain outstanding)
- **Statement 2**: Adjusted balance `$1,920.30` (Check #1042 clears, `$150` deposit carries forward)
- **Statement 3**: Adjusted balance `$1,905.30` (`$150` deposit clears late, `$15` fee posted)

To test in the UI (Tab 1):
1. Save **Opening Book Balance** = `1000.00`.
2. Upload `sample_data/sample_statement_1.pdf` with `sample_data/sample_ledger.csv` → Run Reconciliation.
3. Remove the ledger upload (leave blank so it uses local `internal_ledger.csv`), upload `sample_statement_2.pdf` → set new items in the **Exception Review Queue** to `POST_TO_LEDGER` → Save and post.
4. Upload `sample_statement_3.pdf` → post the new `$15` fee → confirm `Unexplained Difference = $0.00`.

## Limitations & Next Steps

- Parsing currently expects a text-based `MM-DD-YY` layout; scanned/image PDFs require OCR.
- Matching uses greedy date/amount pairing; ambiguous identical transactions could benefit from min-cost bipartite matching.
- Categorization uses deterministic keyword rules; future versions could add fuzzy/AI-assisted merchant normalization and manual overrides persisted directly to the ledger.
- Batch tab uses direct reconciliation (optional auto-append) and does not route items through the interactive review queue.
- App currently handles one account at a time; multi-account internal transfer detection is a next step.
- Future improvements: support multiple bank layouts via coordinate-based parsing, SQLite persistence, and richer 1099/vendor grouping.
## Verification

```powershell
python -m pip install -r requirements.txt
python tests/test_rollforward.py
python tests/test_upgrades.py
python -m streamlit run app.py
```

Open `http://localhost:8501` and verify Tab 1 demo buttons, review queue, JE Register, close schedule, and the single `BankRec_<Account>_<YYYY-MM>.xlsx` export. `periods.csv.schema.md` documents the generated close-register schema.
