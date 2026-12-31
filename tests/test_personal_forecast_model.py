from datetime import date, timedelta
import json

import joblib
import numpy as np
import pandas as pd
import pytest

from finance_ml.data.population import simulate_population
from finance_ml.models.personal_forecast import (
    DEFAULT_POINTER, FEATURES, PersonalForecaster, load_personal_forecaster, personal_features,
)

MODEL = DEFAULT_POINTER.parent / "personal-v2.0.0/model.joblib"


@pytest.fixture(scope="module")
def model():
    return PersonalForecaster(joblib.load(MODEL))


@pytest.fixture(scope="module")
def daily():
    return simulate_population(5, 1, 60, date(2026, 1, 1))


@pytest.mark.parametrize("days", [7, 8, 19, 27, 28, 45])
def test_forecast_is_ordered_for_every_supported_history(model, daily, days):
    history = daily.head(days)
    result = model.predict(history, history["date"].iloc[-1])
    assert 0 <= result["low"] <= result["prediction"] <= result["high"] < float("inf")
    assert set(result["effects"]) == {"trend", "calendar", "large_expense"}


def test_forecast_scales_with_the_person(model, daily):
    history = daily.head(28)
    small = history.assign(total_expense_vnd=history["total_expense_vnd"] / 10,
                           essential_expense_vnd=history["essential_expense_vnd"] / 10)
    origin = history["date"].iloc[-1]
    a, b = model.predict(history, origin), model.predict(small, origin)
    for key in ("prediction", "low", "high", "usual_week"):
        assert b[key] == pytest.approx(a[key] / 10)


def test_future_days_cannot_enter_the_features(daily):
    origin = daily["date"].iloc[29]
    changed = daily.copy()
    changed.loc[30:, "total_expense_vnd"] = 9e12
    assert personal_features(daily.iloc[:30], origin) == personal_features(changed.iloc[:30], origin)
    with pytest.raises(ValueError):
        personal_features(changed, origin)


def test_refuses_short_or_empty_history(daily):
    with pytest.raises(ValueError):
        personal_features(daily.head(6), daily["date"].iloc[5])
    with pytest.raises(ValueError):
        personal_features(daily.head(7).assign(total_expense_vnd=0.0), daily["date"].iloc[6])


def test_monthly_bill_is_matched_to_its_due_day():
    days = [date(2026, 3, 1) + timedelta(days=i) for i in range(31)]
    spend = np.full(31, 10.0)
    spend[2] = 5000.0  # 3 March; the next seven days include 3 April.
    frame = pd.DataFrame({"date": days, "total_expense_vnd": spend, "tx_count": 1, "essential_expense_vnd": 0.0})
    features, scale = personal_features(frame, days[-1])
    assert features["due_spend_ratio"] * scale == pytest.approx(5060)
    assert features["calendar_seen"] == 1


def test_population_is_reproducible_and_differs_by_seed():
    a, b, c = (simulate_population(seed, 2, 42, date(2026, 1, 1)) for seed in (1, 1, 2))
    pd.testing.assert_frame_equal(a, b)
    assert not a["total_expense_vnd"].equals(c["total_expense_vnd"])
    assert set(a.groupby("user_id").size()) == {42}


def test_missing_or_mismatched_artifact_is_not_loaded(tmp_path):
    assert load_personal_forecaster(str(tmp_path / "active.json")) is None
    joblib.dump({"version": "x", "features": FEATURES}, tmp_path / "model.joblib")
    (tmp_path / "active.json").write_text(json.dumps({"version": "y", "bundle": "model.joblib"}), encoding="utf-8")
    assert load_personal_forecaster(str(tmp_path / "active.json")) is None
