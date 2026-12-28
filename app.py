import io
import os
import tempfile
from datetime import datetime, timedelta

import pandas as pd
import pdfplumber
import streamlit as st

from theme_switcher import THEME_PRESETS, inject_theme

from theme_switcher import render_theme_switcher
from parse_statement import parse_page_lines, verify_running_balance
from review_ui import render_review, opening_balance_input
from report import load_settings, save_settings
from demo import load_month, reset_demo
from exceptions import load_exceptions
from reconcile import (
    append_to_master_ledger,
    backup_ledger_file,
    build_reconciliation_proof,
    build_two_sided_reconciliation,
    can_undo_last_append,
    classify_exceptions,
    detect_anomalies,
    filter_ledger_by_bank_dates,
    init_audit_log,
    load_bank_df,
    log_action,
    reconcile,
    undo_last_append,
)
from categorize_ledger import (
    DEFAULT_RULES,
    DEFAULT_RULES_PATH,
    build_budget_vs_actual,
    build_category_summary,
    categorize_transactions,
    load_budget,
    load_or_create_rules,
    load_overrides,
    prepare_explorer_df,
    save_budget,
    save_overrides,
    save_rules,
    summarize_explorer_df,
)

st.set_page_config(page_title="Bank Reconciliation & Ledger Tool", layout="wide")
st.title("Bank Reconciliation")
render_theme_switcher()

# --- Initialize theme state BEFORE using it ---
if "theme_name" not in st.session_state:
    st.session_state["theme_name"] = "Navy Financial"



MASTER_LEDGER_PATH = "internal_ledger.csv"

with st.sidebar:
    st.header("Account Settings")
    _settings = load_settings()
    st.write(f"**Account:** {_settings.get('account') or 'Operating Checking'}")
    _ob = _settings.get("opening_book_balance")
    st.write(f"**Opening Book Balance:** {'Not set' if _ob is None else f'${_ob:,.2f}'}")
    st.caption("Edit account settings inside Tab 1 -> 'Account settings'.")
    st.divider()
    st.header("Local Files")
    ledger_exists = os.path.exists(MASTER_LEDGER_PATH)
    st.write(f"Master ledger: `{MASTER_LEDGER_PATH}`")
    st.write("Status: " + ("Found" if ledger_exists else "Not created yet"))
    if ledger_exists:
        try:
            _ldf = pd.read_csv(MASTER_LEDGER_PATH)
            st.caption(f"Rows: {len(_ldf)}")
        except Exception:
            pass


if "theme_name" not in st.session_state:
    st.session_state["theme_name"] = "Navy Financial"

if "results" not in st.session_state:
    st.session_state.results = None
if "rules_df" not in st.session_state:
    st.session_state.rules_df = load_or_create_rules(DEFAULT_RULES_PATH)

st.caption(
    "Bank convention: outflows (-) negative, inflows (+) positive. "
    "Opening Book Balance = balance before the first ledger entry."
)

res_top = st.session_state.get("results")
if res_top is not None and res_top.get("classified") is not None:
    _class = res_top["classified"]
    _open_cnt = 0 if _class.empty else len(_class)
    _proof = build_reconciliation_proof(
        res_top["bank_raw"], res_top["bank_m"]
    ) if res_top.get("bank_raw") is not None and res_top.get("bank_m") is not None else pd.DataFrame()
    _diff = float(_proof.iloc[-1]["amount"]) if not _proof.empty else 0.0
    _banner = "PASS (Diff $0.00)" if abs(_diff) < 0.01 else f"NEEDS REVIEW (Diff ${_diff:,.2f})"
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Reconciliation Status", _banner)
    s2.metric("Open Exceptions", _open_cnt)
    s3.metric("Statement Tx", len(res_top["bank_raw"]) if res_top.get("bank_raw") is not None else 0)
    s4.metric("Ledger Rows", len(res_top["ledger_df"]) if res_top.get("ledger_df") is not None else 0)

