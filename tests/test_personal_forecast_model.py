from datetime import date, timedelta
import json

import joblib
import numpy as np
import pandas as pd
import pytest

from finance_ml.data.population import simulate_payments, simulate_population
from finance_ml.models.personal_forecast import (
    DEFAULT_POINTER, FEATURES, PersonalForecaster, bills_due, load_personal_forecaster, personal_features,
)
from finance_ml.recurring import Decision, Payment, bill_key, find_bills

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


@pytest.fixture(scope="module", params=["personal-v3.0.0", "personal-v4.0.0"])
def v3(request):
    """v4 has the same inputs as v3 and must keep every promise v3 made."""
    return PersonalForecaster(joblib.load(DEFAULT_POINTER.parent / request.param / "model.joblib"))


def person_with_rent(days=100, rent_day=5, rent=3_000_000.0):
    """Regular daily spending with rent on one day of the month; the last day is 1 June."""
    start = date(2026, 6, 1) - timedelta(days=days - 1)
    calendar = [start + timedelta(days=i) for i in range(days)]
    payments = [Payment(f"d{i}", day, 100_000.0 + 10_000 * (i % 4), "food", "an trua") for i, day in enumerate(calendar)]
    payments += [Payment(f"r{day}", day, rent, "housing", "tien nha") for day in calendar if day.day == rent_day]
    spent = {day: sum(p.amount for p in payments if p.day == day) for day in calendar}
    return pd.DataFrame({"date": calendar, "total_expense_vnd": [spent[day] for day in calendar],
                         "tx_count": [1 + (day.day == rent_day) for day in calendar],
                         "essential_expense_vnd": [spent[day] for day in calendar]}), payments


@pytest.mark.parametrize("days", [7, 19, 28, 60, 100])
def test_v3_forecast_is_ordered_and_scales_with_the_person(v3, days):
    daily, payments = person_with_rent()
    history = daily.tail(days).reset_index(drop=True)
    small = history.assign(total_expense_vnd=history["total_expense_vnd"] / 10, essential_expense_vnd=history["essential_expense_vnd"] / 10)
    origin = history["date"].iloc[-1]
    a = v3.predict(history, origin, payments)
    b = v3.predict(small, origin, [Payment(p.transaction_id, p.day, p.amount / 10, p.category, p.content) for p in payments])
    assert 0 <= a["low"] <= a["prediction"] <= a["high"] < float("inf")
    assert set(a["effects"]) == {"bills", "trend", "calendar", "large_expense"}
    for key in ("prediction", "low", "high", "usual_week"):
        assert b[key] == pytest.approx(a[key] / 10)


def test_v3_expects_a_bill_only_in_the_week_it_is_due(v3):
    daily, payments = person_with_rent()
    due = v3.predict(daily, date(2026, 6, 1), payments)
    assert [(bill.last.content, day) for bill, day in due["bills"]] == [("tien nha", date(2026, 6, 5))]
    earlier = daily[daily["date"] <= date(2026, 5, 20)]
    quiet = v3.predict(earlier, date(2026, 5, 20), payments)
    assert quiet["bills"] == [] and quiet["effects"]["bills"] <= 0 < due["effects"]["bills"]
    assert due["prediction"] > quiet["prediction"] + 1_500_000


def test_v3_dismissed_or_late_bill(v3):
    daily, payments = person_with_rent()
    key = bill_key("housing", "tien nha")
    assert v3.predict(daily, date(2026, 6, 1), payments, [Decision(key, 3_000_000, False)])["bills"] == []
    # Not paid on 5 June: still expected on 7 June, no longer after it is clearly late.
    late = [Payment("r1", date(2026, 4, 5), 3e6, "housing", "tien nha"), Payment("r2", date(2026, 5, 5), 3e6, "housing", "tien nha")]
    bills = find_bills(late)
    assert [day for _, day in bills_due(bills, date(2026, 6, 7))] == [date(2026, 6, 8)]
    assert bills_due(bills, date(2026, 6, 12)) == []


def test_v3_future_payments_cannot_enter_the_features(v3):
    daily, payments = person_with_rent()
    origin = date(2026, 5, 20)
    past = daily[daily["date"] <= origin]
    known = [p for p in payments if p.day <= origin]
    assert v3.predict(past, origin, payments)["features"] == v3.predict(past, origin, known)["features"]


def test_simulated_payments_add_up_to_the_daily_rows():
    daily, payments = simulate_payments(3, 2, 60, date(2026, 1, 1))
    for user, frame in daily.groupby("user_id"):
        assert sum(p.amount for p in payments[user]) == pytest.approx(frame["total_expense_vnd"].sum())
