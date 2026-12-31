"""Diverse simulated spenders for the personal forecast (F3 v2 and v3).

The eight v1 archetypes all pay rent on day 2 and spend very regularly. A model trained on
them alone would expect a rent payment from everybody. This generator randomizes the things
that differ between real people: scale, rent (or none), bill dates, activity and volatility.
It is still simulated data and never evidence of real-world accuracy.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

import numpy as np
import pandas as pd

from finance_ml.recurring import Payment
from finance_ml.schema import ESSENTIAL_CATEGORIES

CONTENT = {"housing": "tien nha", "utilities": "dien nuoc", "food": "an uong", "transport": "di lai",
           "shopping": "mua sam", "entertainment": "giai tri", "health": "thuoc"}
DAILY_COLUMNS = ["user_id", "date", "total_expense_vnd", "tx_count", "essential_expense_vnd"]


def simulate_payments(seed: int, n_users: int, n_days: int, start: date) -> tuple[pd.DataFrame, dict[str, list[Payment]]]:
    """Complete daily spending rows (zero-spend days included) and the single payments behind them."""
    if n_users < 1 or n_days < 42:
        raise ValueError("Need at least one user and 42 days")
    rows: list[dict[str, object]] = []
    payments: dict[str, list[Payment]] = {}
    for index, child in enumerate(np.random.SeedSequence(seed).spawn(n_users)):
        rng = np.random.default_rng(child)
        user_id = f"sim_{seed}_{index:03d}"
        own = payments[user_id] = []
        everyday = float(np.exp(rng.uniform(np.log(20_000), np.log(300_000))))
        active = float(rng.uniform(0.35, 0.95))
        noise = float(rng.uniform(0.2, 0.9))
        weekend = float(rng.uniform(0.8, 1.7))
        # Rent and utilities: absent for many users, on a personal day of the month.
        bills = []
        for probability, low, high, category in ((0.55, 10, 40, "housing"), (0.6, 1.5, 8, "utilities")):
            if rng.random() < probability:
                bills.append((int(rng.integers(1, 29)), everyday * float(rng.uniform(low, high)), category))
        extra_rate = float(rng.uniform(0.01, 0.12))
        extra_size = float(rng.uniform(2, 9))
        drift = float(rng.normal(0, 0.0012))
        for offset in range(n_days):
            day = start + timedelta(days=offset)
            amounts: list[tuple[float, str]] = []
            if rng.random() < active:
                factor = (weekend if day.weekday() >= 5 else 1.0) * float(np.exp(drift * offset))
                for _ in range(int(rng.integers(1, 4))):
                    category = str(rng.choice(["food", "transport", "shopping", "entertainment", "health"],
                                              p=[0.6, 0.17, 0.11, 0.08, 0.04]))
                    amounts.append((everyday / 2 * factor * float(rng.lognormal(0, noise)), category))
            if rng.random() < extra_rate:
                amounts.append((everyday * extra_size * float(rng.lognormal(0, 0.5)), "shopping"))
            last = calendar.monthrange(day.year, day.month)[1]
            for due, amount, category in bills:
                if day.day == min(due, last):
                    amounts.append((amount * float(rng.uniform(0.9, 1.1)), category))
            values = [(max(1_000.0, round(value, -3)), category) for value, category in amounts]
            own += [Payment(f"{offset:04d}-{i}", day, value, category, CONTENT[category])
                    for i, (value, category) in enumerate(values)]
            rows.append({"user_id": user_id, "date": day,
                         "total_expense_vnd": float(sum(v for v, _ in values)), "tx_count": len(values),
                         "essential_expense_vnd": float(sum(v for v, c in values if c in ESSENTIAL_CATEGORIES))})
    return pd.DataFrame(rows, columns=DAILY_COLUMNS), payments


def simulate_population(seed: int, n_users: int, n_days: int, start: date) -> pd.DataFrame:
    return simulate_payments(seed, n_users, n_days, start)[0]
