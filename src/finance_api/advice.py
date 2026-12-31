"""Turn the owner's own numbers into the next step: what is left to spend, and a savings plan.

Nothing here is a model. Each number is a sum the owner can check by hand, built on the bills
found by `recurring.py` and the budget they chose. Applying a plan is always their decision.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from typing import Literal

from fastapi import Depends, Request, Response
from pydantic import Field

from finance_ml.models.personal_forecast import HORIZON, bills_due
from finance_ml.schema import ESSENTIAL_CATEGORIES

from .forecast_learning import tracking
from .ml_service import OwnedMl
from .models import CategoryCode, ErrorResponse, StrictModel
from .recurring import read_bills, read_payments, today_for

MONTHS = 3
# Spending a person can change from one month to the next. Rent, bills, health and school are left alone.
FLEXIBLE = ("food", "transport", "shopping", "entertainment")
DEEPEST_CUT = 0.5


class SpendingRoom(StrictModel):
    """What is left of this month's budget after the bills that are still to come."""

    status: Literal["ok", "over", "not_configured"]
    days_left: int = Field(ge=1)
    budget_vnd: int = Field(default=0, ge=0)
    spent_vnd: int = Field(default=0, ge=0)
    bills_vnd: int = Field(default=0, ge=0)
    left_vnd: int = 0
    per_day_vnd: int = Field(default=0, ge=0)


class UpcomingBill(StrictModel):
    label: str
    category: CategoryCode
    amount_vnd: int = Field(gt=0)
    due_date: date


class TodayAdvice(StrictModel):
    as_of_date: date
    room: SpendingRoom
    bills: list[UpcomingBill]
    uncategorized: int = Field(ge=0)
    alerts: int = Field(ge=0)
    bill_questions: int = Field(ge=0)


class CategoryPlan(StrictModel):
    category: CategoryCode
    usual_vnd: int = Field(ge=0)
    planned_vnd: int = Field(ge=0)


class SavingsOption(StrictModel):
    key: Literal["keep", "balanced", "thrifty"]
    essential_vnd: int = Field(ge=0)
    optional_vnd: int = Field(ge=0)
    categories: list[CategoryPlan]


class SavingsAdvice(StrictModel):
    status: Literal["ready", "short_history", "no_income"]
    months_used: int = Field(ge=0)
    months_required: int = MONTHS
    first_month: date | None = None
    last_month: date | None = None
    income_vnd: int = Field(default=0, ge=0)
    options: list[SavingsOption] = Field(default_factory=list)
    recommended: Literal["keep", "balanced", "thrifty"] | None = None


def thousands(value: float) -> int:
    return round(value / 1000) * 1000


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
    """Finished calendar months that were tracked from their first day, oldest first."""
    months, month = [], today.replace(day=1)
    while len(months) < MONTHS:
        month = (month - timedelta(days=1)).replace(day=1)
        if month < start:
            break
        months.append(month)
    return months[::-1]


def savings_options(monthly: list[dict[str, int]]) -> list[SavingsOption]:
    """Three levels for flexible spending, category by category.

    "Thrifty" repeats the lowest month this person already managed, never less than half of
    their usual amount. "Balanced" goes half of the way there.
    """
    names = {name for month in monthly for name in month}
    usual = {name: sum(month.get(name, 0) for month in monthly) / len(monthly) for name in names}
    lowest = {name: max(min(month.get(name, 0) for month in monthly), DEEPEST_CUT * usual[name])
              if name in FLEXIBLE else usual[name] for name in names}

    def option(key: str, share: float) -> SavingsOption:
        planned = {name: thousands(usual[name] + (lowest[name] - usual[name]) * share) for name in names}
        essential = sum(amount for name, amount in planned.items() if name in ESSENTIAL_CATEGORIES)
        flexible = sorted((name for name in names if name in FLEXIBLE), key=lambda name: usual[name], reverse=True)
        return SavingsOption(key=key, essential_vnd=essential, optional_vnd=sum(planned.values()) - essential, categories=[
            CategoryPlan(category=name, usual_vnd=thousands(usual[name]), planned_vnd=planned[name]) for name in flexible])

    return [option("keep", 0), option("balanced", 0.5), option("thrifty", 1)]


