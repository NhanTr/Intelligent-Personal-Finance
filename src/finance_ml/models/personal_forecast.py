"""Scale-free seven-day forecast usable from seven days of history (F3 v2 and v3).

Every amount is divided by the person's own usual weekly spending, so the model learns
patterns instead of VND levels: multiplying all amounts by k multiplies the forecast by k.

v3 also sees which monthly bills fall due in the coming week and what is spent apart from them,
and it was trained on real bank accounts as well as simulated people. A saved model states its
own features, so v2 can still be loaded for comparison.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from functools import lru_cache
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from finance_ml.features.forecast_features import _compute_causal_row
from finance_ml.recurring import MAX_GAP, Bill, Decision, Payment, find_bills

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_POINTER = ROOT / "artifacts/forecast/active.json"
MIN_DAYS = 7
FULL_DAYS = 28
HORIZON = 7
FEATURES = (
    "recent_ratio", "fortnight_ratio", "variability", "recent_variability", "tx_per_day", "recent_tx_per_day",
    "zero_share", "essential_share", "largest_day_share", "days_since_largest", "weekday", "day_of_month",
    "days_to_month_end", "spans_month_start", "spans_month_end", "due_spend_ratio", "calendar_seen", "days_used",
)
BILL_FEATURES = ("bills_due", "everyday_level", "month_level", "same_days_level", "same_days_seen", "long_days", "payments_per_week")
FEATURES_V3 = (*FEATURES, *BILL_FEATURES)
BILL_HISTORY_DAYS = 190
LONG_DAYS = 90
SPARSE_SHARE = 0.6  # Mostly days without spending, such as an account used only for a few large payments.
# Features grouped for an explanation computed from the model itself.
GROUPS = {
    "bills": ("bills_due",),
    "trend": ("recent_ratio", "fortnight_ratio", "recent_tx_per_day", "everyday_level", "month_level"),
    "calendar": ("weekday", "day_of_month", "days_to_month_end", "spans_month_start", "spans_month_end",
                 "due_spend_ratio", "calendar_seen", "same_days_level"),
    "large_expense": ("largest_day_share", "days_since_largest", "variability", "recent_variability"),
}


def personal_features(history: pd.DataFrame, origin: date, unit_days: int = FULL_DAYS) -> tuple[dict[str, float], float]:
    """Causal features and the usual weekly spending. `history` has one row per day up to origin.

    `unit_days` is the period whose average is "usual": v3 uses 90 days, because one quiet month
    would make every later amount look enormous.
    """
    if len(history) < MIN_DAYS or history["date"].iloc[-1] != origin:
        raise ValueError("History must have at least seven complete days ending at the origin")
    used = history.tail(FULL_DAYS)
    n = len(used)
    spend = used["total_expense_vnd"].to_numpy(dtype=float)
    scale = float(history["total_expense_vnd"].tail(unit_days).mean() * HORIZON)
    if not np.isfinite(scale) or scale <= 0 or spend.sum() <= 0:
        raise ValueError("History has no spending to learn from")
    raw = _compute_causal_row(used, origin, horizon_days=HORIZON)
    daily = scale / HORIZON
    # Same day of month as the coming week, one month earlier: rent and bills when they were observed.
    # Looks up to 38 days back because a 28-day window cannot contain every monthly due date.
    past = dict(zip(history["date"].tail(38), history["total_expense_vnd"].tail(38)))
    due, seen = 0.0, 0
    for offset in range(1, HORIZON + 1):
        target = origin + timedelta(days=offset)
        month_end = target.replace(day=1) - timedelta(days=1)
        prior = month_end.replace(day=min(target.day, month_end.day))
        if prior in past:
            due += float(past[prior])
            seen += 1
    largest = int(np.argmax(spend))
    return {
        "recent_ratio": raw["spend_last_7d"] / scale,
        "fortnight_ratio": raw["spend_last_14d"] / min(n, 14) / daily,
        "variability": raw["daily_std_28d"] / daily,
        "recent_variability": raw["daily_std_7d"] / daily,
        "tx_per_day": raw["tx_count_28d"] / n,
        "recent_tx_per_day": raw["tx_count_7d"] / 7,
        "zero_share": raw["zero_spend_days_28d"] / n,
        "essential_share": raw["essential_share_28d"],
        "largest_day_share": float(spend[largest] / spend.sum()),
        "days_since_largest": float(n - 1 - largest),
        "weekday": raw["origin_day_of_week"], "day_of_month": raw["origin_day_of_month"],
        "days_to_month_end": raw["days_to_month_end"], "spans_month_start": raw["spans_month_start"],
        "spans_month_end": raw["spans_month_end"],
        "due_spend_ratio": due / scale, "calendar_seen": seen / HORIZON, "days_used": float(n),
    }, scale


def bills_due(bills: Iterable[Bill], origin: date, days: int = HORIZON) -> list[tuple[Bill, date]]:
    """Recognized monthly bills expected in the coming days, with the expected day.

    A bill whose day has passed without a payment is still expected until it is clearly late.
    """
    due = []
    for bill in bills:
        if bill.recognized and (origin - bill.last.day).days < MAX_GAP:
            expected = max(bill.next_date, origin + timedelta(days=1))
            if expected <= origin + timedelta(days=days):
                due.append((bill, expected))
    return sorted(due, key=lambda item: item[1])


def known_bills(history: pd.DataFrame, origin: date, payments: Iterable[Payment],
                decisions: Iterable[Decision] = ()) -> list[Bill]:
    """Bills that could be found on the day of the forecast, within the days the owner tracked."""
    first = max(history["date"].iloc[0], origin - timedelta(days=BILL_HISTORY_DAYS))
    return find_bills((p for p in payments if first <= p.day <= origin), decisions)


def bill_features(history: pd.DataFrame, origin: date, bills: list[Bill], scale: float) -> dict[str, float]:
    recent = history.tail(LONG_DAYS)
    n, start = len(recent), recent["date"].iloc[0]
    everyday = recent["total_expense_vnd"].to_numpy(dtype=float).copy()
    for bill in bills:
        if bill.recognized:
            for payment in bill.payments:
                if payment.day >= start:
                    everyday[(payment.day - start).days] -= payment.amount
    everyday = np.maximum(0.0, everyday)
    # Spending apart from bills on the same days of the last three months, such as after payday.
    months = [everyday[n - back:n - back + HORIZON].sum() for back in (30, 61, 91) if n >= back - 1]
    return {
        "bills_due": sum(bill.last.amount for bill, _ in bills_due(bills, origin)) / scale,
        "everyday_level": float(everyday.mean() * HORIZON / scale),
        "month_level": float(recent["total_expense_vnd"].tail(FULL_DAYS).mean() * HORIZON / scale),
        "same_days_level": float(np.mean(months) / scale) if months else 0.0, "same_days_seen": float(len(months)),
        "long_days": float(n), "payments_per_week": float(recent["tx_count"].mean() * HORIZON),
    }


def tier(days: int) -> str:
    return "full" if days >= FULL_DAYS else "early"


def to_share(ratio: np.ndarray) -> np.ndarray:
    """A ratio from 0 to infinity as a share from 0 to 1, so a few enormous weeks cannot dominate."""
    return ratio / (1 + ratio)


def from_share(share: np.ndarray) -> np.ndarray:
    share = np.clip(share, 0.0, 0.98)
    return share / (1 - share)


def spender_kind(features: pd.DataFrame) -> list[str]:
    return [tier(int(days)) + ("_sparse" if zero >= SPARSE_SHARE else "_regular")
            for days, zero in zip(features["days_used"], features["zero_share"])]


def range_shares(models: dict, table: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    low, high = (np.asarray(models[name].predict(table), dtype=float) for name in ("low", "high"))
    return np.minimum(low, high), np.maximum(low, high)


class PersonalForecaster:
    def __init__(self, bundle: dict):
        self.bundle, self.version = bundle, bundle["version"]
        self.features = tuple(bundle["features"])
        self.uses_bills = "bills_due" in self.features

    def _ratio(self, features: pd.DataFrame) -> np.ndarray:
        return np.maximum(0.0, np.asarray(self.bundle["estimator"].predict(features[list(self.features)]), dtype=float))

    def predict_table(self, features: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Ratios of usual weekly spending: prediction, low and high."""
        center = self._ratio(features)
        if "range" in self.bundle:
            low, high = range_shares(self.bundle["range"], features[list(self.features)])
            shift = np.array([self.bundle["range"]["high_shift"][name] for name in spender_kind(features)])
            return center, np.minimum(center, from_share(low)), np.maximum(center, from_share(high + shift))
        limits = [self.bundle["intervals"][tier(int(days))] for days in features["days_used"]]
        spread = center + self.bundle["spread_floor"]
        low = np.maximum(0.0, center + spread * np.array([limit["low"] for limit in limits]))
        return center, low, center + spread * np.array([limit["high"] for limit in limits])

    def predict(self, history: pd.DataFrame, origin: date, payments: Iterable[Payment] = (),
                decisions: Iterable[Decision] = ()) -> dict:
        features, scale = personal_features(history, origin, LONG_DAYS if self.uses_bills else FULL_DAYS)
        bills = known_bills(history, origin, payments, decisions) if self.uses_bills else []
        if self.uses_bills:
            features |= bill_features(history, origin, bills, scale)
        table = pd.DataFrame([features])
        center, low, high = (float(values[0]) for values in self.predict_table(table))
        effects = {}
        for group, names in GROUPS.items():
            known = [name for name in names if name in self.features]
            if known:
                neutral = table.copy()
                for name in known:
                    neutral[name] = self.bundle["neutral"][name]
                if group == "bills":  # Compared with this person's own average week, which holds a part of every bill.
                    neutral["bills_due"] = max(0.0, 1.0 - features["everyday_level"])
                effects[group] = (center - float(self._ratio(neutral)[0])) * scale
        return {"prediction": center * scale, "low": low * scale, "high": high * scale, "usual_week": scale,
                "effects": effects, "features": features, "bills": bills_due(bills, origin)}


@lru_cache(maxsize=8)
def load_personal_forecaster(pointer: str = str(DEFAULT_POINTER)) -> PersonalForecaster | None:
    """Load only a trusted operator-owned local artifact; None lets callers fall back safely."""
    try:
        path = Path(pointer)
        config = json.loads(path.read_text(encoding="utf-8"))
        bundle = joblib.load((path.parent / config["bundle"]).resolve())
        if bundle["version"] != config["version"] or tuple(bundle["features"]) not in (FEATURES, FEATURES_V3):
            return None
        result = PersonalForecaster(bundle)
        start = date(2026, 1, 1)
        probe = pd.DataFrame({"date": [start + timedelta(days=i) for i in range(7)], "total_expense_vnd": 1000.0,
                              "tx_count": 1, "essential_expense_vnd": 0.0})
        answer = result.predict(probe, probe["date"].iloc[-1])
        if not 0 <= answer["low"] <= answer["prediction"] <= answer["high"] < float("inf"):
            return None
        return result
    except Exception:
        return None