tab_recon, tab_analyze, tab_explorer, tab_batch = st.tabs(
    [
        "1. Bank Reconciliation",
        "2. Ledger Analyzer",
        "3. Transaction & Deduction Explorer",
        "4. Batch PDF Reconciliation",
    ]
)
# ============================================================
# TAB 1: BANK RECONCILIATION
# ============================================================
with tab_recon:
    demo_cols = st.columns(4)
    for _idx in (1, 2, 3):
        if demo_cols[_idx-1].button(f"Load Month {_idx}", key=f"demo_month_{_idx}"):
            st.session_state["demo_pdf_bytes"] = load_month(_idx)
            st.session_state["demo_month"] = _idx
            save_settings({**load_settings(), "opening_book_balance": 1000.0})
            st.session_state["demo_opening_balance"] = 1000.0
            st.rerun()
    if demo_cols[3].button("Reset Demo", key="demo_reset"):
        reset_demo()
        st.session_state.results = None
        st.session_state.pop("demo_pdf_bytes", None)
        st.rerun()

    with st.expander("Load statement / ledger files", expanded=st.session_state.results is None):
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

            opening_book_balance = opening_balance_input()
            if "demo_opening_balance" in st.session_state:
                opening_book_balance = float(st.session_state["demo_opening_balance"])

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

        if pdf_file or st.session_state.get("demo_pdf_bytes"):
            _run_demo = bool(st.session_state.get("demo_pdf_bytes"))
            if _run_demo or st.button("Run Reconciliation", type="primary", key="btn_run_recon"):
                with st.spinner("Parsing bank statement PDF..."):
                    bank_raw = parse_uploaded_pdf(io.BytesIO(st.session_state.pop("demo_pdf_bytes"))) if _run_demo else parse_uploaded_pdf(pdf_file)

                with st.spinner("Verifying running balances..."):
                    discrepancies = verify_running_balance(bank_raw)

                ledger_df = (pd.read_csv(MASTER_LEDGER_PATH) if _run_demo and os.path.exists(MASTER_LEDGER_PATH)
                             else get_ledger(None, True) if st.session_state.get("results") is not None and os.path.exists(MASTER_LEDGER_PATH)
                             else get_ledger(ledger_file, use_local))
                if ledger_df is not None and "status" not in ledger_df.columns:
                    ledger_df["status"] = "UNRECONCILED"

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

                    # Merge updated status/cleared_date back into full ledger and persist
                    for _c in ["status", "cleared_date"]:
                        if _c not in ledger_m.columns:
                            ledger_m[_c] = "" if _c == "cleared_date" else "UNRECONCILED"
                    cleared_lookup = ledger_m.set_index("ref_id")[["status", "cleared_date"]]
                    if "status" not in ledger_df.columns:
                        ledger_df["status"] = "UNRECONCILED"
                    if "cleared_date" not in ledger_df.columns:
                        ledger_df["cleared_date"] = ""

                    for col in ["status", "cleared_date"]:
                        ledger_df[col] = ledger_df.apply(
                            lambda r: cleared_lookup.at[r["ref_id"], col]
                            if r["ref_id"] in cleared_lookup.index and pd.notna(cleared_lookup.at[r["ref_id"], col])
                            else r[col],
                            axis=1,
                        )

                    ledger_df.to_csv(MASTER_LEDGER_PATH, index=False)

                    results.update({
                        "ledger_filtered": ledger_filtered,
                        "bank_m": bank_m,
                        "ledger_m": ledger_m,
                        "ub": ub,
                        "ul": ul,
                        "classified": classified,
                    })

                st.session_state.results = results
            st.rerun()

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

            proof_df = build_reconciliation_proof(bank_raw, bank_m)
            two_sided_df = build_two_sided_reconciliation(
                bank_raw,
                pd.read_csv(MASTER_LEDGER_PATH) if os.path.exists(MASTER_LEDGER_PATH) else ledger_df,
                classified,
                opening_book_balance=opening_book_balance,
                saved=load_exceptions(),
            )

            # --- Executive Summary Metrics (always visible) ---
            adj_bank = adj_book = unexplained = 0.0
            if not two_sided_df.empty:
                _ab = two_sided_df[two_sided_df["line"] == "= Adjusted Bank Balance"]
                _abk = two_sided_df[two_sided_df["line"] == "= Adjusted Book Balance"]
                _un = two_sided_df[two_sided_df["side"] == "Summary"]
                if not _ab.empty:
                    adj_bank = float(_ab["amount"].iloc[0])
                if not _abk.empty:
                    adj_book = float(_abk["amount"].iloc[0])
                if not _un.empty:
                    unexplained = float(_un["amount"].iloc[0])

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Matched Bank Tx", f"{bank_m['matched'].sum()} / {len(bank_m)}")
            m2.metric("Matched Ledger Entries", f"{ledger_m['matched'].sum()} / {len(ledger_filtered)}")
            m3.metric("Adjusted Bank / Book", f"${adj_bank:,.2f} / ${adj_book:,.2f}")
            m4.metric("Unexplained Diff", f"${unexplained:,.2f}")

            if abs(unexplained) < 0.01:
                st.success("Two-sided reconciliation ties out (Unexplained Difference = $0.00).")
            else:
                st.warning(f"Two-sided reconciliation has unexplained difference: ${unexplained:,.2f}")

            # --- Exception Review Queue (main action area near top) ---
            render_review(st.session_state.results, opening_book_balance)


            # --- Proof & Two-Sided Detail (collapsed by default) ---
            if not proof_df.empty:
                with st.expander("Proof of Reconciliation (statement arithmetic detail)", expanded=False):
                    st.dataframe(
                        proof_df.style.format({"amount": "${:,.2f}"}, na_rep="—"),
                        use_container_width=True,
                        hide_index=True,
                    )
                    diff_val = proof_df.iloc[-1]["amount"]
                    if abs(diff_val) < 0.01:
                        st.success("Proof of Reconciliation ties out (Difference = $0.00).")
                    else:
                        st.warning(f"Proof does not tie out: Difference = ${diff_val:,.2f}")

            if not two_sided_df.empty:
                with st.expander("Two-Sided Bank Reconciliation (Bank Side vs. Book Side detail)", expanded=False):
                    st.dataframe(
                        two_sided_df.style.format({"amount": "${:,.2f}"}, na_rep="—"),
                        use_container_width=True,
                        hide_index=True,
                    )



            with st.expander(f"Unmatched Bank / Ledger Details ({len(ub)} bank / {len(ul)} ledger)", expanded=False):
                st.markdown("**Unmatched bank transactions**")
                st.dataframe(ub, use_container_width=True, hide_index=True)
                st.markdown("**Unmatched ledger entries**")
                st.dataframe(ul, use_container_width=True, hide_index=True)

            if "status" in ledger_m.columns:
                cleared_count = (ledger_m["status"] == "CLEARED").sum()
                uncleared_count = (ledger_m["status"] == "UNRECONCILED").sum()
                st.caption(
                    f"Cleared status in window: {cleared_count} CLEARED / {uncleared_count} UNRECONCILED"
                )

            with st.expander("Anomaly & Duplicate Check", expanded=False):
                bank_anom_df = bank_m.rename(columns={"posted_date": "date"})
                anomalies = detect_anomalies(
                    bank_anom_df,
                    amount_col="amount",
                    date_col="date",
                    desc_col="description",
                    category_col=None,
                )
                if anomalies.empty:
                    st.success("No duplicate or outlier anomalies detected in this statement.")
                else:
                    st.warning(f"Found {len(anomalies)} potential anomaly/anomalies in the statement.")
                    st.dataframe(anomalies, use_container_width=True, hide_index=True)

            # --- Undo Last Append ---
            can_undo, _ = can_undo_last_append()
            if can_undo:
                if st.button("Undo Last Append", key="btn_undo_append"):
                    ok, msg = undo_last_append(MASTER_LEDGER_PATH)
                    if ok:
                        restored_ledger = pd.read_csv(MASTER_LEDGER_PATH)
                        st.session_state.results["ledger_df"] = restored_ledger
                        bank = load_bank_df(bank_raw)
                        ledger_filtered_u = filter_ledger_by_bank_dates(
                            restored_ledger, bank, buffer_days=5
                        )
                        bank_mu, ledger_mu, ub_u, ul_u = reconcile(
                            bank, ledger_filtered_u, date_tolerance_days=4
                        )
                        earliest_bank_date = (
                            min(
                                (datetime.strptime(d, "%m-%d-%y") for d in bank_raw["posted_date"]),
                                default=None,
                            )
                            if not bank_raw.empty
                            else None
                        )
                        classified_u = classify_exceptions(
                            ub_u, ul_u, earliest_bank_date=earliest_bank_date
                        )
                        st.session_state.results.update({
                            "ledger_filtered": ledger_filtered_u,
                            "bank_m": bank_mu,
                            "ledger_m": ledger_mu,
                            "ub": ub_u,
                            "ul": ul_u,
                            "classified": classified_u,
                        })
                        st.success(msg)
                        st.rerun()

            # --- Reconciliation Action Log ---
            with st.expander("Reconciliation Action Log", expanded=False):
                audit_df = init_audit_log()
                if not audit_df.empty:
                    st.dataframe(audit_df, use_container_width=True, hide_index=True)
                else:
                    st.caption("No actions logged yet.")

            # --- Exception report download ---
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                ub.to_excel(writer, sheet_name="Unmatched_Bank", index=False)
                ul.to_excel(writer, sheet_name="Unmatched_Ledger", index=False)
                classified.to_excel(writer, sheet_name="Classified", index=False)
                init_audit_log().to_excel(writer, sheet_name="Audit_Log", index=False)
                if not proof_df.empty:
                    proof_df.to_excel(writer, sheet_name="Reconciliation_Proof", index=False)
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
                    "status": "CLEARED",
                    "cleared_date": bank["posted_date"],
                })
                new_ledger.to_csv(MASTER_LEDGER_PATH, index=False)
                log_action(
                    "CREATE_LEDGER",
                    f"Created master ledger from statement with {len(new_ledger)} rows",
                )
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
            st.session_state["explorer_base_df"] = prepare_explorer_df(categorized)
            st.session_state["categorized_version"] = st.session_state.get("categorized_version", 0) + 1

        if "categorized_df" in st.session_state and st.session_state["categorized_df"] is not None:
            categorized = st.session_state["categorized_df"]
            summary = st.session_state["summary_df"]

            # --- Executive Summary Metrics ---
            total_in = categorized[categorized["amount"] > 0]["amount"].sum()
            total_out = categorized[categorized["amount"] < 0]["amount"].sum()
            uncat = categorized[categorized["category"] == "UNCATEGORIZED"]

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Total Transactions", len(categorized))
            m2.metric("Total Inflows (+)", f"${total_in:,.2f}")
            m3.metric("Total Outflows (-)", f"${total_out:,.2f}")
            m4.metric("Uncategorized", len(uncat))

            with st.expander(f"Category Summary ({len(summary)} categories)", expanded=False):
                st.dataframe(
                    summary.style.format({"total_amount": "${:,.2f}"}, na_rep="—"),
                    use_container_width=True,
                    hide_index=True,
                )

            if not uncat.empty:
                with st.expander(f"UNCATEGORIZED Review ({len(uncat)} items) - action needed", expanded=True):
                    st.warning("Add keyword rules above to classify these transactions.")
                    st.dataframe(
                        uncat[["date", "amount", "description"]],
                        use_container_width=True,
                        hide_index=True,
                    )

            with st.expander(f"Categorized Transactions ({len(categorized)} rows)", expanded=False):
                st.dataframe(
                    categorized.style.format({"amount": "${:,.2f}"}, na_rep="—"),
                    use_container_width=True,
                    hide_index=True,
                )

            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                categorized.to_excel(writer, sheet_name="Categorized_Ledger", index=False)
                summary.to_excel(writer, sheet_name="Category_Summary", index=False)
                if not uncat.empty:
                    uncat.to_excel(writer, sheet_name="Uncategorized_Review", index=False)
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
        st.info(
            "Upload a ledger CSV or enable 'Use local internal_ledger.csv' to begin analysis."
        )


