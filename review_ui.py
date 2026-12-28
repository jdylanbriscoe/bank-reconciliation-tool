"""Streamlit widgets for Tab 1: opening balance, review queue, package download."""
import os
import pandas as pd
import streamlit as st
import exceptions as ex
from reconcile import (backup_ledger_file, classify_exceptions, filter_ledger_by_bank_dates,
                       load_bank_df, log_action, parse_date, reconcile)
from report import build_package, load_settings, save_settings

LEDGER = "internal_ledger.csv"


def opening_balance_input():
    s = load_settings()
    saved = s["opening_book_balance"]
    with st.expander(f"Account settings (opening balance: {'not set' if saved is None else f'${saved:,.2f}'})",
                     expanded=saved is None):
        account = st.text_input("Account name", s["account"])
        value = st.number_input("Opening book balance (before the first ledger entry)",
                                value=float(saved or 0), step=100.0, format="%.2f")
        if st.button("Save account settings"):
            save_settings({"account": account, "opening_book_balance": value})
            st.rerun()
    return float(saved or 0)


def refresh(res, ledger):
    """Save the ledger and re-run matching for the loaded statement."""
    bank = load_bank_df(res["bank_raw"])
    window = filter_ledger_by_bank_dates(ledger, bank)
    bank_m, ledger_m, ub, ul = reconcile(bank, window, date_tolerance_days=4)
    lookup = ledger_m.set_index("ref_id")
    for col in ["status", "cleared_date"]:
        if col not in ledger.columns:
            ledger[col] = ""
        ledger[col] = ledger["ref_id"].map(lookup[col]).fillna(ledger[col])
    ledger.to_csv(LEDGER, index=False)
    start = min(parse_date(d) for d in bank["posted_date"])
    res.update(ledger_df=ledger, ledger_filtered=window, bank_m=bank_m, ledger_m=ledger_m, ub=ub, ul=ul,
               classified=classify_exceptions(ub, ul, earliest_bank_date=start))


def render_review(res, opening):
    bank_raw, classified = res["bank_raw"], res["classified"]
    as_of = max(bank_raw["posted_date"], key=parse_date)
    st.markdown("### Exception Review Queue")

    for i, r in classified[classified["type"] == "NEEDS_CONFIRMATION"].iterrows():
        ledger = res["ledger_df"]
        options = r["candidates"].split(";")
        labels = {x: " | ".join(map(str, ledger.loc[ledger.ref_id == x, ["date", "amount", "description"]].iloc[0]))
                  for x in options}
        pick = st.selectbox(f"Which item cleared as {r['bank_date']} {r['bank_amount']:,.2f} {r['description']}?",
                            options, format_func=lambda x: f"{x}: {labels[x]}", index=None, key=f"pick{i}")
        if pick and st.button("Confirm match", key=f"confirm{i}"):
            log_action("CONFIRM_MATCH", f"{pick} cleared {r['bank_date']}")
            refresh(res, ex.confirm_match(ledger, pick, r["bank_date"]))
            st.rerun()

    queue = ex.build_queue(classified, as_of)
    if queue.empty:
        st.info("No open exceptions.")
    else:
        st.caption(f"Ages are as of the statement end date, {as_of}.")
        queue = st.data_editor(
            queue, hide_index=True, use_container_width=True, key=f"queue_{as_of}_{len(queue)}",
            column_order=["type", "txn_date", "age_bucket", "amount", "description", "disposition", "note"],
            column_config={"disposition": st.column_config.SelectboxColumn(options=ex.DISPOSITIONS, required=True)},
            disabled=["type", "txn_date", "age_bucket", "amount", "description"])
        queue["note"] = queue["note"].fillna("")
        problems = ex.validate(queue)
        for p in problems:
            st.warning(p)
        entries = ex.propose_entries(queue, st.session_state.rules_df)
        if len(entries):
            st.markdown("#### Proposed journal entries")
            entries = st.data_editor(entries, hide_index=True, use_container_width=True,
                                     column_order=["date", "memo", "debit_account", "credit_account", "amount"],
                                     disabled=["date", "memo", "amount"], key=f"je_{as_of}_{len(entries)}")
        approved = st.checkbox("I have reviewed these dispositions and entries", key=f"ok_{as_of}")
        if st.button("Save review and post approved entries", disabled=bool(problems) or not approved, type="primary"):
            ex.save_queue(queue)
            ledger = ex.clear_bank_errors(res["ledger_df"], queue)
            if len(entries):
                backup = backup_ledger_file(LEDGER)
                ledger = ex.post_to_ledger(ledger, queue)
                entries.to_csv("journal_entries.csv", mode="a", index=False,
                               header=not os.path.exists("journal_entries.csv"))
                log_action("APPEND_LEDGER", f"Posted {len(entries)} reviewed entries", backup_file=backup)
            refresh(res, ledger)
            st.rerun()

    st.markdown("### Reconciliation Package")
    c1, c2 = st.columns(2)
    preparer, reviewer = c1.text_input("Preparer"), c2.text_input("Reviewer")
    st.download_button(
        "Download reconciliation_package.xlsx",
        build_package(bank_raw, res["ledger_df"], res["classified"], ex.load_exceptions(), opening,
                      load_settings()["account"], preparer, reviewer),
        file_name="reconciliation_package.xlsx",
        help="Uses saved dispositions and notes.")