def savings_advice(start: date | None, today: date, incomes: list[tuple[date, int]], payments: list) -> SavingsAdvice:
    months = full_months(start, today) if start else []
    if len(months) < MONTHS:
        return SavingsAdvice(status="short_history", months_used=len(months))
    used = {"months_used": len(months), "first_month": months[0], "last_month": months[-1]}
    income = thousands(sum(amount for day, amount in incomes if day.replace(day=1) in months) / len(months))
    if income <= 0:
        return SavingsAdvice(status="no_income", **used)
    monthly = {month: defaultdict(int) for month in months}
    for payment in payments:
        month = payment.day.replace(day=1)
        if month in monthly:
            monthly[month][payment.category] += payment.amount
    options = savings_options(list(monthly.values()))
    # The middle one is realistic: it asks for half of what this person already managed.
    possible = [option.key for option in options[1:] if income > option.essential_vnd + option.optional_vnd]
    return SavingsAdvice(status="ready", income_vnd=income, options=options,
                         recommended=possible[0] if possible else None, **used)


def register_advice(app, current_user, bearer):
    errors = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}}

    def read(conn, owner):
        today = today_for(owner.user, app.state.clock.now())
        window = owner.user.tracking_window
        start = window.start_date if owner.user.demo_context else tracking(conn, owner.user_id, window, today, today)[0]
        return today, start

    @app.get("/advice/today", response_model=TodayAdvice, operation_id="getTodayAdvice", tags=["ML"],
             responses=errors, dependencies=[Depends(bearer)])
    def today_advice(request: Request, response: Response, owner=Depends(current_user)) -> TodayAdvice:
        response.headers["Cache-Control"] = "no-store"
        with app.state.db.connect() as conn:
            today, start = read(conn, owner)
            bills = read_bills(conn, owner.user_id, today)
            first = max(today.replace(day=1), start or today.replace(day=1))
            spent = sum(p.amount for p in read_payments(conn, owner.user_id, today) if p.day >= first)
            budget = conn.execute("SELECT essential_expense_vnd+discretionary_expense_vnd FROM budgets WHERE user_id=?",
                                  (owner.user_id,)).fetchone()
            uncategorized = conn.execute("SELECT COUNT(*) FROM transaction_details WHERE user_id=? AND needs_review=1",
                                         (owner.user_id,)).fetchone()[0]
            answered = {row[0] for row in conn.execute("SELECT transaction_id FROM anomaly_feedback WHERE user_id=?",
                                                       (owner.user_id,))}
        until = month_end(today)
        due = bills_due(bills, today, max(HORIZON, (until - today).days))
        found, _ = OwnedMl(app.state.db, owner, request.app.state.ml_bundle).anomalies(None)
        return TodayAdvice(
            as_of_date=today,
            room=spending_room(today, start, budget[0] if budget else 0, spent,
                               sum(bill.last.amount for bill, day in due if day <= until)),
            bills=[UpcomingBill(label=bill.last.content.strip(), category=bill.last.category, amount_vnd=bill.last.amount,
                                due_date=day) for bill, day in due if day <= today + timedelta(days=HORIZON)],
            uncategorized=uncategorized,
            alerts=sum(item.is_anomaly and item.review_group == "review" and item.transaction_id not in answered
                       for item in found.items),
            bill_questions=sum(bill.status == "suggested" and bill.active(today) for bill in bills))

    @app.get("/advice/savings", response_model=SavingsAdvice, operation_id="getSavingsAdvice", tags=["ML"],
             responses=errors, dependencies=[Depends(bearer)])
    def plan(response: Response, owner=Depends(current_user)) -> SavingsAdvice:
        response.headers["Cache-Control"] = "no-store"
        with app.state.db.connect() as conn:
            today, start = read(conn, owner)
            incomes = [(date.fromisoformat(row["timestamp"][:10]), row["amount_vnd"]) for row in conn.execute(
                "SELECT timestamp,amount_vnd FROM transactions WHERE user_id=? AND type='income' AND is_internal_transfer=0",
                (owner.user_id,))]
            return savings_advice(start, today, incomes, read_payments(conn, owner.user_id, today))
