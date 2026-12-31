"""Download the public Berka / PKDD'99 bank data used to train and judge the forecast (F3 v3).

  uv run python scripts/prepare_bank_data.py

About one million anonymous transactions of 4,500 accounts at one Czech bank, 1993-1998.
Description: https://relational.fel.cvut.cz/dataset/Financial
The copy states no licence, so the raw file stays in data/raw/ (ignored by Git). The repository
keeps only the source, the checksum and aggregate results.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import urllib.request

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data/raw/berka"
COMMIT = "06f32ce72b1d"
URL = f"https://raw.githubusercontent.com/ldaniel/fgv-exploratory-data-analysis/{COMMIT}/data/trans.asc"
SHA256 = "111c70dc6626411d1d6547245c318b507e0c2892093f092d579468b71619bd3e"
# The bank's own codes for what a payment was for, mapped to the app's categories.
CATEGORY = {"SIPO": "housing", "POJISTNE": "health", "UVER": "other"}
ESSENTIAL_CODES = ("SIPO", "POJISTNE", "UVER")
FEES = ("SLUZBY", "SANKC. UROK")


def raw_file() -> Path:
    path = FOLDER / "trans.asc"
    if not path.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(URL, headers={"User-Agent": "generic-client"})
        with urllib.request.urlopen(request, timeout=120) as reply:
            content = reply.read()
        if hashlib.sha256(content).hexdigest() != SHA256:
            raise SystemExit("The downloaded file differs from the one this project used.")
        path.write_bytes(content)
    elif hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{path} differs from the file this project used. Delete it and run again.")
    return path


def load_debits(last_digits: tuple[int, ...]) -> pd.DataFrame:
    """Money going out, only for accounts whose number ends in one of these digits."""
    frame = pd.read_csv(raw_file(), sep=";", low_memory=False, usecols=[0, 1, 2, 3, 4, 5, 7],
                        dtype={"date": str, "k_symbol": str})
    frame = frame[(frame["type"] != "PRIJEM") & frame["account_id"].mod(10).isin(last_digits)]
    purpose = frame["k_symbol"].fillna("").str.strip()
    return pd.DataFrame({
        "account_id": frame["account_id"], "transaction_id": frame["trans_id"].astype(str),
        "date": pd.to_datetime("19" + frame["date"], format="%Y%m%d"), "amount": frame["amount"].astype(float),
        "purpose": purpose, "category": purpose.map(CATEGORY).fillna("other"),
        "essential": purpose.isin(ESSENTIAL_CODES), "fee": purpose.isin(FEES),
        # A transfer to another bank is a standing order in this bank: the true answer for "is it a bill?".
        "standing_order": frame["operation"].fillna("").str.strip() == "PREVOD NA UCET",
    }).sort_values(["account_id", "date", "transaction_id"], kind="mergesort").reset_index(drop=True)


if __name__ == "__main__":
    # Only the development accounts are described here; the final-test accounts stay unseen.
    debits = load_debits((0, 1, 2, 3, 4, 5, 6, 7))
    per_month = debits.groupby("account_id").size() / (
        debits.groupby("account_id")["date"].agg(lambda d: (d.max() - d.min()).days + 1) / 30.4)
    print(f"{len(debits):,} payments, {debits['account_id'].nunique():,} development accounts, "
          f"{debits['date'].min().date()} to {debits['date'].max().date()}")
    print("payments per account per month, quartiles:", np.round(per_month.quantile([.25, .5, .75]).to_numpy(), 1))
