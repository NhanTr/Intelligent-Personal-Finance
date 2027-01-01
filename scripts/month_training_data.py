"""Fixed account splits and daily spending data for training the month outlook."""
from datetime import date, timedelta
import json
from pathlib import Path

import numpy as np
import pandas as pd

from finance_ml.data.population import simulate_payments
from finance_ml.recurring import Payment
from prepare_bank_data import load_debits

REAL = {"train": (2, 3, 4, 5, 6, 7), "tune": (0, 1), "test": (8, 9)}
SIMULATED = {"train": {"seed": 20270101, "n_users": 300, "n_days": 260, "start": date(2025, 5, 1)},
             "tune": {"seed": 51207, "n_users": 200, "n_days": 260, "start": date(2025, 7, 1)},
             "test": {"seed": 90413, "n_users": 200, "n_days": 260, "start": date(2025, 9, 1)}}


def simulated_people(config: dict):
    daily, payments = simulate_payments(**config)
    for index, (user, frame) in enumerate(daily.groupby("user_id")):
        yield "simulated", user, index, frame.reset_index(drop=True), payments[user]


def real_people(last_digits: tuple[int, ...]):
    return daily_people(load_debits(last_digits))


def daily_people(debits: pd.DataFrame):
    for account, frame in debits.groupby("account_id"):
        start = frame["date"].iloc[0]
        at = (frame["date"] - start).dt.days.to_numpy()
        n, amount = int(at[-1]) + 1, frame["amount"].to_numpy()
        first = start.date()
        daily = pd.DataFrame({"date": [first + timedelta(days=i) for i in range(n)],
                              "total_expense_vnd": np.bincount(at, amount, n), "tx_count": np.bincount(at, None, n),
                              "essential_expense_vnd": np.bincount(at, amount * frame["essential"].to_numpy(), n)})
        yield "real", f"account_{account}", int(account), daily, [
            Payment(tid, first + timedelta(days=int(day)), float(value), category, purpose) for tid, day, value, category, purpose
            in zip(frame["transaction_id"], at, amount, frame["category"], frame["purpose"])]


def equal_domains(rows: pd.DataFrame, weight: np.ndarray) -> np.ndarray:
    """Real accounts and simulated people count the same in total, whatever their number."""
    total = pd.Series(weight).groupby(rows["domain"].to_numpy()).transform("sum").to_numpy()
    return weight / total * len(rows) / rows["domain"].nunique()


def write(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")
