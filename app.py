import io
import os
import tempfile
from datetime import datetime

import pandas as pd
import pdfplumber
import streamlit as st

from parse_statement import parse_page_lines, verify_running_balance
from reconcile import (
    append_to_master_ledger,
    classify_exceptions,
    filter_ledger_by_bank_dates,
    load_bank_df,
    reconcile,
)
from categorize_ledger import (
    DEFAULT_RULES_PATH,
    build_category_summary,
    categorize_transactions,
    load_or_create_rules,
    save_rules,
)

st.set_page_config(page_title="Bank Reconciliation & Ledger Tool", layout="wide")
st.title("Bank Statement Parser, Reconciliation & Ledger Analyzer")

MASTER_LEDGER_PATH = "internal_ledger.csv"

if "results" not in st.session_state:
    st.session_state.results = None
if "rules_df" not in st.session_state:
    st.session_state.rules_df = load_or_create_rules(DEFAULT_RULES_PATH)

tab_recon, tab_analyze = st.tabs(["1. Bank Reconciliation", "2. Ledger Analyzer"])

# ============================================================
# TAB 1: BANK RECONCILIATION
# ============================================================
with tab_recon:
    st.caption(
        "Upload a bank statement PDF (required) and optionally a master ledger CSV. "
        "After reconciliation, append new transactions to keep your master ledger growing month over month."
    )

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("1. Bank Statement PDF (required)")
        pdf_file = st.file_uploader("Upload bank statement PDF", type=["pdf"], key="recon_pdf")

    with col2:
        st.subheader("2. Master Ledger CSV")
        ledger_file = st.file_uploader(
            "Upload ledger CSV (or use existing internal_ledger.csv)",
            type=["csv"],
            key="recon_ledger",
        )
        use_local = st.checkbox(
            f"Use local '{MASTER_LEDGER_PATH}' if no upload", value=True, key="recon_use_local"
        )

    def parse_uploaded_pdf(uploaded_file) -> pd.DataFrame:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(uploaded_file.getvalue())
            tmp_path = tmp.name
        try:
            all_transactions = []
            with pdfplumber.open(tmp_path) as pdf:
                for page in pdf.pages:
                    lines = page.extract_text().split("\n")
                    all_transactions.extend(parse_page_lines(lines))
            return pd.DataFrame(all_transactions)
        finally:
            os.unlink(tmp_path)

    def get_ledger(ledger_file, use_local):
        if ledger_file is not None:
            return pd.read_csv(io.BytesIO(ledger_file.getvalue()))
        if use_local and os.path.exists(MASTER_LEDGER_PATH):
            return pd.read_csv(MASTER_LEDGER_PATH)
        return None

    if pdf_file:
        if st.button("Run Reconciliation", type="primary", key="btn_run_recon"):
            with st.spinner("Parsing bank statement PDF..."):
                bank_raw = parse_uploaded_pdf(pdf_file)

            with st.spinner("Verifying running balances..."):
                discrepancies = verify_running_balance(bank_raw)

            ledger_df = get_ledger(ledger_file, use_local)
            results = {
                "bank_raw": bank_raw,
                "discrepancies": discrepancies,
                "ledger_df": ledger_df,
                "ledger_filtered": None,
                "bank_m": None,
                "ledger_m": None,
                "ub": None,
                "ul": None,
                "classified": None,
            }

            if ledger_df is not None:
                bank = load_bank_df(bank_raw)
                ledger_filtered = filter_ledger_by_bank_dates(ledger_df, bank, buffer_days=5)
                bank_m, ledger_m, ub, ul = reconcile(
                    bank, ledger_filtered, date_tolerance_days=4
                )
                earliest_bank_date = (
                    min(
                        (datetime.strptime(d, "%m-%d-%y") for d in bank_raw["posted_date"]),
                        default=None,
                    )
                    if not bank_raw.empty
                    else None
                )
                classified = classify_exceptions(
                    ub, ul, earliest_bank_date=earliest_bank_date
                )

                results.update({
                    "ledger_filtered": ledger_filtered,
                    "bank_m": bank_m,
                    "ledger_m": ledger_m,
                    "ub": ub,
                    "ul": ul,
                    "classified": classified,
                })

            st.session_state.results = results

    res = st.session_state.results

    if res is not None:
        bank_raw = res["bank_raw"]
        discrepancies = res["discrepancies"]

        st.success(f"Parsed {len(bank_raw)} transactions from the statement.")

        if discrepancies:
            st.warning(f"Found {len(discrepancies)} balance discrepancies.")
            st.dataframe(pd.DataFrame(discrepancies), use_container_width=True)
        else:
            st.success("All printed balance anchors reconcile.")

        ledger_df = res["ledger_df"]

        if ledger_df is not None and res["classified"] is not None:
            ledger_filtered = res["ledger_filtered"]
            bank_m = res["bank_m"]
            ledger_m = res["ledger_m"]
            ub = res["ub"]
            ul = res["ul"]
            classified = res["classified"]

            st.info(
                f"Ledger rows in statement date window: {len(ledger_filtered)} / {len(ledger_df)} total"
            )

            st.markdown("### Reconciliation Summary")
            c1, c2 = st.columns(2)
            c1.metric(
                "Matched bank transactions",
                f"{bank_m['matched'].sum()} / {len(bank_m)}",
            )
            c2.metric(
                "Matched ledger entries",
                f"{ledger_m['matched'].sum()} / {len(ledger_filtered)}",
            )

            st.markdown("### Classified Exceptions")
            if classified.empty:
                st.info("No exceptions found. Everything reconciles.")
            else:
                st.dataframe(classified, use_container_width=True)

            with st.expander("Unmatched bank transactions"):
                st.dataframe(ub, use_container_width=True)
            with st.expander("Unmatched ledger entries"):
                st.dataframe(ul, use_container_width=True)

            # --- Append MISSING_IN_LEDGER ---
            if classified.empty or "type" not in classified.columns:
                missing_in_ledger = pd.DataFrame()
            else:
                missing_in_ledger = classified[classified["type"] == "MISSING_IN_LEDGER"]

            st.markdown("### Update Master Ledger")
            if missing_in_ledger.empty:
                st.info("No MISSING_IN_LEDGER items to append.")
            else:
                st.write(
                    f"{len(missing_in_ledger)} bank transactions are missing from the ledger."
                )
                if st.button(
                    "Append MISSING_IN_LEDGER items to master ledger",
                    key="btn_append_ledger",
                ):
                    updated = append_to_master_ledger(
                        ledger_df, load_bank_df(bank_raw), missing_in_ledger
                    )
                    updated.to_csv(MASTER_LEDGER_PATH, index=False)

                    st.session_state.results["ledger_df"] = updated
                    bank = load_bank_df(bank_raw)
                    ledger_filtered_new = filter_ledger_by_bank_dates(
                        updated, bank, buffer_days=5
                    )
                    bank_m_new, ledger_m_new, ub_new, ul_new = reconcile(
                        bank, ledger_filtered_new, date_tolerance_days=4
                    )
                    earliest_bank_date = (
                        min(
                            (datetime.strptime(d, "%m-%d-%y") for d in bank_raw["posted_date"]),
                            default=None,
                        )
                        if not bank_raw.empty
                        else None
                    )
                    classified_new = classify_exceptions(
                        ub_new, ul_new, earliest_bank_date=earliest_bank_date
                    )

                    st.session_state.results.update({
                        "ledger_filtered": ledger_filtered_new,
                        "bank_m": bank_m_new,
                        "ledger_m": ledger_m_new,
                        "ub": ub_new,
                        "ul": ul_new,
                        "classified": classified_new,
                    })

                    st.success(
                        f"Appended {len(missing_in_ledger)} entries. Saved updated ledger to {MASTER_LEDGER_PATH} "
                        f"({len(updated)} total rows). Re-running reconciliation..."
                    )
                    st.rerun()

            # --- Exception report download ---
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                ub.to_excel(writer, sheet_name="Unmatched_Bank", index=False)
                ul.to_excel(writer, sheet_name="Unmatched_Ledger", index=False)
                classified.to_excel(writer, sheet_name="Classified", index=False)
            output.seek(0)

            st.download_button(
                label="Download exception_report.xlsx",
                data=output,
                file_name="exception_report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="dl_exception_report",
            )
        else:
            st.info(
                "No ledger available — showing parsed transactions and balance verification only."
            )
            if st.button(
                "Create Master Ledger from this Statement", key="btn_create_ledger"
            ):
                bank = load_bank_df(bank_raw)
                new_ledger = pd.DataFrame({
                    "ref_id": [f"LEDGER-{i:04d}" for i in range(len(bank))],
                    "date": bank["posted_date"],
                    "amount": bank["bank_amount"],
                    "description": bank["description"].str[:80],
                })
                new_ledger.to_csv(MASTER_LEDGER_PATH, index=False)
                st.session_state.results["ledger_df"] = new_ledger
                st.session_state.results["ledger_filtered"] = new_ledger
                st.session_state.results["bank_m"] = bank.assign(matched=True)
                st.session_state.results["ledger_m"] = new_ledger.assign(matched=True)
                st.session_state.results["ub"] = bank.iloc[0:0]
                st.session_state.results["ul"] = new_ledger.iloc[0:0]
                st.session_state.results["classified"] = pd.DataFrame(
                    columns=[
                        "type",
                        "bank_date",
                        "bank_amount",
                        "ledger_ref",
                        "ledger_date",
                        "ledger_amount",
                        "diff",
                        "description",
                    ]
                )
                st.success(
                    f"Created '{MASTER_LEDGER_PATH}' with {len(new_ledger)} rows."
                )
                st.rerun()

            st.markdown("### Parsed Transactions")
            st.dataframe(bank_raw, use_container_width=True)

