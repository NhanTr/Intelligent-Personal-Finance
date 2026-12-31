"""Scale-free seven-day forecast usable from seven days of history (F3 v2).

Every amount is divided by the person's own usual weekly spending, so the model learns
patterns instead of VND levels: multiplying all amounts by k multiplies the forecast by k.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from finance_ml.features.forecast_features import _compute_causal_row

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
# Features grouped for an explanation computed from the model itself.
GROUPS = {
    "trend": ("recent_ratio", "fortnight_ratio", "recent_tx_per_day"),
    "calendar": ("weekday", "day_of_month", "days_to_month_end", "spans_month_start", "spans_month_end",
                 "due_spend_ratio", "calendar_seen"),
    "large_expense": ("largest_day_share", "days_since_largest", "variability", "recent_variability"),
}


def personal_features(history: pd.DataFrame, origin: date) -> tuple[dict[str, float], float]:
    """Causal features and the usual weekly spending. `history` has one row per day up to origin."""
    if len(history) < MIN_DAYS or history["date"].iloc[-1] != origin:
        raise ValueError("History must have at least seven complete days ending at the origin")
    used = history.tail(FULL_DAYS)
    n = len(used)
    spend = used["total_expense_vnd"].to_numpy(dtype=float)
    scale = float(spend.mean() * HORIZON)
    if not np.isfinite(scale) or scale <= 0:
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


def tier(days: int) -> str:
    return "full" if days >= FULL_DAYS else "early"


class PersonalForecaster:
    def __init__(self, bundle: dict):
        self.bundle, self.version = bundle, bundle["version"]

    def _ratio(self, features: pd.DataFrame) -> np.ndarray:
        return np.maximum(0.0, np.asarray(self.bundle["estimator"].predict(features[list(FEATURES)]), dtype=float))

    def predict_table(self, features: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Ratios of usual weekly spending: prediction, low and high."""
        center = self._ratio(features)
        limits = [self.bundle["intervals"][tier(int(days))] for days in features["days_used"]]
        spread = center + self.bundle["spread_floor"]
        low = np.maximum(0.0, center + spread * np.array([limit["low"] for limit in limits]))
        return center, low, center + spread * np.array([limit["high"] for limit in limits])

    def predict(self, history: pd.DataFrame, origin: date) -> dict:
        features, scale = personal_features(history, origin)
        table = pd.DataFrame([features])
        center, low, high = (float(values[0]) for values in self.predict_table(table))
        effects = {}
        for group, names in GROUPS.items():
            neutral = table.copy()
            for name in names:
                neutral[name] = self.bundle["neutral"][name]
            effects[group] = (center - float(self._ratio(neutral)[0])) * scale
        return {"prediction": center * scale, "low": low * scale, "high": high * scale,
                "usual_week": scale, "effects": effects, "features": features}


@lru_cache(maxsize=8)
def load_personal_forecaster(pointer: str = str(DEFAULT_POINTER)) -> PersonalForecaster | None:
    """Load only a trusted operator-owned local artifact; None lets callers fall back safely."""
    try:
        path = Path(pointer)
        config = json.loads(path.read_text(encoding="utf-8"))
        bundle = joblib.load((path.parent / config["bundle"]).resolve())
        if bundle["version"] != config["version"] or tuple(bundle["features"]) != FEATURES:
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
