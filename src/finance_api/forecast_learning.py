"""Personal seven-day forecast that is checked against reality and corrected per person.

Loop: issue a forecast -> store it -> compare with the finished week -> correct the next one.
Nothing here retrains the shared model, and one person's data never affects another.
"""

from __future__ import annotations

import calendar
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
import logging
import math
import sqlite3

import pandas as pd

from finance_ml.data.cleaning import clean_transactions
from finance_ml.data.daily import aggregate_daily_spending
from finance_ml.models.personal_forecast import (
    FULL_DAYS, HORIZON, MIN_DAYS, PersonalForecaster, bills_due, known_bills, tier,
)
from finance_ml.recurring import MAX_GAP, Decision, Payment
from finance_ml.schema import (
    VN_TZ, ForecastAccuracy, ForecastBill, ForecastBudget, ForecastEffect, ForecastFeedback, ForecastPeriod, ForecastResult,
    PersonalForecast, ProfileWindow,
)

from .recurring import read_decisions, read_payments

logger = logging.getLogger(__name__)
WEEK = timedelta(days=HORIZON)
MIN_PERIODS = 4
MAX_PERIODS = 12
FACTOR_LIMITS = (0.6, 1.6)
LOOKBACK_DAYS = 400


@dataclass(frozen=True)
class History:
    today: date
    start: date | None
    source: str | None
    known_until: date | None  # Last finished day whose real spending may be used.
    daily: pd.DataFrame | None
    log: list[dict]
    monthly_budget: int
    payments: list[Payment] = field(default_factory=list)
    decisions: list[Decision] = field(default_factory=list)


@dataclass(frozen=True)
class Period:
    as_of: date
    model: float
    usual_week: float
    predicted: float
    low: float
    high: float
    actual: float


def first_full_day(opening_at: str) -> date:
    moment = datetime.fromisoformat(opening_at.replace("Z", "+00:00")).astimezone(VN_TZ)
    return moment.date() if moment.time() == time.min else moment.date() + timedelta(days=1)


def tracking(conn: sqlite3.Connection, user_id: str, window, as_of: date, today: date) -> tuple[date | None, str | None, date]:
    """First fully tracked day, how it is known, and the last finished day.

    The start is the confirmed window, else the last opening balance entered. It is never
    guessed from the first or last transaction.
    """
    opened = [first_full_day(row["opening_at"]) for row in conn.execute(
        "SELECT opening_at FROM wallets WHERE user_id=? AND active=1 AND opening_at IS NOT NULL", (user_id,))]
    tracked_from = max(opened, default=None)
    continues = window is not None and tracked_from is not None and tracked_from <= window.end_date + timedelta(days=1)
    start, source, last = tracked_from, "estimated" if tracked_from else None, today - timedelta(days=1)
    if window is not None and window.start_date <= as_of <= window.end_date:
        start, source = window.start_date, "confirmed"
        if not continues:
            last = min(last, window.end_date)
    elif continues and as_of > window.end_date:
        start = window.start_date
    return start, source, last


def read_history(conn: sqlite3.Connection, user_id: str, window, as_of: date, today: date,
                 read_frame: Callable) -> History:
    """Read one snapshot of everything a forecast may use."""
    start, source, last = tracking(conn, user_id, window, as_of, today)
    budget = conn.execute("SELECT essential_expense_vnd+discretionary_expense_vnd FROM budgets WHERE user_id=?",
                          (user_id,)).fetchone()
    log = [dict(row) for row in conn.execute("SELECT * FROM forecast_log WHERE user_id=? ORDER BY as_of_date", (user_id,))]
    daily, known_until, payments, decisions = None, None, [], []
    if start is not None and start <= as_of <= today:
        # A past origin may only learn from what was already known on that day.
        known_until = min(last, as_of)
        first = max(start, as_of - timedelta(days=LOOKBACK_DAYS))
        clean, _ = clean_transactions(read_frame(conn, user_id, (first, as_of)))
        daily = aggregate_daily_spending(clean, {user_id: ProfileWindow(
            user_id=user_id, tracking_start_date=first, tracking_end_date=as_of)})
        payments, decisions = read_payments(conn, user_id, as_of), read_decisions(conn, user_id)
    return History(today, start, source, known_until, daily, log, budget[0] if budget else 0, payments, decisions)


