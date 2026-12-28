"""One-page reconciliation package with live formulas, plus account settings."""
import io
import json
import os
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from reconcile import parse_date, rec_items

SETTINGS = "account_settings.json"


def load_settings(path=SETTINGS):
    if os.path.exists(path):
        with open(path) as f:
            settings = json.load(f)
        settings.setdefault("preparer", "")
        settings.setdefault("reviewer", "")
        return settings
    return {"account": "Sample Business Checking", "opening_book_balance": None, "preparer": "", "reviewer": ""}


def save_settings(settings, path=SETTINGS):
    with open(path, "w") as f:
        json.dump(settings, f, indent=2)


def build_package(bank_raw, ledger, classified, saved, opening, account, preparer="", reviewer="", journal_entries=None):
    ending, book, items = rec_items(bank_raw, ledger, classified, saved)
    dates = sorted(parse_date(d) for d in bank_raw["posted_date"])
    notes = dict(zip(saved["key"], zip(saved["disposition"], saved["note"])))
    wb = Workbook()
    ws, det = wb.active, wb.create_sheet("Ledger_Detail")
    ws.title = "Reconciliation"
    det.append(["Ref", "Date", "Description", "Amount"])
    for _, r in book.iterrows():
        det.append([r["ref_id"], r["date"], r["description"], float(r["amount"])])
        det.cell(det.max_row, 4).number_format = "#,##0.00"
    last = max(det.max_row, 2)

    bold, line = Font(bold=True), Border(bottom=Side(style="thin"))

    def put(row, col, value, fmt=None, strong=False):
        c = ws.cell(row, col, value)
        if fmt:
            c.number_format = fmt
        if strong:
            c.font = bold
        return c

    money = '#,##0.00;(#,##0.00);0.00'
    put(1, 1, "Bank Reconciliation", strong=True).font = Font(bold=True, size=14)
    put(2, 1, "Account"); put(2, 2, account)
    put(3, 1, "Period"); put(3, 2, f"{dates[0]:%m/%d/%Y} to {dates[-1]:%m/%d/%Y}")
    put(4, 1, "As of"); put(4, 2, dates[-1], "mm/dd/yyyy")

    first = 37
    end = first + max(len(items), 1) - 1
    rng = lambda col: f"${col}${first}:${col}${end}"
    total = lambda code: f'SUMIFS({rng("F")},{rng("G")},"{code}")'
    layout = [
        (6, "BANK SIDE", None), (7, "Statement ending balance", ending),
        (8, "Add: deposits in transit", "=" + total("DIT")),
        (9, "Less: outstanding checks/debits", "=-" + total("OC")),
        (10, "Bank errors", "=" + total("BANK_ADJ")),
        (11, "Adjusted bank balance", "=B7+B8-B9+B10"),
        (13, "BOOK SIDE", None), (14, "Opening book balance", float(opening)),
        (15, "Ledger activity through period end", f"=SUM(Ledger_Detail!D2:D{last})"),
        (16, "Add: unrecorded credits", "=" + total("UNREC_CR")),
        (17, "Less: unrecorded charges", "=-" + total("UNREC_CH")),
        (18, "Book errors", "=" + total("BOOK_ERR")),
        (19, "Adjusted book balance", "=B14+B15+B16-B17+B18"),
        (21, "Unexplained difference", "=ROUND(B11-B19,2)"),
        (22, "Result", '=IF(B21=0,"PASS","FAIL")'),
    ]
    for row, label, value in layout:
        strong = value is None or row in (11, 19, 21, 22)
        put(row, 1, label, strong=strong)
        if value is not None:
            put(row, 2, value, money, strong)

    for row, label, name in [(24, "Prepared by", preparer), (25, "Reviewed by", reviewer)]:
        put(row, 1, label); put(row, 2, name).border = line
        put(row, 3, "Signature"); put(row, 4, None).border = line
        put(row, 5, "Date"); put(row, 6, None).border = line

    put(27, 1, "AGE OF OPEN ITEMS", strong=True)
    put(28, 1, "Days"); put(28, 2, "Count"); put(28, 3, "Gross amount")
    for row, b in enumerate(["0-30", "31-60", "61-90", "90+"], 29):
        put(row, 1, b)
        put(row, 2, f'=COUNTIFS({rng("E")},"{b}")')
        put(row, 3, f'=SUMIFS({rng("F")},{rng("E")},"{b}",{rng("F")},">0")-SUMIFS({rng("F")},{rng("E")},"{b}",{rng("F")},"<0")', money)

    put(35, 1, "OPEN ITEMS AND EXCEPTIONS", strong=True)
    for col, h in enumerate(["Description", "Type", "Date", "Age", "Bucket", "Amount", "Code", "Disposition", "Note"], 1):
        put(36, col, h, strong=True).border = line
    for row, (_, r) in enumerate(items.iterrows(), first):
        disp, note = notes.get(r["key"], ("", ""))
        put(row, 1, r["description"]); put(row, 2, r["type"])
        put(row, 3, parse_date(r["txn_date"]), "mm/dd/yyyy")
        put(row, 4, f"=$B$4-C{row}", "0")
        put(row, 5, f'=IF(D{row}<=30,"0-30",IF(D{row}<=60,"31-60",IF(D{row}<=90,"61-90","90+")))')
        put(row, 6, r["amount"], money); put(row, 7, r["code"]); put(row, 8, disp); put(row, 9, note)
        for col in (1, 2, 8, 9):
            ws.cell(row, col).alignment = Alignment(wrap_text=True, vertical="top")

    for col, width in zip("ABCDEFGHI", [36, 22, 14, 14, 9, 14, 11, 18, 24]):
        ws.column_dimensions[col].width = width
    det.column_dimensions["C"].width = 50
    ws.print_area = f"A1:I{end}"
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = 1
    je = wb.create_sheet("Journal Entries")
    je.append(["JE Number", "Date", "Memo", "Debit Account", "Credit Account", "Amount", "Debit = Credit"])
    if journal_entries is not None and len(journal_entries):
        jdf = journal_entries.copy()
        for i, (_, jr) in enumerate(jdf.iterrows(), 1):
            je.append([jr.get("je_number", f"JE-{dates[-1]:%Y-%m}-{i:03d}"), jr.get("date", ""),
                       jr.get("memo", ""), jr.get("debit_account", ""), jr.get("credit_account", ""),
                       float(jr.get("amount", 0)), "YES"])
    exc = wb.create_sheet("Exceptions")
    exc.append(list(saved.columns))
    for row in saved.itertuples(index=False, name=None):
        exc.append(list(row))
    for sh in (je, exc):
        sh.freeze_panes = "A2"
        sh.auto_filter.ref = sh.dimensions
        for col in sh.columns:
            letter = col[0].column_letter
            sh.column_dimensions[letter].width = min(42, max(12, max(len(str(c.value or "")) for c in col) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
