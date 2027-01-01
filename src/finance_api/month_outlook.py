"""This month for one person: what is left to spend, where the total is heading, and whether
earlier warnings came true (F3).

Loop: every day the app stores what it expected -> when the month is over, that is compared with
what was really spent. The budget of that day is stored too, because the owner can change it later.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging
import sqlite3
from typing import Literal

from fastapi import Depends, Request, Response
import numpy as np
import pandas as pd
from pydantic import Field

from finance_ml.models.month_outlook import HIGH, LOW, MAX_MONTHS, MIDDLE, MonthForecaster, MonthSoFar, month_so_far
from finance_ml.models.personal_forecast import bills_due
from finance_ml.recurring import Bill, Payment, find_bills
from finance_ml.schema import VN_TZ

from .forecast_learning import tracking
from .models import ErrorResponse, StrictModel, User
from .recurring import read_decisions, read_payments, today_for

logger = logging.getLogger(__name__)
# A finished month is judged only when the app followed at least half of it.
FOLLOWED_DAYS = 15
MAX_REVIEWS = 6
Level = Literal["over", "likely", "unsure", "unlikely"]


class SpendingRoom(StrictModel):
    """What is left of this month's budget after the bills that are still to come."""

    status: Literal["ok", "over", "not_configured"]
    days_left: int = Field(ge=1)
    budget_vnd: int = Field(default=0, ge=0)
    spent_vnd: int = Field(default=0, ge=0)
    bills_vnd: int = Field(default=0, ge=0)
    left_vnd: int = 0
    per_day_vnd: int = Field(default=0, ge=0)


class MonthExpectation(StrictModel):
    """The total to expect at the end of this month. Level and chance need a budget."""

    predicted_vnd: int = Field(ge=0)
    low_vnd: int = Field(ge=0)
    high_vnd: int = Field(ge=0)
    level: Level | None = None
    chance_over: float | None = Field(default=None, ge=0, le=1, description="To the nearest 0.05.")


class MonthReview(StrictModel):
    """One finished month: when the app first warned, and when the budget was really exceeded."""

    month: date
    budget_vnd: int = Field(gt=0)
    total_vnd: int = Field(ge=0)
    warned_on: date | None
    over_on: date | None
    result: Literal["warned", "missed", "false_alarm", "calm"]


