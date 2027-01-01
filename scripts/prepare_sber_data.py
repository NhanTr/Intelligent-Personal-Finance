"""Download the public Sber card payments that give the sample people their daily rhythm.

  uv run python scripts/prepare_sber_data.py

26 million anonymous payments of 30,000 private customers of one Russian bank, published for the
"age group prediction" competition of 2019: https://ods.ai/competitions/sberbank-sirius-lesson
The copy states no licence, so the raw file stays in data/raw/ (ignored by Git). The repository
keeps only the source, the checksum and aggregate results.

Days are published as numbers from 0 to 729. Day 0 is 1 January 2017: flower sales peak on days
44 and 409 (14 February), 66 and 431 (8 March), 329 and 693 (Russian Mother's Day, the last Sunday
of November), and days 0 and 365 are the quietest of all. `check_calendar` verifies this.
"""
from __future__ import annotations

from datetime import date, timedelta
import hashlib
from pathlib import Path
import shutil
import urllib.request

import pandas as pd

from finance_ml.schema import ESSENTIAL_CATEGORIES

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/sber_age/transactions_train.csv.gz"
REVISION = "6a863098f55a0827ded6646e6f225bfd1b580bff"
URL = f"https://huggingface.co/datasets/pytorch-lifestream/age-group-prediction/resolve/{REVISION}/transactions_train.csv.gz"
SHA256 = "8ba418ec153ea258d542e40e9e62edbee45602e2bcb841760a218814edb6b5c1"
FIRST_DAY = date(2017, 1, 1)
FLOWERS = 10
# Buying currency and trading move a person's own money, like an internal transfer in the app.
OWN_MONEY = frozenset({45, 147})
# The bank's spending groups (small_group_description.csv) mapped to the app's categories; the rest is "other".
GROUPS = {
    "food": (1, 11, 15, 18, 34, 47, 68, 106, 125, 131, 176),
    "transport": (2, 5, 12, 14, 20, 25, 55, 58, 63, 76, 78, 95, 121, 138, 141, 154, 164, 183, 196),
    "housing": (27, 50, 73, 113, 118, 122, 127, 134, 151, 156, 170, 174, 182),
    "utilities": (3, 64, 91, 163),
    "shopping": (6, 9, 16, 19, 22, 23, 24, 28, 36, 39, 43, 46, 48, 52, 57, 61, 66, 69, 80, 81, 98, 101,
                 112, 123, 129, 135, 143, 146, 150, 153, 166, 171, 180, 187),
    "entertainment": (8, 13, 31, 33, 37, 42, 54, 56, 59, 60, 65, 67, 72, 79, 82, 88, 97, 100, 103, 108, 109, 110,
                      111, 115, 117, 119, 120, 133, 155, 159, 165, 177, 179, 181, 185, 186, 189, 194),
    "health": (4, 7, 21, 40, 62, 102, 130, 136, 137, 144, 188, 191, 197, 201, 202),
    "education": (35, 86, 89, 96, 105, 169),
}
CATEGORY = {group: category for category, groups in GROUPS.items() for group in groups}


def checksum(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def raw_file() -> Path:
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        part = RAW.with_suffix(".part")
        request = urllib.request.Request(URL, headers={"User-Agent": "generic-client"})
        with urllib.request.urlopen(request, timeout=120) as reply, part.open("wb") as file:
            shutil.copyfileobj(reply, file)
        if checksum(part) != SHA256:
            raise SystemExit("The downloaded file differs from the one this project used.")
        part.replace(RAW)
    elif checksum(RAW) != SHA256:
        raise SystemExit(f"{RAW} differs from the file this project used. Delete it and run again.")
    return RAW


def group_name(group: int) -> str:
    """A wording of letters only: the bill rule ignores numbers, so "group 12" and "group 13" would look the same."""
    return "nhom " + "".join(chr(ord("a") + int(digit)) for digit in f"{group:03d}")


def read_payments(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"client_id": "int32", "trans_date": "int16", "small_group": "int16", "amount_rur": float})


def to_debits(frame: pd.DataFrame, buckets: tuple[int, ...]) -> pd.DataFrame:
    """Spending of the customers whose number ends in one of these two-digit buckets, in the shape of `load_debits`."""
    frame = frame[frame["client_id"].mod(100).isin(buckets) & ~frame["small_group"].isin(OWN_MONEY)]
    category = frame["small_group"].map(CATEGORY).fillna("other")
    return pd.DataFrame({
        "account_id": frame["client_id"], "transaction_id": frame.index.astype(str),
        "date": pd.Timestamp(FIRST_DAY) + pd.to_timedelta(frame["trans_date"], unit="D"), "amount": frame["amount_rur"],
        "purpose": frame["small_group"].map({group: group_name(group) for group in frame["small_group"].unique()}),
        "category": category, "essential": category.isin(ESSENTIAL_CATEGORIES),
    }).sort_values(["account_id", "date"], kind="mergesort").reset_index(drop=True)


def load_card_payments(buckets: tuple[int, ...]) -> pd.DataFrame:
    return to_debits(read_payments(raw_file()), buckets)


def check_calendar(frame: pd.DataFrame) -> dict[int, date]:
    """The busiest flower day of each year must be 8 March (the day before counts too)."""
    flowers = frame.loc[frame["small_group"] == FLOWERS, "trans_date"].value_counts()
    peaks = {}
    for start in (0, 365):
        day = int(flowers[(flowers.index >= start) & (flowers.index < start + 365)].idxmax())
        peaks[day] = FIRST_DAY + timedelta(days=day)
        if (peaks[day].month, peaks[day].day) not in ((3, 7), (3, 8)):
            raise SystemExit(f"Day {day} is the flower peak but would be {peaks[day]}; the calendar is wrong.")
    return peaks


if __name__ == "__main__":
    payments = read_payments(raw_file())
    print("busiest flower days:", check_calendar(payments))
    # Only the development customers are described here; the final-test customers stay unseen.
    debits = to_debits(payments, tuple(range(13)))
    per_month = debits.groupby("account_id").size() / (
        debits.groupby("account_id")["date"].agg(lambda d: (d.max() - d.min()).days + 1) / 30.4)
    print(f"{len(debits):,} payments, {debits['account_id'].nunique():,} development customers, "
          f"{debits['date'].min().date()} to {debits['date'].max().date()}")
    print("payments per customer per month, quartiles:", per_month.quantile([.25, .5, .75]).round(1).tolist())
    share = debits.groupby("category")["amount"].sum() / debits["amount"].sum() * 100
    print("share of spending (%):", share.round(1).sort_values(ascending=False).to_dict())
