"""Turn the owner's own numbers into the next step: what is left to spend, and a savings plan.

Apart from the expected month total, nothing here is a model: each number is a sum the owner can
check by hand, built on the bills found by `recurring.py` and the budget they chose. Applying a
plan is always their decision.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Literal

from fastapi import Depends, Request, Response
from pydantic import Field

from finance_ml.models.personal_forecast import HORIZON, bills_due
from finance_ml.schema import ESSENTIAL_CATEGORIES

from .ml_service import OwnedMl
from .models import CategoryCode, ErrorResponse, StrictModel
from .month_outlook import MonthExpectation, SpendingRoom, day_and_start, full_months, read_view
from .recurring import read_payments

MONTHS = 3
# Spending a person can change from one month to the next. Rent, bills, health and school are left alone.
FLEXIBLE = ("food", "transport", "shopping", "entertainment")
DEEPEST_CUT = 0.5


class UpcomingBill(StrictModel):
    label: str
    category: CategoryCode
    amount_vnd: int = Field(gt=0)
    due_date: date


class TodayAdvice(StrictModel):
    as_of_date: date
    room: SpendingRoom
    month: MonthExpectation | None = None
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


def read_incomes(conn, user_id: str, until: date) -> list[tuple[date, int, str]]:
    """Day, amount and category of everything received."""
    rows = conn.execute("SELECT timestamp,amount_vnd,category FROM transactions WHERE user_id=? AND type='income' "
                        "AND is_internal_transfer=0", (user_id,))
    incomes = [(date.fromisoformat(row["timestamp"][:10]), row["amount_vnd"], row["category"]) for row in rows]
    return [income for income in incomes if income[0] <= until]


def register_advice(app, current_user, bearer):
    errors = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}}

    @app.get("/advice/today", response_model=TodayAdvice, operation_id="getTodayAdvice", tags=["ML"],
             responses=errors, dependencies=[Depends(bearer)])
    def today_advice(request: Request, response: Response, owner=Depends(current_user)) -> TodayAdvice:
        response.headers["Cache-Control"] = "no-store"
        with app.state.db.connect() as conn:
            view = read_view(conn, owner.user, app.state.clock.now(), request.app.state.month_forecaster)
            uncategorized = conn.execute("SELECT COUNT(*) FROM transaction_details WHERE user_id=? AND needs_review=1",
                                         (owner.user_id,)).fetchone()[0]
            answered = {row[0] for row in conn.execute("SELECT transaction_id FROM anomaly_feedback WHERE user_id=?",
                                                       (owner.user_id,))}
        found, _ = OwnedMl(app.state.db, owner, request.app.state.ml_bundle).anomalies(None)
        return TodayAdvice(
            as_of_date=view.today, room=view.room, month=view.expected(),
            bills=[UpcomingBill(label=bill.last.content.strip(), category=bill.last.category, amount_vnd=bill.last.amount,
                                due_date=day) for bill, day in bills_due(view.bills, view.today, HORIZON)],
            uncategorized=uncategorized,
            alerts=sum(item.is_anomaly and item.review_group == "review" and item.transaction_id not in answered
                       and item.risk_alert_id is None
                       for item in found.items),
            bill_questions=sum(bill.status == "suggested" and bill.active(view.today) for bill in view.bills))

    @app.get("/advice/savings", response_model=SavingsAdvice, operation_id="getSavingsAdvice", tags=["ML"],
             responses=errors, dependencies=[Depends(bearer)])
    def plan(response: Response, owner=Depends(current_user)) -> SavingsAdvice:
        response.headers["Cache-Control"] = "no-store"
        with app.state.db.connect() as conn:
            today, start = day_and_start(conn, owner.user, app.state.clock.now())
            incomes = [(day, amount) for day, amount, _ in read_incomes(conn, owner.user_id, today)]
            return savings_advice(start, today, incomes, read_payments(conn, owner.user_id, today))