class MonthOutlook(StrictModel):
    status: Literal["ok", "short_history", "no_spending", "model_unavailable"]
    as_of_date: date
    months_used: int = Field(ge=0, le=MAX_MONTHS)
    room: SpendingRoom
    daily_vnd: list[int] = Field(description="Spending of each day of this month, up to today.")
    usual_vnd: int = Field(default=0, ge=0, description="Average total of the finished months that were used.")
    usual_by_now_vnd: int = Field(default=0, ge=0, description="Usually spent by this day of the month.")
    expected: MonthExpectation | None = None
    warned_on: date | None = None
    reviews: list[MonthReview] = Field(default_factory=list)


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def spending_room(today: date, start: date | None, monthly_budget: int, spent: int, bills_vnd: int) -> SpendingRoom:
    """`start` is the first tracked day: a budget counts only from then, because earlier spending is unknown."""
    last = month_end(today)
    days_left = (last - today).days + 1
    if monthly_budget <= 0:
        return SpendingRoom(status="not_configured", days_left=days_left, spent_vnd=spent, bills_vnd=bills_vnd)
    first = today.replace(day=1)
    if start is not None and first < start <= today:
        monthly_budget = round(monthly_budget * ((last - start).days + 1) / last.day)
    left = monthly_budget - spent - bills_vnd
    return SpendingRoom(status="ok" if left > 0 else "over", days_left=days_left, budget_vnd=monthly_budget,
                        spent_vnd=spent, bills_vnd=bills_vnd, left_vnd=left, per_day_vnd=max(0, left) // days_left)


def full_months(start: date, today: date) -> list[date]:
    """The last three finished calendar months that were tracked from their first day, oldest first."""
    months, month = [], today.replace(day=1)
    while len(months) < MAX_MONTHS:
        month = (month - timedelta(days=1)).replace(day=1)
        if month < start:
            break
        months.append(month)
    return months[::-1]


def day_and_start(conn: sqlite3.Connection, user: User, now: datetime) -> tuple[date, date | None]:
    """Today for this account, and the first day it tracked everything."""
    today = today_for(user, now)
    if user.demo_context:
        return today, user.tracking_window.start_date
    return today, tracking(conn, user.user_id, user.tracking_window, today, today)[0]


def shown_chance(chance: float, warn_at: float) -> float:
    """To the nearest 0.05, but never across a point where the wording changes."""
    steps, warn = round(chance * 20), round(warn_at * 20)
    for edge in (20 - warn, warn):
        if steps >= edge > chance * 20:
            steps = edge - 1
    return min(19, max(1, steps)) / 20


@dataclass(frozen=True)
class MonthView:
    """Sums from the ledger and, when possible, what the model expects."""

    today: date
    start: date | None
    room: SpendingRoom
    bills: list[Bill]
    payments: list[Payment]  # All expenses up to today.
    months: list[date]
    seen: MonthSoFar | None
    rest: np.ndarray | None  # Points of what will still be spent after today, in VND.
    forecaster: MonthForecaster | None

    def chance_over(self, purchase: float = 0) -> float | None:
        """Chance that the month ends above the budget, optionally after one more purchase today."""
        if self.rest is None or self.room.budget_vnd <= 0 or not self.forecaster.gives_chance:
            return None
        return float(self.forecaster.chance_over(self.rest[None], self.room.budget_vnd - self.room.spent_vnd - purchase)[0])

    def level(self, purchase: float = 0) -> Level | None:
        if 0 < self.room.budget_vnd < self.room.spent_vnd + purchase:
            return "over"
        chance = self.chance_over(purchase)
        if chance is None:
            return None
        warn = self.forecaster.warn_at
        return "likely" if chance >= warn else "unlikely" if chance <= 1 - warn else "unsure"

    def shown(self, purchase: float = 0) -> float | None:
        """The chance as the app says it: certain only once the budget is exceeded."""
        chance = self.chance_over(purchase)
        if chance is None:
            return None
        return 1.0 if self.level(purchase) == "over" else shown_chance(chance, self.forecaster.warn_at)

    def expected(self, purchase: float = 0) -> MonthExpectation | None:
        if self.rest is None:
            return None
        low, middle, high = (round(self.room.spent_vnd + purchase + float(self.rest[i])) for i in (LOW, MIDDLE, HIGH))
        return MonthExpectation(predicted_vnd=middle, low_vnd=low, high_vnd=high,
                                level=self.level(purchase), chance_over=self.shown(purchase))


def read_view(conn: sqlite3.Connection, user: User, now: datetime, forecaster: MonthForecaster | None) -> MonthView:
    today, start = day_and_start(conn, user, now)
    payments = read_payments(conn, user.user_id, today)
    bills = find_bills(payments, read_decisions(conn, user.user_id))
    budget = conn.execute("SELECT essential_expense_vnd+discretionary_expense_vnd FROM budgets WHERE user_id=?",
                          (user.user_id,)).fetchone()
    first = max(today.replace(day=1), start or date.min)
    due = bills_due(bills, today, (month_end(today) - today).days)
    room = spending_room(today, start, budget[0] if budget else 0, sum(p.amount for p in payments if p.day >= first),
                         sum(bill.last.amount for bill, _ in due))
    months = full_months(start, today) if start else []
    seen = month_so_far(payments, bills, months, today) if months else None
    rest = forecaster.rest(pd.DataFrame([seen.features]))[0] * seen.usual if seen and forecaster else None
    return MonthView(today, start, room, bills, payments, months, seen, rest, forecaster)


def read_log(conn: sqlite3.Connection, user_id: str) -> list[dict]:
    return [dict(row) for row in conn.execute(
        "SELECT * FROM month_outlook_log WHERE user_id=? ORDER BY as_of_date", (user_id,))]


def first_warning(rows: list[dict]) -> date | None:
    return next((date.fromisoformat(row["as_of_date"]) for row in rows if row["level"] == "likely"), None)


def month_reviews(log: list[dict], payments: list[Payment], today: date) -> list[MonthReview]:
    """Finished months, newest first. A warning counts only before the budget was exceeded."""
    months: dict[date, list[dict]] = {}
    for row in log:
        months.setdefault(date.fromisoformat(row["as_of_date"]).replace(day=1), []).append(row)
    reviews = []
    for month, rows in sorted(months.items(), reverse=True):
        if month >= today.replace(day=1) or len(rows) < FOLLOWED_DAYS:
            continue
        budget, total, over_on = rows[-1]["budget_vnd"], 0, None
        for payment in sorted(payments, key=lambda p: p.day):
            if payment.day.replace(day=1) == month:
                total += payment.amount
                if over_on is None and total > budget:
                    over_on = payment.day
        warned_on = first_warning(rows)
        if over_on is None:
            result = "calm" if warned_on is None else "false_alarm"
        else:
            result = "warned" if warned_on is not None and warned_on < over_on else "missed"
        reviews.append(MonthReview(month=month, budget_vnd=budget, total_vnd=total, warned_on=warned_on,
                                   over_on=over_on, result=result))
    return reviews[:MAX_REVIEWS]


def _store(db, user_id: str, view: MonthView, expected: MonthExpectation, log: list[dict], now: datetime) -> list[dict]:
    """Keep what the app said today. Unchanged data causes no write."""
    row = {"user_id": user_id, "as_of_date": view.today.isoformat(), "model_version": view.forecaster.version,
           "budget_vnd": view.room.budget_vnd, "spent_vnd": view.room.spent_vnd, "predicted_vnd": expected.predicted_vnd,
           "low_vnd": expected.low_vnd, "high_vnd": expected.high_vnd, "chance_over": view.chance_over(), "level": expected.level}
    previous = next((old for old in log if old["as_of_date"] == row["as_of_date"]), None)
    if previous is None or any(previous[key] != value for key, value in row.items()):
        values = {**row, "created_at": now.astimezone(VN_TZ).isoformat()}
        updates = ",".join(f"{key}=excluded.{key}" for key in values if key not in ("user_id", "as_of_date"))
        try:
            with db.connect() as conn, conn:
                conn.execute(f"INSERT INTO month_outlook_log({','.join(values)}) VALUES ({','.join('?' * len(values))}) "
                             f"ON CONFLICT(user_id,as_of_date) DO UPDATE SET {updates}", tuple(values.values()))
        except sqlite3.OperationalError:
            # A busy database must not hide a result that was already computed.
            logger.warning("Could not store the month outlook", exc_info=True)
    return [*(old for old in log if old["as_of_date"] != row["as_of_date"]), row]


def month_outlook(db, user: User, forecaster: MonthForecaster | None, now: datetime) -> MonthOutlook:
    with db.connect() as conn, conn:
        conn.execute("BEGIN")
        view = read_view(conn, user, now, forecaster)
        log = read_log(conn, user.user_id)
    expected, first = view.expected(), view.today.replace(day=1)
    # Demo accounts live in the past, so nothing they see was said before the fact.
    if expected is not None and expected.level is not None and user.demo_context is None:
        log = _store(db, user.user_id, view, expected, log, now)
    daily = [0] * view.today.day
    for payment in view.payments:
        if payment.day >= max(first, view.start or date.min):
            daily[payment.day.day - 1] += payment.amount
    status = ("short_history" if not view.months else "no_spending" if view.seen is None
              else "model_unavailable" if view.rest is None else "ok")
    return MonthOutlook(
        status=status, as_of_date=view.today, months_used=len(view.months), room=view.room, daily_vnd=daily,
        usual_vnd=round(view.seen.usual) if view.seen else 0,
        usual_by_now_vnd=round(view.seen.spent_by_now) if view.seen else 0, expected=expected,
        warned_on=first_warning([row for row in log if row["as_of_date"] >= first.isoformat()]),
        reviews=month_reviews(log, view.payments, view.today))


def register_month_outlook(app, current_user, bearer):
    @app.get("/forecast/month", response_model=MonthOutlook, operation_id="getMonthOutlook", tags=["ML"],
             responses={status: {"model": ErrorResponse} for status in (401, 403)}, dependencies=[Depends(bearer)])
    def outlook(request: Request, response: Response, owner=Depends(current_user)) -> MonthOutlook:
        response.headers["Cache-Control"] = "no-store"
        return month_outlook(app.state.db, owner.user, request.app.state.month_forecaster, app.state.clock.now())