def actual_week(history: History, origin: date) -> float | None:
    """Real spending in the seven days after origin, or None until that week is finished."""
    days = history.daily["date"]
    if origin + timedelta(days=1) < days.iloc[0] or origin + WEEK > history.known_until:
        return None
    return float(history.daily.loc[(days > origin) & (days <= origin + WEEK), "total_expense_vnd"].sum())


def live_periods(history: History, version: str) -> list[Period]:
    """Finished forecasts, newest first and at least a week apart so no day counts twice."""
    kept: list[Period] = []
    for row in reversed(history.log):
        origin = date.fromisoformat(row["as_of_date"])
        if row["model_version"] != version or (kept and kept[-1].as_of - origin < WEEK):
            continue
        actual = actual_week(history, origin)
        if actual is not None:
            kept.append(Period(origin, row["model_vnd"], row["usual_week_vnd"], row["predicted_vnd"],
                               row["low_vnd"], row["high_vnd"], actual))
    return kept[:MAX_PERIODS]


def replay_periods(history: History, forecaster: PersonalForecaster) -> list[Period]:
    """Run today's model again on earlier weeks. Useful evidence, but not live results."""
    result, origin = [], history.known_until - WEEK
    while len(result) < 8 and origin >= history.daily["date"].iloc[0] + timedelta(days=MIN_DAYS - 1):
        past = history.daily[history.daily["date"] <= origin]
        if past["total_expense_vnd"].tail(FULL_DAYS).sum() > 0:
            answer = forecaster.predict(past, origin, history.payments, history.decisions)
            result.append(Period(origin, answer["prediction"], answer["usual_week"], answer["prediction"],
                                 answer["low"], answer["high"], actual_week(history, origin)))
        origin -= WEEK
    return result


def _factor(pairs: list[tuple[float, float]], floor: float) -> float:
    logs = [math.log((actual + floor) / (base + floor)) for base, actual in pairs]
    shrink = len(logs) / (len(logs) + 4)  # Few weeks: stay close to no correction.
    value = math.exp(shrink * sum(logs) / len(logs))
    return min(FACTOR_LIMITS[1], max(FACTOR_LIMITS[0], value))


def personalize(periods: list[Period]) -> tuple[str, float]:
    """Choose the better method for this person and a bounded correction, from four finished weeks."""
    if len(periods) < MIN_PERIODS:
        return "model", 1.0

    def error(pairs: list[tuple[float, float]]) -> float:
        return sum(abs(base - actual) for base, actual in pairs) / len(pairs)

    model = [(p.model, p.actual) for p in periods]
    average = [(p.usual_week, p.actual) for p in periods]
    method, pairs = ("usual_week", average) if error(average) < error(model) else ("model", model)
    floor = max(1.0, 0.05 * sum(p.usual_week for p in periods) / len(periods))
    # Keep the correction only if it helps weeks that were left out while computing it.
    held_out = [(base * _factor(pairs[:i] + pairs[i + 1:], floor), actual) for i, (base, actual) in enumerate(pairs)]
    return method, _factor(pairs, floor) if error(held_out) < error(pairs) else 1.0


def accuracy(periods: list[Period], source: str) -> ForecastAccuracy | None:
    if not periods:
        return None
    return ForecastAccuracy(
        source=source, periods=len(periods),
        mean_absolute_error_vnd=round(sum(abs(p.predicted - p.actual) for p in periods) / len(periods)),
        within_range_count=sum(p.low <= p.actual <= p.high for p in periods),
        recent=[ForecastPeriod(as_of_date=p.as_of, predicted_total_vnd=round(p.predicted), actual_total_vnd=round(p.actual),
                               within_range=p.low <= p.actual <= p.high) for p in periods[:4]])


