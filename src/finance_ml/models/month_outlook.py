"""Where this month is heading: the range of its total and the chance of going over budget (F3).

Every amount is divided by this person's own usual month, so the model learns patterns instead of
VND levels. It predicts eleven points of what will still be spent after today. The chance of going
over budget is read from that single range: the budget is never an input of the model, and a dearer
purchase can never look safer than a cheaper one.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import ThreadpoolController

from finance_ml.recurring import Bill, Decision, Payment, bills_due, find_bills

ROOT = Path(__file__).resolve().parents[3]
BILL_HISTORY_DAYS = 190
DEFAULT_POINTER = ROOT / "artifacts/month_outlook/active.json"
MAX_MONTHS = 3
LEVELS = (0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95)
LOW, MIDDLE, HIGH = LEVELS.index(0.10), LEVELS.index(0.50), LEVELS.index(0.90)
FEATURES = (
    "months_used", "day", "days_left", "spent", "last_week", "bills_left", "everyday_left", "everyday_now",
    "same_days", "same_days_low", "same_days_high", "month_spread", "payments_per_week", "quiet_days",
)


@dataclass(frozen=True)
class MonthSoFar:
    """What is known on one evening, in VND, and the same facts as shares of the usual month."""

    usual: float  # Average total of the finished months that were used.
    spent: float
    spent_by_now: float  # Usually spent by this day of the month.
    bills: list[tuple[Bill, date]]  # Monthly bills still expected before the month ends.
    features: dict[str, float]


def warning_level(chance: float, warn_at: float, warned_before: bool) -> str:
    """The wording for a chance. A warning is withdrawn only once the chance has clearly dropped.

    Without this, a warning blinks on and off with every purchase. It never changes the day of the
    first warning.
    """
    if chance >= warn_at:
        return "likely"
    if chance <= 1 - warn_at:
        return "unlikely"
    return "watch" if warned_before else "unsure"


def month_length(day: date) -> int:
    return calendar.monthrange(day.year, day.month)[1]


def bills_known(payments: Iterable[Payment], start: date, today: date, decisions: Iterable[Decision] = ()) -> list[Bill]:
    """Bills that could be found on that evening, within the days this person tracked."""
    first = max(start, today - timedelta(days=BILL_HISTORY_DAYS))
    return find_bills((p for p in payments if first <= p.day <= today), decisions)


def month_so_far(payments: Iterable[Payment], bills: list[Bill], months: list[date], today: date) -> MonthSoFar | None:
    """`months` are the first days of up to three finished months in a row, oldest first.

    Returns None when those months hold no spending, because there is nothing to compare with.
    """
    first, length = today.replace(day=1), month_length(today)
    months = months[-MAX_MONTHS:]
    spend = {month: np.zeros(31) for month in (*months, first)}
    counts = {month: np.zeros(31) for month in (*months, first)}
    everyday = dict.fromkeys(spend, 0.0)
    billed = {p.transaction_id for bill in bills if bill.recognized for p in bill.payments}
    for payment in payments:
        month = payment.day.replace(day=1)
        if month in spend and payment.day <= today:
            spend[month][payment.day.day - 1] += payment.amount
            counts[month][payment.day.day - 1] += 1
            everyday[month] += payment.amount * (payment.transaction_id not in billed)
    totals = np.array([spend[month].sum() for month in months])
    usual = float(totals.mean()) if len(totals) else 0.0
    if usual <= 0:
        return None
    t, left, past_days = today.day, length - today.day, (first - months[0]).days
    spent, later = float(spend[first].sum()), np.array([spend[month][t:].sum() for month in months])
    due = bills_due(bills, today, left) if left else []
    return MonthSoFar(usual, spent, float(usual - later.mean()), due, {
        "months_used": float(len(months)), "day": float(t), "days_left": float(left), "spent": spent / usual,
        "last_week": float(spend[first][max(0, t - 7):t].sum()) / usual,
        "bills_left": sum(bill.last.amount for bill, _ in due) / usual,
        "everyday_left": sum(everyday[month] for month in months) / past_days * left / usual,
        "everyday_now": everyday[first] / t * left / usual,
        "same_days": float(later.mean()) / usual, "same_days_low": float(later.min()) / usual,
        "same_days_high": float(later.max()) / usual, "month_spread": float(totals.std()) / usual,
        "payments_per_week": float(sum(counts[month].sum() for month in months)) / past_days * 7,
        "quiet_days": 1 - float(sum((counts[month] > 0).sum() for month in months)) / past_days,
    })


def to_share(ratio: np.ndarray) -> np.ndarray:
    """A ratio from 0 to infinity as a share from 0 to 1, so a few large amounts cannot dominate."""
    return ratio / (1 + ratio)


def from_share(share: np.ndarray) -> np.ndarray:
    share = np.clip(share, 0.0, 0.98)
    return share / (1 - share)


class MonthForecaster:
    def __init__(self, bundle: dict):
        self.bundle, self.version = bundle, bundle["version"]
        self.warn_at = bundle["warn_at"]
        # A model that failed its final test may still give the total, but never a chance.
        self.gives_chance = bool(bundle.get("gives_chance", True))
        self._threads = ThreadpoolController()

    def rest(self, features: pd.DataFrame) -> np.ndarray:
        """Points of the spending after today, as shares of the usual month: one row each, rising."""
        table = features[list(FEATURES)]
        # One row needs no thread pool; on a busy computer the pool made this five times slower.
        with self._threads.limit(limits=1, user_api="openmp"):
            points = np.column_stack([from_share(np.asarray(model.predict(table), dtype=float)) for model in self.bundle["models"]])
        return np.where(features["days_left"].to_numpy()[:, None] > 0, np.sort(points, axis=1), 0.0)

    def chance_over(self, rest: np.ndarray, room: np.ndarray | float) -> np.ndarray:
        """Chance that more than `room` is still spent, both as shares of the usual month."""
        room = np.broadcast_to(np.asarray(room, dtype=float), len(rest))
        return np.array([1.0 if value < 0 else 0.0 if row[-1] <= 0 else 1 - float(np.interp(
            value, np.r_[0.0, row, row[-1] * 1.6], np.r_[0.0, LEVELS, 1.0])) for value, row in zip(room, rest)])


@lru_cache(maxsize=4)
def load_month_forecaster(pointer: str = str(DEFAULT_POINTER)) -> MonthForecaster | None:
    """Load only a trusted operator-owned local artifact; None lets callers fall back safely."""
    try:
        path = Path(pointer)
        config = json.loads(path.read_text(encoding="utf-8"))
        bundle = joblib.load((path.parent / config["bundle"]).resolve())
        if bundle["version"] != config["version"] or tuple(bundle["features"]) != FEATURES or len(bundle["models"]) != len(LEVELS):
            return None
        return MonthForecaster({**bundle, "gives_chance": config.get("gives_chance", False)})
    except Exception:
        return None