# ============================================================
# TAB 2: LEDGER ANALYZER & CATEGORIZER
# ============================================================
with tab_analyze:
    st.caption(
        "Analyze and categorize your master ledger (or any uploaded ledger CSV) using keyword rules. "
        "Add rules below, run classification, and export a categorized Excel workbook."
    )

    # Choose which ledger to analyze
    analyze_col1, analyze_col2 = st.columns(2)

    with analyze_col1:
        st.subheader("1. Ledger CSV to Analyze")
        analyze_ledger_file = st.file_uploader(
            "Upload ledger CSV (or use local internal_ledger.csv)",
            type=["csv"],
            key="analyze_ledger_upload",
        )
        analyze_use_local = st.checkbox(
            f"Use local '{MASTER_LEDGER_PATH}' if no upload",
            value=True,
            key="analyze_use_local",
        )

    with analyze_col2:
        st.subheader("2. Category Rules")
        # Show rules expander / editor
        with st.expander("View / Edit Category Rules", expanded=False):
            edited_rules = st.data_editor(
                st.session_state.rules_df,
                num_rows="dynamic",
                use_container_width=True,
                key="rules_editor",
            )
            col_save, col_reset = st.columns(2)
            with col_save:
                if st.button("Save Rules", key="btn_save_rules"):
                    st.session_state.rules_df = edited_rules
                    save_rules(edited_rules, DEFAULT_RULES_PATH)
                    st.success(f"Saved rules to {DEFAULT_RULES_PATH}.")
            with col_reset:
                if st.button("Reset to Default Starter Rules", key="btn_reset_rules"):
                    df_default = pd.DataFrame(DEFAULT_RULES)
                    st.session_state.rules_df = df_default
                    save_rules(df_default, DEFAULT_RULES_PATH)
                    st.success("Reset rules to default starter set.")
                    st.rerun()

    # Load ledger to analyze
    if analyze_ledger_file is not None:
        analyze_ledger = pd.read_csv(io.BytesIO(analyze_ledger_file.getvalue()))
    elif analyze_use_local and os.path.exists(MASTER_LEDGER_PATH):
        analyze_ledger = pd.read_csv(MASTER_LEDGER_PATH)
    else:
        analyze_ledger = None

    if analyze_ledger is not None:
        st.info(f"Loaded {len(analyze_ledger)} transactions for analysis.")

        if st.button("Run Categorization & Analysis", type="primary", key="btn_run_analyze"):
            categorized = categorize_transactions(analyze_ledger, st.session_state.rules_df)
            summary = build_category_summary(categorized)

            st.session_state["categorized_df"] = categorized
            st.session_state["summary_df"] = summary

        if "categorized_df" in st.session_state and st.session_state["categorized_df"] is not None:
            categorized = st.session_state["categorized_df"]
            summary = st.session_state["summary_df"]

            st.markdown("### Category Summary")
            st.dataframe(summary, use_container_width=True)

            c1, c2, c3 = st.columns(3)
            c1.metric("Total Transactions", len(categorized))
            c2.metric("Total Inflows", f"${categorized[categorized['amount'] > 0]['amount'].sum():,.2f}")
            c3.metric("Total Outflows", f"${categorized[categorized['amount'] < 0]['amount'].sum():,.2f}")

            st.markdown("### Categorized Transactions")
            st.dataframe(categorized, use_container_width=True)

            uncategorized = categorized[categorized["category"] == "UNCATEGORIZED"]
            if not uncategorized.empty:
                st.warning(f"{len(uncategorized)} transactions are UNCATEGORIZED — add keyword rules to classify them.")
                st.dataframe(uncategorized[["date", "amount", "description"]], use_container_width=True)

            # Excel Export
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                categorized.to_excel(writer, sheet_name="Categorized_Ledger", index=False)
                summary.to_excel(writer, sheet_name="Category_Summary", index=False)
                if not uncategorized.empty:
                    uncategorized.to_excel(writer, sheet_name="Uncategorized_Review", index=False)
                st.session_state.rules_df.to_excel(writer, sheet_name="Rules_Applied", index=False)
            output.seek(0)

            st.download_button(
                label="Download categorized_ledger.xlsx",
                data=output,
                file_name="categorized_ledger.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="dl_categorized",
            )
    else:
        st.info("Upload a ledger CSV or enable 'Use local internal_ledger.csv' to begin analysis.")