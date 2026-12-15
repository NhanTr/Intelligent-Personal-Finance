"""Owner-scoped reporting snapshots and atomic monthly assumption storage."""

from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from typing import Any

from finance_ml.schema import VN_TZ
from .db import Database
from .reporting_models import BudgetInput, StatsFilters
from .repository import CurrentUser


class InvalidStatsPeriod(ValueError):
    """The preceding equal-length period cannot fit in the calendar domain."""


def preceding_period(start: date, end: date) -> tuple[date, date]:
    try:
        return start - timedelta(days=(end - start).days + 1), start - timedelta(days=1)
    except OverflowError as exc:
        raise InvalidStatsPeriod("Kỳ trước cùng độ dài nằm ngoài miền ngày hỗ trợ.") from exc


def spending_change(previous: int, current: int) -> dict:
    if previous:
        return {"change_percent": (current - previous) * 100 / previous, "status": "comparable"}
    return {"change_percent": None, "status": "new_spending" if current else "no_previous_spending"}


def aggregate_statistics(user_id: str, start: date, end: date,
                         rows: Iterable[Mapping[str, Any]]) -> dict:
    """Aggregate exact integer VND; rows cover the current and previous periods."""
    previous_start, previous_end = preceding_period(start, end)
    week = start - timedelta(days=start.weekday())
    weeks = {}
    while week <= end:
        weeks[week] = {"week_start_date": week, "income_vnd": 0, "expense_vnd": 0}
        if (end - week).days < 7:
            break
        week += timedelta(days=7)

    income, expense = 0, 0
    current_categories, previous_categories = {}, {}
    for row in rows:
        if row["is_internal_transfer"]:
            continue
        day = date.fromisoformat(row["timestamp"][:10])
        amount, category = row["amount_vnd"], row["category"]
        if start <= day <= end:
            weekly = weeks[day - timedelta(days=day.weekday())]
            if row["type"] == "income":
                income += amount
                weekly["income_vnd"] += amount
            else:
                expense += amount
                weekly["expense_vnd"] += amount
                current_categories[category] = current_categories.get(category, 0) + amount
        elif previous_start <= day <= previous_end and row["type"] == "expense":
            previous_categories[category] = previous_categories.get(category, 0) + amount

    changes = []
    for category in sorted(current_categories.keys() | previous_categories.keys()):
        previous, current = previous_categories.get(category, 0), current_categories.get(category, 0)
        changes.append({"category": category, "previous_expense_vnd": previous,
                        "current_expense_vnd": current, **spending_change(previous, current),
                        "is_strong_increase": previous > 0 and (current - previous) * 100 >= previous * 20})
    previous_expense = sum(previous_categories.values())
    return {
        "user_id": user_id, "unit": "VND", "period": {"start_date": start, "end_date": end},
        "totals": {"income_vnd": income, "expense_vnd": expense, "balance_vnd": income - expense},
        "categories": [{"category": category, "expense_vnd": amount, "share": amount / expense if expense else 0.0}
                       for category, amount in sorted(current_categories.items())],
        "weeks": list(weeks.values()),
        "comparison": {"previous_period": {"start_date": previous_start, "end_date": previous_end},
                       "previous_expense_vnd": previous_expense, "current_expense_vnd": expense,
                       **spending_change(previous_expense, expense), "categories": changes},
    }


class OwnedReports:
    def __init__(self, db: Database, owner: CurrentUser):
        self.db = db
        self.owner = owner

    def statistics(self, filters: StatsFilters) -> dict:
        with self.db.connect() as conn, conn:
            # Resolve the default range and read both periods from one snapshot.
            conn.execute("BEGIN")
            start, end = filters.start_date, filters.end_date
            if start is None:
                bounds = conn.execute("SELECT min(timestamp), max(timestamp) FROM transactions WHERE user_id=?",
                                      (self.owner.user_id,)).fetchone()
                if bounds[0] is None:
                    return {"user_id": self.owner.user_id, "unit": "VND",
                            "period": {"start_date": None, "end_date": None},
                            "totals": {"income_vnd": 0, "expense_vnd": 0, "balance_vnd": 0},
                            "categories": [], "weeks": [], "comparison": None}
                start, end = date.fromisoformat(bounds[0][:10]), date.fromisoformat(bounds[1][:10])
            previous_start, _ = preceding_period(start, end)
            rows = conn.execute("""SELECT timestamp,type,amount_vnd,category,is_internal_transfer
                                   FROM transactions WHERE user_id=? AND timestamp>=? AND timestamp<=?""", (
                self.owner.user_id, f"{previous_start.isoformat()}T00:00:00.000000+07:00",
                f"{end.isoformat()}T23:59:59.999999+07:00")).fetchall()
        return aggregate_statistics(self.owner.user_id, start, end, rows)

    def get_budget(self) -> dict:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM budgets WHERE user_id=?", (self.owner.user_id,)).fetchone()
        if row is None:
            return {"status": "not_configured", "budget": None}
        budget = dict(row)
        budget["updated_at"] = datetime.fromisoformat(budget["updated_at"])
        return {"status": "configured", "budget": budget}

    def set_budget(self, payload: BudgetInput, now: datetime) -> dict:
        updated_at = now.astimezone(VN_TZ)
        with self.db.connect() as conn, conn:
            conn.execute("""INSERT INTO budgets
                (user_id,monthly_income_vnd,essential_expense_vnd,discretionary_expense_vnd,
                 target_vnd,current_savings_vnd,updated_at) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                monthly_income_vnd=excluded.monthly_income_vnd,
                essential_expense_vnd=excluded.essential_expense_vnd,
                discretionary_expense_vnd=excluded.discretionary_expense_vnd,
                target_vnd=excluded.target_vnd,current_savings_vnd=excluded.current_savings_vnd,
                updated_at=excluded.updated_at""", (
                self.owner.user_id, payload.monthly_income_vnd, payload.essential_expense_vnd,
                payload.discretionary_expense_vnd, payload.target_vnd, payload.current_savings_vnd,
                updated_at.isoformat()))
        return {"status": "configured", "budget": {**payload.model_dump(),
                "user_id": self.owner.user_id, "updated_at": updated_at}}