def compare_budget(history: History, as_of: date, predicted: float, high: float | None) -> ForecastBudget | None:
    """Compare with what is left of this month's budget: bills on their own day, the rest spread evenly.

    `daily_limit_vnd` is for everyday spending only, the same way the "left per day" on the overview works.
    """
    if history.monthly_budget <= 0:
        return None
    first = as_of + timedelta(days=1)
    due = bills_due(known_bills(history.daily, as_of, history.payments, history.decisions), as_of, MAX_GAP)
    limits, left = {}, 0.0
    for month in {(first + timedelta(days=i)).replace(day=1) for i in range(HORIZON)}:
        length = calendar.monthrange(month.year, month.month)[1]
        begin, end = max(month, history.start), month.replace(day=length)
        days = history.daily["date"]
        spent = float(history.daily.loc[days >= begin, "total_expense_vnd"].sum()) if begin <= as_of else 0.0
        available = history.monthly_budget * ((end - begin).days + 1) / length - spent
        # A bill expected earlier than this month comes back in it.
        committed = sum(bill.last.amount for bill, day in due if day <= end)
        limits[month] = max(0.0, available - committed) / ((end - max(first, begin)).days + 1)
        left += max(0.0, available)
    everyday = sum(limits[(first + timedelta(days=i)).replace(day=1)] for i in range(HORIZON))
    total = min(left, everyday + sum(bill.last.amount for bill, day in due if day <= as_of + WEEK))
    status = "over" if predicted > total else "at_risk" if high is not None and high > total else "within"
    return ForecastBudget(status=status, period_budget_vnd=round(total), daily_limit_vnd=round(everyday / HORIZON))


def _confidence(stage: str, source: str, live: list[Period]) -> str:
    if stage != "full" or source != "confirmed":
        return "low"
    if len(live) >= MIN_PERIODS:
        actual = sum(p.actual for p in live)
        good = sum(p.low <= p.actual <= p.high for p in live) >= 0.7 * len(live)
        if good and sum(abs(p.predicted - p.actual) for p in live) <= 0.3 * actual:
            return "high"
    return "medium"


def personal_forecast(db, user_id: str, as_of: date, history: History, forecaster: PersonalForecaster | None,
                      now: datetime) -> ForecastResult:
    days = (as_of - history.start).days + 1 if history.daily is not None else 0
    version = forecaster.version if forecaster else "fallback-baseline"
    common = {"user_id": user_id, "as_of_date": as_of, "forecast_start_date": as_of + timedelta(days=1),
              "forecast_end_date": as_of + WEEK, "days_available": days, "min_days_required": MIN_DAYS}
    known = {"history_source": history.source, "history_start_date": history.start}

    def refuse(step: str, note: str) -> ForecastResult:
        return ForecastResult(status="insufficient_data", model_name="none", model_version=version, limitations_note=note,
                              personal=PersonalForecast(stage="collecting", next_step=step, **known), **common)

    if history.start is None:
        return refuse("set_opening_balance", "Chưa biết bạn ghi chép đầy đủ từ ngày nào. "
                      "Hãy đặt số dư đầu kỳ cho ví để bắt đầu tính lịch sử.")
    if days < MIN_DAYS:
        return refuse("keep_recording", f"Hiện có {days} ngày lịch sử, cần ít nhất {MIN_DAYS} ngày để dự báo sớm.")
    if history.daily["total_expense_vnd"].tail(FULL_DAYS).sum() <= 0:
        return refuse("record_spending", "Chưa có khoản chi nào trong lịch sử gần đây nên chưa có gì để dự báo.")

    stage = tier(days)
    note = "Ngày hôm nay có thể chưa ghi hết. " if as_of == history.today else ""
    if days < 31:
        note += "Lịch sử chưa đủ một tháng nên khoản định kỳ như tiền nhà có thể chưa được tính. "
    note += "Dự báo là ước lượng, không phải cam kết."
    if forecaster is None:
        usual = float(history.daily["total_expense_vnd"].tail(FULL_DAYS).mean() * HORIZON)
        return ForecastResult(status="fallback_baseline", predicted_total_vnd=round(usual), model_name="usual_week",
            model_version=version, limitations_note="Chưa nạp được mô hình; đang dùng mức chi trung bình của bạn. " + note,
            personal=PersonalForecast(stage=stage, confidence="low", usual_week_vnd=round(usual), method="usual_week",
                next_step="confirm_history" if history.source == "estimated" else None,
                budget=compare_budget(history, as_of, usual, None), **known), **common)

    answer = forecaster.predict(history.daily, as_of, history.payments, history.decisions)
    live = live_periods(history, version)
    method, factor = personalize(live)
    base = answer["prediction"] if method == "model" else answer["usual_week"]
    predicted = base * factor
    # Keep the width of the range relative to the forecast that is actually shown.
    ratio = predicted / answer["prediction"] if answer["prediction"] > 0 else 1.0
    low, high = min(predicted, answer["low"] * ratio), max(predicted, answer["high"] * ratio)
    effects = [] if method != "model" else [
        ForecastEffect(factor=name, effect_vnd=round(value * factor))
        for name, value in sorted(answer["effects"].items(), key=lambda item: -abs(item[1]))
        if abs(value) >= 0.03 * answer["usual_week"]]
    row = {"user_id": user_id, "as_of_date": as_of.isoformat(), "model_version": version, "stage": stage,
           "history_days": days, "history_source": history.source, "usual_week_vnd": answer["usual_week"],
           "model_vnd": answer["prediction"], "predicted_vnd": predicted, "low_vnd": low, "high_vnd": high,
           "method": method, "correction_factor": factor}
    previous = next((r for r in history.log if (r["as_of_date"], r["model_version"]) == (row["as_of_date"], version)), None)
    # Only a forecast issued today is a live forecast; browsing past dates is never logged.
    stored = _store(db, history, row, previous, now) if as_of == history.today else previous is not None
    return ForecastResult(status="ok", predicted_total_vnd=round(predicted),
        model_name="personal_model" if method == "model" else "usual_week", model_version=version, limitations_note=note,
        personal=PersonalForecast(stage=stage, confidence=_confidence(stage, history.source, live), low_vnd=round(low),
            high_vnd=round(high), usual_week_vnd=round(answer["usual_week"]), effects=effects, method=method,
            bills=[ForecastBill(label=bill.last.content.strip(), category=bill.last.category, amount_vnd=bill.last.amount,
                                due_date=due) for bill, due in answer["bills"]],
            correction_factor=round(factor, 3), live_accuracy=accuracy(live, "live"),
            replay_accuracy=accuracy(replay_periods(history, forecaster), "replay"),
            next_step="confirm_history" if history.source == "estimated" else None,
            budget=compare_budget(history, as_of, predicted, high), can_give_feedback=stored,
            feedback=ForecastFeedback(rating=previous["rating"], reason=previous["reason"])
            if previous and previous["rating"] else None, **known), **common)