# ============================================================
# TAB 3: TRANSACTION & DEDUCTION EXPLORER
# ============================================================
with tab_explorer:
    if st.button("Refresh Explorer Data", key="btn_refresh_explorer"):
        if os.path.exists(MASTER_LEDGER_PATH):
            latest_ledger = pd.read_csv(MASTER_LEDGER_PATH)
            fresh_cat = categorize_transactions(latest_ledger, st.session_state.rules_df)
            st.session_state["categorized_df"] = fresh_cat
            st.session_state["summary_df"] = build_category_summary(fresh_cat)
            st.session_state["explorer_base_df"] = prepare_explorer_df(
                fresh_cat, load_overrides()
            )
            st.session_state["explorer_rules_hash"] = st.session_state.rules_df.to_csv(index=False)
            st.success("Explorer data refreshed from latest internal_ledger.csv and overrides.")
            st.rerun()
        elif st.session_state.get("categorized_df") is not None:
            st.session_state["explorer_base_df"] = prepare_explorer_df(
                st.session_state["categorized_df"], load_overrides()
            )
            st.success("Explorer data refreshed.")
            st.rerun()
        else:
            st.warning("Run Categorization & Analysis in Tab 2 first, or create a master ledger in Tab 1.")

    st.caption(
        "Filter categorized transactions across multiple categories/flows, uncheck items that "
        "should not be included (e.g., personal charges), and export a clean deduction schedule."
    )

    # Reuse categorized data if already run in Tab 2; otherwise allow using local/uploaded ledger
    if "categorized_df" not in st.session_state or st.session_state["categorized_df"] is None:
        st.info(
            "Run 'Run Categorization & Analysis' in Tab 2 first, or load a categorized ledger below."
        )
        if os.path.exists(MASTER_LEDGER_PATH):
            if st.button("Categorize local internal_ledger.csv now", key="btn_tab3_categorize_local"):
                local_df = pd.read_csv(MASTER_LEDGER_PATH)
                cat_df = categorize_transactions(local_df, st.session_state.rules_df)
                st.session_state["categorized_df"] = cat_df
                st.session_state["summary_df"] = build_category_summary(cat_df)
                st.session_state["explorer_base_df"] = prepare_explorer_df(cat_df)
                st.rerun()
    else:
        # Rebuild explorer base if categorized_df changed (new run, new rules, or new ledger)
        current_cat_df = st.session_state.get("categorized_df")
        current_row_count = len(current_cat_df) if current_cat_df is not None else 0
        cached_row_count = (
            len(st.session_state["explorer_base_df"])
            if st.session_state.get("explorer_base_df") is not None
            else -1
        )

        if (
            st.session_state.get("explorer_base_df") is None
            or cached_row_count != current_row_count
            or st.session_state.get("explorer_rules_hash") != st.session_state.rules_df.to_csv(index=False)
        ):
            st.session_state["explorer_base_df"] = prepare_explorer_df(current_cat_df)
            st.session_state["explorer_rules_hash"] = st.session_state.rules_df.to_csv(index=False)

        base_df = st.session_state["explorer_base_df"]

        # Ensure manual_category / memo columns exist even if explorer_base_df came from older session state
        if "manual_category" not in base_df.columns:
            base_df = prepare_explorer_df(
                st.session_state["categorized_df"], load_overrides()
            )
            st.session_state["explorer_base_df"] = base_df

        st.markdown("### 0. Date Range / Tax Year Filter")

        base_dates_parsed = pd.to_datetime(base_df["date"], format="%m-%d-%y", errors="coerce").dt.date
        valid_dates = base_dates_parsed.dropna()
        min_date = valid_dates.min() if not valid_dates.empty else datetime.today().date()
        max_date = valid_dates.max() if not valid_dates.empty else datetime.today().date()

        # Initialize the widget's session state key directly (the widget uses this key)
        if "explorer_date_range" not in st.session_state:
            st.session_state["explorer_date_range"] = (min_date, max_date)

        preset_col1, preset_col2, preset_col3, preset_col4 = st.columns(4)

        with preset_col1:
            if st.button("All Dates", key="btn_date_all"):
                st.session_state["explorer_date_range"] = (min_date, max_date)
        with preset_col2:
            if st.button("This Year", key="btn_date_year"):
                today = datetime.today().date()
                st.session_state["explorer_date_range"] = (
                    datetime(today.year, 1, 1).date(),
                    datetime(today.year, 12, 31).date(),
                )
        with preset_col3:
            if st.button("Current Quarter", key="btn_date_q"):
                today = datetime.today().date()
                q_start_month = ((today.month - 1) // 3) * 3 + 1
                q_start = datetime(today.year, q_start_month, 1).date()
                q_end_month = q_start_month + 2
                if q_end_month == 12:
                    q_end = datetime(today.year, 12, 31).date()
                else:
                    q_end = (datetime(today.year, q_end_month + 1, 1) - timedelta(days=1)).date()
                st.session_state["explorer_date_range"] = (q_start, q_end)
        with preset_col4:
            if st.button("Last 90 Days", key="btn_date_90"):
                today = datetime.today().date()
                st.session_state["explorer_date_range"] = (today - timedelta(days=90), today)

        selected_date_range = st.date_input(
            "Date range",
            key="explorer_date_range",
        )

        if isinstance(selected_date_range, tuple) and len(selected_date_range) == 2:
            date_start, date_end = selected_date_range
        else:
            date_start, date_end = min_date, max_date

        st.markdown("### 1. Filter Categories & Flows")
        all_cats = sorted(base_df["category"].dropna().unique().tolist())
        all_flows = sorted(base_df["flow"].dropna().unique().tolist())

        f_col1, f_col2, f_col3 = st.columns([2, 1.5, 1.5])

        with f_col1:
            selected_categories = st.multiselect(
                "Select categories to inspect (leave empty for all)",
                options=all_cats,
                default=[],
                key="explorer_categories",
            )
        with f_col2:
            selected_flows = st.multiselect(
                "Filter by flow",
                options=all_flows,
                default=["Expense"],
                key="explorer_flows",
            )
        with f_col3:
            search_text = st.text_input(
                "Search description", value="", key="explorer_search"
            ).strip().upper()

        # Apply category/flow/search filter for display
        mask = pd.Series(True, index=base_df.index)
        # Date range filter
        mask &= (base_dates_parsed >= date_start) & (base_dates_parsed <= date_end)
        if selected_categories:
            mask &= base_df["category"].isin(selected_categories)
        if selected_flows:
            mask &= base_df["flow"].isin(selected_flows)
        if search_text:
            mask &= base_df["description"].astype(str).str.upper().str.contains(search_text, na=False)

        filtered_ids = base_df[mask]["tx_id"].tolist()

        st.markdown("### 2. Review & Uncheck Personal / Non-Deductible Items")
        st.caption(
            "Uncheck the 'include' box on any transaction that should be excluded from your total."
        )

        display_cols = [
            "include", "tx_id", "date", "final_category", "auto_category",
            "manual_category", "memo", "flow", "deduction_amount", "amount", "description"
        ]

        filtered_view = base_df[base_df["tx_id"].isin(filtered_ids)][display_cols].copy()

        edited_view = st.data_editor(
            filtered_view,
            column_config={
                "include": st.column_config.CheckboxColumn("Include?", default=True),
                "tx_id": st.column_config.TextColumn("ID", disabled=True),
                "date": st.column_config.TextColumn("Date", disabled=True),
                "final_category": st.column_config.TextColumn("Final Category", disabled=True),
                "auto_category": st.column_config.TextColumn("Rule Category", disabled=True),
                "manual_category": st.column_config.TextColumn("Override Category (editable)"),
                "memo": st.column_config.TextColumn("Memo / Business Purpose (editable)"),
                "flow": st.column_config.TextColumn("Flow", disabled=True),
                "deduction_amount": st.column_config.NumberColumn("Abs Amount", format="$%.2f", disabled=True),
                "amount": st.column_config.NumberColumn("Signed Amount", format="$%.2f", disabled=True),
                "description": st.column_config.TextColumn("Description", disabled=True),
            },
            hide_index=True,
            use_container_width=True,
            disabled=["tx_id", "date", "final_category", "auto_category", "flow", "deduction_amount", "amount", "description"],
            key="explorer_editor",
        )

        # Write back include flags + manual overrides/memos to base_df and disk
        updated_include = dict(zip(edited_view["tx_id"], edited_view["include"]))
        updated_manual = dict(zip(edited_view["tx_id"], edited_view["manual_category"].fillna("")))
        updated_memo = dict(zip(edited_view["tx_id"], edited_view["memo"].fillna("")))

        base_df["include"] = base_df["tx_id"].map(
            lambda tid: updated_include.get(tid, base_df.loc[base_df["tx_id"] == tid, "include"].iloc[0])
        )
        base_df["manual_category"] = base_df["tx_id"].map(
            lambda tid: updated_manual.get(tid, base_df.loc[base_df["tx_id"] == tid, "manual_category"].iloc[0])
        )
        base_df["memo"] = base_df["tx_id"].map(
            lambda tid: updated_memo.get(tid, base_df.loc[base_df["tx_id"] == tid, "memo"].iloc[0])
        )
        base_df["final_category"] = base_df.apply(
            lambda r: r["manual_category"].strip() if str(r["manual_category"]).strip() else r["auto_category"],
            axis=1,
        )

        # Persist overrides to manual_overrides.csv (keyed by tx_key)
        ov_df = pd.DataFrame({
            "tx_key": base_df["tx_key"],
            "manual_category": base_df["manual_category"].fillna(""),
            "memo": base_df["memo"].fillna(""),
        })
        save_overrides(ov_df)

        st.session_state["explorer_base_df"] = base_df

        # Build summary on the active filter (respecting category/flow/search + include flags)
        mask_all = pd.Series(True, index=base_df.index)
        mask_all &= (base_dates_parsed >= date_start) & (base_dates_parsed <= date_end)
        if selected_categories:
            mask_all &= base_df["category"].isin(selected_categories)
        if selected_flows:
            mask_all &= base_df["flow"].isin(selected_flows)
        if search_text:
            mask_all &= base_df["description"].astype(str).str.upper().str.contains(search_text, na=False)

        active_df = base_df[mask_all]

        included_df = active_df[active_df["include"] == True]
        excluded_df = active_df[active_df["include"] == False]

        total_deduction = float(included_df["deduction_amount"].sum())
        total_excluded = float(excluded_df["deduction_amount"].sum())

        st.markdown("### 3. Totals for Current Selection")
        m1, m2, m3 = st.columns(3)
        m1.metric("Included Transactions", f"{len(included_df)} / {len(active_df)}")
        m2.metric("Included Total (Abs)", f"${total_deduction:,.2f}")
        m3.metric("Excluded Total (Abs)", f"${total_excluded:,.2f}")

        # Category-level summary for the current filter
        summary_rows = []
        for cat, grp in active_df.groupby("final_category"):
            inc = grp[grp["include"] == True]
            exc = grp[grp["include"] == False]
            summary_rows.append({
                "category": cat,
                "included_count": len(inc),
                "excluded_count": len(exc),
                "included_total": round(float(inc["deduction_amount"].sum()), 2),
                "excluded_total": round(float(exc["deduction_amount"].sum()), 2),
            })
        cat_summary_df = pd.DataFrame(summary_rows).sort_values("included_total", ascending=False) if summary_rows else pd.DataFrame()

        # --- Budget vs Actual ---
        st.markdown("### Budget vs. Actual (Current Filter)")
        all_explorer_cats = sorted(base_df["final_category"].dropna().unique().tolist())
        budget_df = load_budget(all_explorer_cats)

        with st.expander("Set / Edit Category Budgets", expanded=False):
            edited_budget = st.data_editor(
                budget_df,
                column_config={
                    "category": st.column_config.TextColumn("Category", disabled=True),
                    "budget": st.column_config.NumberColumn("Budget ($)", format="$%.2f", min_value=0.0),
                },
                hide_index=True,
                use_container_width=True,
                key="budget_editor",
            )
            if st.button("Save Budgets", key="btn_save_budget"):
                save_budget(edited_budget)
                st.success("Budgets saved to budget.csv.")
                st.rerun()

        bva_df = build_budget_vs_actual(active_df, edited_budget)
        if bva_df.empty:
            st.info("No budget data available yet — set budgets in the expander above.")
        else:
            st.dataframe(
                bva_df.style.format(
                    {"budget": "${:,.2f}", "actual_included": "${:,.2f}", "variance": "${:,.2f}"},
                    na_rep="—",
                ),
                use_container_width=True,
                hide_index=True,
            )
            over_cats = bva_df[bva_df["status"] == "OVER BUDGET"]["category"].tolist()
            if over_cats:
                st.warning(f"Over budget in: {', '.join(over_cats)}")

        with st.expander("Anomaly Check (Current Filter)", expanded=False):
            anomalies_explorer = detect_anomalies(
                active_df,
                amount_col="deduction_amount",
                date_col="date",
                desc_col="description",
                category_col="category",
            )
            if anomalies_explorer.empty:
                st.success("No duplicate or outlier anomalies in the filtered set.")
            else:
                st.warning(
                    f"Found {len(anomalies_explorer)} potential anomaly/anomalies in the current selection."
                )
                st.dataframe(anomalies_explorer, use_container_width=True, hide_index=True)

        with st.expander("Summary by Category (Current Filter)", expanded=False):
            if not cat_summary_df.empty:
                st.dataframe(
                    cat_summary_df.style.format(
                        {"included_total": "${:,.2f}", "excluded_total": "${:,.2f}"}, na_rep="—"
                    ),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No transactions match the current filter.")

        # Export deduction workbook
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            included_df[display_cols].to_excel(writer, sheet_name="Included_Transactions", index=False)
            excluded_df[display_cols].to_excel(writer, sheet_name="Excluded_Transactions", index=False)
            if not cat_summary_df.empty:
                cat_summary_df.to_excel(writer, sheet_name="Category_Deduction_Summary", index=False)
        output.seek(0)

        st.download_button(
            label="Download deduction_explorer.xlsx",
            data=output,
            file_name="deduction_explorer.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="dl_deduction_explorer",
        )

        # --- One-Click Full Close Package ---
        st.markdown("### 4. One-Click Full Close Package")
        st.caption(
            "Combines reconciliation proof, classified exceptions, categorized ledger, "
            "included/excluded deductions, audit log, and applied rules into one workbook."
        )
        if st.button("Build Full Close Package (.xlsx)", key="btn_full_pkg"):
            pkg_buf = io.BytesIO()
            with pd.ExcelWriter(pkg_buf, engine="openpyxl") as writer:
                # 1. Reconciliation outputs (if available from Tab 1)
                res = st.session_state.get("results")
                if res is not None and res.get("classified") is not None:
                    classified_res = res["classified"]
                    classified_res.to_excel(writer, sheet_name="Classified_Exceptions", index=False)
                    if res.get("ub") is not None:
                        res["ub"].to_excel(writer, sheet_name="Unmatched_Bank", index=False)
                    if res.get("ul") is not None:
                        res["ul"].to_excel(writer, sheet_name="Unmatched_Ledger", index=False)
                    if res.get("bank_raw") is not None and res.get("bank_m") is not None:
                        proof_pkg = build_reconciliation_proof(res["bank_raw"], res["bank_m"])
                        if not proof_pkg.empty:
                            proof_pkg.to_excel(writer, sheet_name="Reconciliation_Proof", index=False)

                # 2. Categorized ledger
                cat_df = st.session_state.get("categorized_df")
                if cat_df is not None:
                    cat_df.to_excel(writer, sheet_name="Categorized_Ledger", index=False)

                # 3. Included / Excluded deductions (current Tab 3 filter)
                included_df[display_cols].to_excel(writer, sheet_name="Included_Deductions", index=False)
                excluded_df[display_cols].to_excel(writer, sheet_name="Excluded_Deductions", index=False)
                if not cat_summary_df.empty:
                    cat_summary_df.to_excel(writer, sheet_name="Category_Deduction_Summary", index=False)

                # 3b. Anomalies (Tab 3 current filter)
                if not anomalies_explorer.empty:
                    anomalies_explorer.to_excel(writer, sheet_name="Anomalies_Detected", index=False)

                # 3c. Budget vs Actual (current Tab 3 filter)
                if "bva_df" in locals() and not bva_df.empty:
                    bva_df.to_excel(writer, sheet_name="Budget_vs_Actual", index=False)

                # 4. Audit log
                init_audit_log().to_excel(writer, sheet_name="Audit_Log", index=False)

                # 5. Applied rules
                st.session_state.rules_df.to_excel(writer, sheet_name="Rules_Applied", index=False)

            pkg_buf.seek(0)
            st.download_button(
                label="Download close_package.xlsx",
                data=pkg_buf,
                file_name="close_package.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="dl_close_package",
            )

# ============================================================
# TAB 4: BATCH PDF RECONCILIATION
# ============================================================
with tab_batch:
    st.caption(
        "Upload multiple bank statement PDFs at once. Statements are sorted chronologically, "
        "verified for running-balance integrity, reconciled against the master ledger, and new "
        "items are appended in sequence with full audit logging."
    )

    batch_pdfs = st.file_uploader(
        "Upload multiple bank statement PDFs",
        type=["pdf"],
        accept_multiple_files=True,
        key="batch_pdf_uploader",
    )

    bcol1, bcol2 = st.columns(2)
    with bcol1:
        auto_append = st.checkbox(
            "Automatically append MISSING_IN_LEDGER items (skips review)",
            value=False,
            key="batch_auto_append",
        )
    with bcol2:
        reset_ledger_first = st.checkbox(
            "Reset ledger and bootstrap from first PDF",
            value=False,
            key="batch_reset_ledger",
        )

    if batch_pdfs:
        if st.button("Run Batch Reconciliation", type="primary", key="btn_run_batch"):
            # 1. Parse and sort PDFs by earliest posted_date
            parsed_statements = []
            with st.spinner(f"Parsing {len(batch_pdfs)} PDF(s)..."):
                for uploaded_pdf in batch_pdfs:
                    df_pdf = parse_uploaded_pdf(uploaded_pdf)
                    if df_pdf.empty:
                        st.warning(f"{uploaded_pdf.name}: no transactions parsed — skipping.")
                        continue
                    earliest_dt = min(
                        (datetime.strptime(d, "%m-%d-%y") for d in df_pdf["posted_date"]),
                        default=None,
                    )
                    parsed_statements.append({
                        "name": uploaded_pdf.name,
                        "earliest_date": earliest_dt,
                        "df": df_pdf,
                    })

            if not parsed_statements:
                st.error("No valid transactions found in any uploaded PDF.")
            else:
                parsed_statements.sort(key=lambda x: x["earliest_date"])

                # 2. Load existing master ledger (or create if missing)
                if os.path.exists(MASTER_LEDGER_PATH) and not reset_ledger_first:
                    working_ledger = pd.read_csv(MASTER_LEDGER_PATH)
                    if "status" not in working_ledger.columns:
                        working_ledger["status"] = "UNRECONCILED"
                else:
                    working_ledger = None

                # Backup original ledger before batch run if it exists
                if os.path.exists(MASTER_LEDGER_PATH):
                    batch_backup = backup_ledger_file(MASTER_LEDGER_PATH)

                batch_summaries = []
                ledger_history_snapshots = []

                for stmt in parsed_statements:
                    stmt_name = stmt["name"]
                    bank_raw = stmt["df"]

                    # Verify running balance
                    discrepancies = verify_running_balance(bank_raw)

                    # If no ledger yet, bootstrap from this first chronological PDF
                    if working_ledger is None:
                        bank = load_bank_df(bank_raw)
                        working_ledger = pd.DataFrame({
                            "ref_id": [f"LEDGER-{i:04d}" for i in range(len(bank))],
                            "date": bank["posted_date"],
                            "amount": bank["bank_amount"],
                            "description": bank["description"].str[:80],
                            "status": "CLEARED",
                            "cleared_date": bank["posted_date"],
                        })
                        working_ledger.to_csv(MASTER_LEDGER_PATH, index=False)
                        log_action(
                            "CREATE_LEDGER_BATCH",
                            f"Bootstrapped master ledger from {stmt_name} ({len(working_ledger)} rows)",
                        )
                        batch_summaries.append({
                            "statement": stmt_name,
                            "earliest_date": stmt["earliest_date"].strftime("%m-%d-%y"),
                            "parsed_tx": len(bank_raw),
                            "balance_discrepancies": len(discrepancies),
                            "matched_bank": len(bank),
                            "missing_in_ledger": 0,
                            "appended": 0,
                            "ledger_rows_after": len(working_ledger),
                        })
                        ledger_history_snapshots.append(working_ledger.copy())
                        continue

                    # Reconcile this statement against working_ledger
                    bank = load_bank_df(bank_raw)
                    ledger_filtered = filter_ledger_by_bank_dates(
                        working_ledger, bank, buffer_days=5
                    )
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
                    # Persist cleared status, even when nothing gets appended
                    lookup = ledger_m.set_index("ref_id")
                    for col in ["status", "cleared_date"]:
                        if col not in working_ledger.columns:
                            working_ledger[col] = ""
                        working_ledger[col] = (
                            working_ledger["ref_id"].map(lookup[col])
                            .fillna(working_ledger[col])
                        )
                    working_ledger.to_csv(MASTER_LEDGER_PATH, index=False)
                    missing_in_ledger = (
                        classified[classified["type"] == "MISSING_IN_LEDGER"]
                        if not classified.empty and "type" in classified.columns
                        else pd.DataFrame()
                    )

                    appended_count = 0
                    if auto_append and not missing_in_ledger.empty:
                        bkp = backup_ledger_file(MASTER_LEDGER_PATH)
                        working_ledger = append_to_master_ledger(
                            working_ledger, bank, missing_in_ledger
                        )
                        working_ledger.to_csv(MASTER_LEDGER_PATH, index=False)
                        log_action(
                            "APPEND_LEDGER_BATCH",
                            f"{stmt_name}: appended {len(missing_in_ledger)} rows",
                            backup_file=bkp,
                        )
                        appended_count = len(missing_in_ledger)

                    batch_summaries.append({
                        "statement": stmt_name,
                        "earliest_date": stmt["earliest_date"].strftime("%m-%d-%y"),
                        "parsed_tx": len(bank_raw),
                        "balance_discrepancies": len(discrepancies),
                        "matched_bank": int(bank_m["matched"].sum()),
                        "missing_in_ledger": len(missing_in_ledger),
                        "appended": appended_count,
                        "ledger_rows_after": len(working_ledger),
                    })
                    ledger_history_snapshots.append(working_ledger.copy())

                # 3. Executive Batch Summary
                total_parsed = sum(s["parsed_tx"] for s in batch_summaries)
                total_missing = sum(s["missing_in_ledger"] for s in batch_summaries)
                total_appended = sum(s["appended"] for s in batch_summaries)
                total_disc = sum(s["balance_discrepancies"] for s in batch_summaries)

                st.success(
                    f"Batch complete: processed {len(batch_summaries)} statement(s). "
                    f"Final ledger has {len(working_ledger)} rows."
                )

                b1, b2, b3, b4 = st.columns(4)
                b1.metric("Statements Processed", len(batch_summaries))
                b2.metric("Total Tx Parsed", total_parsed)
                b3.metric("Missing / Appended", f"{total_missing} / {total_appended}")
                b4.metric("Balance Warnings", total_disc)

                batch_summary_df = pd.DataFrame(batch_summaries)

                with st.expander(f"Batch Summary Table ({len(batch_summaries)} statements)", expanded=False):
                    st.dataframe(
                        batch_summary_df.style.format(
                            {"parsed_tx": "{:,}", "missing_in_ledger": "{:,}", "appended": "{:,}"}
                        ),
                        use_container_width=True,
                        hide_index=True,
                    )

                # 4. Refresh session state so other tabs see the updated ledger
                st.session_state["batch_last_ledger"] = working_ledger
                if "categorized_df" in st.session_state:
                    fresh_cat = categorize_transactions(working_ledger, st.session_state.rules_df)
                    st.session_state["categorized_df"] = fresh_cat
                    st.session_state["summary_df"] = build_category_summary(fresh_cat)
                    st.session_state["explorer_base_df"] = prepare_explorer_df(fresh_cat)

                # 5. Download consolidated batch report
                pkg_buf = io.BytesIO()
                with pd.ExcelWriter(pkg_buf, engine="openpyxl") as writer:
                    batch_summary_df.to_excel(writer, sheet_name="Batch_Summary", index=False)
                    working_ledger.to_excel(writer, sheet_name="Final_Master_Ledger", index=False)
                    init_audit_log().to_excel(writer, sheet_name="Audit_Log", index=False)
                    if not classified.empty:
                        classified.to_excel(writer, sheet_name="Last_Statement_Exceptions", index=False)

                pkg_buf.seek(0)
                st.download_button(
                    label="Download batch_reconciliation_report.xlsx",
                    data=pkg_buf,
                    file_name="batch_reconciliation_report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dl_batch_report",
                )