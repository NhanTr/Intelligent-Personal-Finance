"""The month outlook: only the past counts, and a dearer purchase never looks safer."""

from datetime import date, timedelta
import json

import joblib
import numpy as np
import pandas as pd
import pytest

from finance_ml.models.month_outlook import (
    DEFAULT_POINTER, FEATURES, HIGH, LOW, MIDDLE, MonthForecaster, bills_known, load_month_forecaster, month_length, month_so_far,
)
from finance_ml.recurring import Decision, Payment, bill_key
from scripts.train_month_outlook import months_tracked, warnings

MODEL = DEFAULT_POINTER.parent / "month-v1.0.0/model.joblib"


@pytest.fixture(scope="module")
def model():
    return MonthForecaster(joblib.load(MODEL))


def person(first=date(2025, 11, 1), last=date(2026, 12, 31), rent_day=10, rent=3_000_000.0, scale=1.0):
    payments, day = [], first
    while day <= last:
        payments.append(Payment(f"f{day}", day, (100_000.0 + 20_000 * (day.toordinal() % 5)) * scale, "food", "an trua"))
        if day.day == rent_day:
            payments.append(Payment(f"r{day}", day, rent * scale, "housing", "tien nha"))
        day += timedelta(days=1)
    return payments


def look(payments, today, count=3, decisions=()):
    first = today.replace(day=1)
    months = []
    for _ in range(count):
        first = (first - timedelta(days=1)).replace(day=1)
        months.insert(0, first)
    return month_so_far(payments, bills_known(payments, months[0], today, decisions), months, today)


def points(model, seen):
    return model.rest(pd.DataFrame([seen.features]))[0]


@pytest.mark.parametrize("month", [date(2026, 2, 1), date(2026, 4, 1), date(2026, 7, 1)])  # 28, 30 and 31 days
def test_every_day_of_short_and_long_months(model, month):
    payments = person()
    for day in range(1, month_length(month) + 1):
        seen = look(payments, month.replace(day=day))
        rest = points(model, seen)
        assert (np.diff(rest) >= 0).all() and 0 <= rest[0] and np.isfinite(rest).all()
        assert seen.features["days_left"] == month_length(month) - day
        assert (rest.sum() == 0) == (day == month_length(month))  # nothing is left to spend after the last day


def test_amounts_scale_with_the_person(model):
    a, b = (look(person(scale=scale), date(2026, 6, 12)) for scale in (1, 10))
    assert b.usual == pytest.approx(10 * a.usual) and b.spent == pytest.approx(10 * a.spent)
    assert b.features == pytest.approx(a.features)
    np.testing.assert_allclose(points(model, a), points(model, b))


def test_later_payments_cannot_enter(model):
    today, payments = date(2026, 6, 12), person()
    assert look(payments, today) == look([p for p in payments if p.day <= today], today)


def test_dearer_purchase_never_looks_safer(model):
    seen = look(person(), date(2026, 6, 4))
    rest = points(model, seen)[None, :]
    room = 1.1 - seen.spent / seen.usual - np.linspace(0, 2, 60)
    chances = np.array([model.chance_over(rest, value)[0] for value in room])
    assert (np.diff(chances) >= 0).all() and 0 <= chances[0] < chances[-1] == 1.0
    assert model.chance_over(rest, rest[0, MIDDLE])[0] == pytest.approx(0.5)
    assert rest[0, LOW] < rest[0, MIDDLE] < rest[0, HIGH]


def test_chance_is_certain_once_the_month_is_decided(model):
    nothing_left = np.zeros((1, 11))
    assert model.chance_over(nothing_left, 0.2)[0] == 0 and model.chance_over(nothing_left, -0.01)[0] == 1


def test_bill_still_to_come_and_bill_already_paid():
    before, after = look(person(), date(2026, 6, 4)), look(person(), date(2026, 6, 20))
    assert [(bill.last.content, day) for bill, day in before.bills] == [("tien nha", date(2026, 6, 10))]
    assert before.features["bills_left"] * before.usual == pytest.approx(3_000_000)
    assert after.bills == [] and after.features["bills_left"] == 0
    dismissed = look(person(), date(2026, 6, 4), decisions=[Decision(bill_key("housing", "tien nha"), 3_000_000, False)])
    assert dismissed.bills == []


def test_usual_spending_by_the_same_day():
    seen = look(person(), date(2026, 6, 4), count=1)
    may = [p for p in person() if p.day.replace(day=1) == date(2026, 5, 1)]
    assert seen.usual == pytest.approx(sum(p.amount for p in may))
    assert seen.spent_by_now == pytest.approx(sum(p.amount for p in may if p.day.day <= 4))


def test_nothing_to_compare_with():
    assert month_so_far(person(), [], [], date(2026, 6, 4)) is None
    only_june = [p for p in person() if p.day >= date(2026, 6, 1)]
    assert look(only_june, date(2026, 6, 4)) is None


def test_missing_or_mismatched_artifact_is_not_loaded(tmp_path):
    pointer = tmp_path / "active.json"
    assert load_month_forecaster(str(pointer)) is None
    joblib.dump({"version": "x", "features": FEATURES, "models": [], "warn_at": 0.6}, tmp_path / "model.joblib")
    pointer.write_text(json.dumps({"version": "x", "bundle": "model.joblib"}), encoding="utf-8")
    assert load_month_forecaster(str(pointer)) is None


def test_only_warnings_before_the_budget_is_exceeded_count():
    def month(name, spent):
        return pd.DataFrame({"user": name, "month": "2026-06", "day": range(1, len(spent) + 1), "spent": spent, "total": spent[-1]})

    rows = pd.concat([month("early", [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.9, 1.2]), month("late", [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.9, 1.2]),
                      month("false_alarm", [0.1] * 8), month("quiet", [0.1] * 8)], ignore_index=True)
    flag = ((rows["user"] == "early") & (rows["day"] >= 3) | (rows["user"] == "late") & (rows["day"] >= 8)
            | (rows["user"] == "false_alarm") & (rows["day"] == 2)).to_numpy()
    assert warnings(rows, flag, 1.0) == {"months_warned": 2, "came_true": 0.5, "over_months_warned_5_days_ahead": 0.5}


def test_only_whole_months_are_used():
    assert months_tracked(date(2026, 1, 2), date(2026, 4, 29)) == [date(2026, 2, 1), date(2026, 3, 1)]
    assert months_tracked(date(2026, 1, 1), date(2026, 2, 28)) == [date(2026, 1, 1), date(2026, 2, 1)]