def _store(db, history: History, row: dict, previous: dict | None, now: datetime) -> bool:
    """Save today's forecast and the outcome of finished ones. Unchanged data causes no write."""
    outcomes = []
    for old in history.log:
        origin = date.fromisoformat(old["as_of_date"])
        actual = actual_week(history, origin)
        if actual is not None and actual != old["actual_vnd"]:
            outcomes.append((actual, old["user_id"], old["as_of_date"], old["model_version"]))
    changed = previous is None or any(previous[key] != value for key, value in row.items())
    if not changed and not outcomes:
        return True
    try:
        with db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.executemany("UPDATE forecast_log SET actual_vnd=? WHERE user_id=? AND as_of_date=? AND model_version=?", outcomes)
            values = {**row, "created_at": now.astimezone(VN_TZ).isoformat()}
            updates = ",".join(f"{key}=excluded.{key}" for key in values if key not in ("user_id", "as_of_date", "model_version"))
            conn.execute(f"INSERT INTO forecast_log({','.join(values)}) VALUES ({','.join('?' * len(values))}) "
                         f"ON CONFLICT(user_id,as_of_date,model_version) DO UPDATE SET {updates}", tuple(values.values()))
        return True
    except sqlite3.OperationalError:
        # A busy database must not hide a forecast that was already computed.
        logger.warning("Could not store the forecast log", exc_info=True)
        return previous is not None


def save_feedback(db, user_id: str, payload, now: datetime) -> ForecastFeedback | None:
    """Store the opinion for analysis; it never changes the model by itself."""
    with db.connect() as conn, conn:
        found = conn.execute("""UPDATE forecast_log SET rating=?,reason=?,feedback_at=?
            WHERE user_id=? AND as_of_date=? AND model_version=?""",
            (payload.rating, payload.reason, now.astimezone(VN_TZ).isoformat(), user_id,
             payload.as_of_date.isoformat(), payload.model_version)).rowcount
    return ForecastFeedback(rating=payload.rating, reason=payload.reason) if found else None
