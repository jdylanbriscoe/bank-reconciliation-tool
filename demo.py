"""One-click synthetic month loader."""
from pathlib import Path
import shutil

SAMPLES = Path("sample_data")
def load_month(month, ledger_path="internal_ledger.csv"):
    if month not in (1, 2, 3):
        raise ValueError("Demo month must be 1, 2, or 3")
    shutil.copyfile(SAMPLES / "sample_ledger.csv", ledger_path) if month == 1 else None
    # Month 2/3 intentionally preserve the rolling ledger from the preceding month.
    return (SAMPLES / f"sample_statement_{month}.pdf").read_bytes()

def reset_demo(ledger_path="internal_ledger.csv"):
    Path(ledger_path).unlink(missing_ok=True)
    for name in ("exceptions.csv", "journal_entries.csv", "periods.csv", "audit_log.csv", "account_settings.json"):
        Path(name).unlink(missing_ok=True)
