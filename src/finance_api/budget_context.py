"""Tracking dates, actual spending and scheduled bills used by advice and spending comparisons."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import sqlite3
from typing import Literal

from pydantic import Field

from finance_ml.recurring import Bill, bills_due, find_bills
from finance_ml.schema import VN_TZ

from .models import StrictModel, User
from .recurring import read_decisions, read_payments, today_for

SAVINGS_MONTHS = 3


class SpendingRoom(StrictModel):
    """What is left of this month's budget after the bills that are still to come."""

    status: Literal["ok", "over", "not_configured"]
    days_left: int = Field(ge=1)
    budget_vnd: int = Field(default=0, ge=0)
    spent_vnd: int = Field(default=0, ge=0)
    bills_vnd: int = Field(default=0, ge=0)
    left_vnd: int = 0
    per_day_vnd: int = Field(default=0, ge=0)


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
    while len(months) < SAVINGS_MONTHS:
        month = (month - timedelta(days=1)).replace(day=1)
        if month < start:
            break
        months.append(month)
    return months[::-1]


def first_full_day(opening_at: str) -> date:
    moment = datetime.fromisoformat(opening_at.replace("Z", "+00:00")).astimezone(VN_TZ)
    return moment.date() if moment.time() == time.min else moment.date() + timedelta(days=1)


def first_tracked_day(conn: sqlite3.Connection, user: User, today: date) -> date | None:
    """The confirmed window, else the last opening balance entered. Never guessed from the transactions."""
    opened = max((first_full_day(row["opening_at"]) for row in conn.execute(
        "SELECT opening_at FROM wallets WHERE user_id=? AND active=1 AND opening_at IS NOT NULL", (user.user_id,))), default=None)
    window = user.tracking_window
    if window is None or today < window.start_date:
        return opened
    # A finished window still counts when the opening balances carry on without a gap.
    continues = opened is not None and opened <= window.end_date + timedelta(days=1)
    return window.start_date if today <= window.end_date or continues else opened


def day_and_start(conn: sqlite3.Connection, user: User, now: datetime) -> tuple[date, date | None]:
    """Today for this account, and the first day it tracked everything."""
    today = today_for(user, now)
    if user.demo_context:
        return today, user.tracking_window.start_date
    return today, first_tracked_day(conn, user, today)


@dataclass(frozen=True)
class BudgetView:
    today: date
    room: SpendingRoom
    bills: list[Bill]


def read_view(conn: sqlite3.Connection, user: User, now: datetime) -> BudgetView:
    today, start = day_and_start(conn, user, now)
    payments = read_payments(conn, user.user_id, today)
    bills = find_bills(payments, read_decisions(conn, user.user_id))
    budget = conn.execute("SELECT essential_expense_vnd+discretionary_expense_vnd FROM budgets WHERE user_id=?",
                          (user.user_id,)).fetchone()
    first = max(today.replace(day=1), start or date.min)
    due = bills_due(bills, today, (month_end(today) - today).days)
    room = spending_room(today, start, budget[0] if budget else 0, sum(p.amount for p in payments if p.day >= first),
                         sum(bill.last.amount for bill, _ in due))
    return BudgetView(today, room, bills)
