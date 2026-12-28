"""Streamlit widgets for Tab 1: opening balance, review queue and close package."""
import os
import pandas as pd
import streamlit as st
import exceptions as ex
from reconcile import (backup_ledger_file, classify_exceptions, filter_ledger_by_bank_dates,
                       load_bank_df, log_action, parse_date, reconcile)
from report import build_package, load_settings, save_settings
from close import close_period, load_periods, reopen_period, is_period_closed

LEDGER = "internal_ledger.csv"


def opening_balance_input():
    s = load_settings()
    saved = s.get("opening_book_balance")
    with st.expander(f"Account settings (opening balance: {'not set' if saved is None else f'${saved:,.2f}'})",
                     expanded=saved is None):
        account = st.text_input("Account name", s.get("account", "Sample Business Checking"))
        value = st.number_input("Opening book balance (before the first ledger entry)",
                                value=float(saved or 0), step=100.0, format="%.2f")
        c1, c2 = st.columns(2)
        preparer = c1.text_input("Preparer", s.get("preparer", ""))
        reviewer = c2.text_input("Reviewer", s.get("reviewer", ""))
        if st.button("Save account settings"):
            save_settings({"account": account, "opening_book_balance": value,
                           "preparer": preparer, "reviewer": reviewer})
            st.rerun()
    return float(saved or 0)


def refresh(res, ledger):
    bank = load_bank_df(res["bank_raw"])
    window = filter_ledger_by_bank_dates(ledger, bank)
    bank_m, ledger_m, ub, ul = reconcile(bank, window, date_tolerance_days=4)
    lookup = ledger_m.set_index("ref_id")
    for col in ["status", "cleared_date"]:
        if col not in ledger.columns: ledger[col] = ""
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
        ledger = res["ledger_df"]; options = r["candidates"].split(";")
        pick = st.selectbox(f"Which item cleared as {r['bank_date']} {r['bank_amount']:,.2f} {r['description']}?",
                            options, key=f"pick{i}")
        if pick and st.button("Confirm match", key=f"confirm{i}"):
            log_action("CONFIRM_MATCH", f"{pick} cleared {r['bank_date']}")
            refresh(res, ex.confirm_match(ledger, pick, r["bank_date"])); st.rerun()
    queue = ex.build_queue(classified, as_of)
    if queue.empty:
        st.info("No open exceptions.")
    else:
        st.caption(f"Ages are as of statement end date {as_of}.")
        queue = st.data_editor(queue, hide_index=True, use_container_width=True,
            column_order=["type", "txn_date", "age_bucket", "amount", "description", "disposition", "note"],
            column_config={"disposition": st.column_config.SelectboxColumn(options=ex.DISPOSITIONS, required=True)},
            disabled=["type", "txn_date", "age_bucket", "amount", "description"], key=f"queue_{as_of}_{len(queue)}")
        queue["note"] = queue["note"].fillna("")
        problems = ex.validate(queue)
        for p in problems: st.warning(p)
        entries = ex.propose_entries(queue, st.session_state.rules_df)
        if len(entries):
            st.markdown("#### Proposed journal entries")
            entries = st.data_editor(entries, hide_index=True, use_container_width=True,
                column_order=["date", "memo", "debit_account", "credit_account", "amount"],
                disabled=["date", "memo", "amount"], key=f"je_{as_of}_{len(entries)}")
        approved = st.checkbox("I have reviewed these dispositions and entries", key=f"ok_{as_of}")
        if st.button("Save review and post approved entries", disabled=bool(problems) or not approved, type="primary"):
            if is_period_closed(as_of):
                st.error("This period is closed. Reopen it with a logged reason before posting.")
            else:
                ex.save_queue(queue)
                ledger = ex.clear_bank_errors(res["ledger_df"], queue)
                if len(entries):
                    backup = backup_ledger_file(LEDGER)
                    ledger = ex.post_to_ledger(ledger, queue)
                    entries = entries.copy()
                    _period = parse_date(as_of).strftime("%Y-%m")
                    _existing = pd.read_csv("journal_entries.csv") if os.path.exists("journal_entries.csv") else pd.DataFrame()
                    _prior = int(_existing.get("je_number", pd.Series(dtype=str)).astype(str).str.startswith(f"JE-{_period}-").sum())
                    entries["je_number"] = [f"JE-{_period}-{i:03d}" for i in range(_prior+1, _prior+len(entries)+1)]
                    entries.to_csv("journal_entries.csv", mode="a", index=False, header=not os.path.exists("journal_entries.csv"))
                    log_action("APPEND_LEDGER", f"Posted {len(entries)} reviewed entries", backup_file=backup)
                refresh(res, ledger); st.rerun()

    st.markdown("### Journal Entry Register")
    je_path = "journal_entries.csv"
    if os.path.exists(je_path):
        je = pd.read_csv(je_path)
        st.caption(f"To post: {int((queue.disposition == 'POST_TO_LEDGER').sum()) if len(queue) else 0} | Outstanding: {int((queue.disposition == 'OUTSTANDING').sum()) if len(queue) else 0} | Investigate: {int((queue.disposition == 'INVESTIGATE').sum()) if len(queue) else 0} | Over 60 days: {int((queue.age_days > 60).sum()) if len(queue) else 0}")
        st.dataframe(je, hide_index=True, use_container_width=True)
        selected = st.multiselect("Select journal entries", list(je.index), format_func=lambda x: f"{je.loc[x].get('je_number','JE')} — {je.loc[x].get('memo','')}")
        if st.button("Apply disposition to selected rows") and selected:
            st.info("Selected entries are already posted; use the exception queue to change an unposted disposition.")
    else:
        st.caption("No journal entries posted yet.")

    settings = load_settings()
    preparer, reviewer = settings.get("preparer", ""), settings.get("reviewer", "")
    st.markdown("### Reconciliation Package")
    je = pd.read_csv(je_path) if os.path.exists(je_path) else pd.DataFrame()
    period = parse_date(as_of)
    filename = f"BankRec_{''.join(c for c in settings.get('account','Account') if c.isalnum() or c in ' _-').strip().replace(' ','_')}_{period:%Y-%m}.xlsx"
    st.download_button("Download Reconciliation Package", build_package(bank_raw, res["ledger_df"], classified,
        ex.load_exceptions(), opening, settings.get("account", "Account"), preparer, reviewer, je),
        file_name=filename, mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.markdown("### Period Close")
    if st.button("Close Period"):
        close_period(as_of, res, opening, preparer, reviewer)
        st.success(f"Closed {period:%B %Y}.")
    periods = load_periods()
    if len(periods): st.dataframe(periods, hide_index=True, use_container_width=True)
    with st.expander("Reopen a closed period"):
        closed = periods[periods["status"] == "CLOSED"] if len(periods) else periods
        if len(closed):
            target = st.selectbox("Period to reopen", closed["period"].tolist())
            reason = st.text_input("Reason for reopening")
            if st.button("Reopen period") and reason.strip():
                reopen_period(target, reason); st.success("Period reopened."); st.rerun()
