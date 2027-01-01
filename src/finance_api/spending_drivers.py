"""Explain observed changes in spending for comparable calendar-month prefixes."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
import re
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from finance_ml.models.categorization import normalize_content
from .models import StrictModel
from .budget_context import day_and_start
from .reporting import InvalidStatsPeriod
from .reporting_models import Period


class DriverFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of_date: date | None = None

    @field_validator("as_of_date", mode="before")
    @classmethod
    def calendar_day(cls, raw):
        if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
            raise ValueError("Expected YYYY-MM-DD")
        return date.fromisoformat(raw)


class SpendingSignal(StrictModel):
    level: Literal["insufficient", "normal", "elevated", "unusual"]
    history_count: int
    z_score: float | None


class SpendingChange(StrictModel):
    previous_vnd: int
    current_vnd: int
    delta_vnd: int
    change_percent: float | None
    previous_count: int
    current_count: int
    previous_average_vnd: int | None
    current_average_vnd: int | None
    frequency_vnd: int | None
    average_effect_vnd: int | None
    pending_count: int
    anomaly: SpendingSignal


class SpendingEvidence(StrictModel):
    service: str | None
    previous_ids: list[str]
    current_ids: list[str]


class CategoryDriver(SpendingChange):
    category: str
    evidence: list[SpendingEvidence]


class DailySpending(StrictModel):
    previous: list[int]
    current: list[int]


class SpendingDrivers(StrictModel):
    as_of_date: date
    current_period: Period
    previous_period: Period
    comparison_ready: bool
    summary: SpendingChange
    daily_totals: DailySpending
    drivers: list[CategoryDriver]
    revision: str


def signal(current: int, previous: int, history: list[int]) -> SpendingSignal:
    count = len(history)
    if count == 6:
        centre = median(history)
        mad = median(abs(value - centre) for value in history)
        if mad:
            z = 0.67449 * (current - centre) / mad
            level = "normal"
            if current > previous:
                if z >= 3.5:
                    level = "unusual"
                elif z >= 2:
                    level = "elevated"
            return SpendingSignal(level=level, history_count=count, z_score=z)
    return SpendingSignal(level="insufficient", history_count=count, z_score=None)


def change(before, after, history):
    n0, n1 = len(before), len(after)
    a, b = (sum(r["amount_vnd"] for r in group) for group in (before, after))
    frequency = None
    if n0 and n1:
        # Split the interaction evenly. Round once and allocate the residual to the other part.
        frequency = round((n1 - n0) * (Fraction(a, n0) + Fraction(b, n1)) / 2)
    return dict(previous_vnd=a, current_vnd=b, delta_vnd=b-a,
                change_percent=(b-a)*100/a if a else None,
                previous_count=n0, current_count=n1,
                previous_average_vnd=round(Fraction(a, n0)) if n0 else None,
                current_average_vnd=round(Fraction(b, n1)) if n1 else None,
                frequency_vnd=frequency, average_effect_vnd=b-a-frequency if frequency is not None else None,
                pending_count=sum(bool(r["needs_review"]) for group in (before, after) for r in group),
                anomaly=signal(b, a, history))


_SERVICES = {"grabfood": "GrabFood", "shopeefood": "ShopeeFood", "befood": "beFood"}
_FOOD = re.compile(r"\b(?:grab|shopee|be) ?food\b")


def service(row):
    if row["category"] != "food" or row["needs_review"]:
        return None
    matches = {token.replace(" ", "") for field in ("note", "provider_content")
               for token in _FOOD.findall(normalize_content(row[field] or ""))}
    return _SERVICES[matches.pop()] if len(matches) == 1 else None


def evidence(before, after):
    groups = {}
    for rows, field in ((before, "previous_ids"), (after, "current_ids")):
        for row in rows:
            name = service(row)
            if name not in groups:
                groups[name] = dict(service=name, previous_ids=[], current_ids=[])
            groups[name][field].append(row["transaction_id"])
    return list(groups.values())


def windows(day, tracked):
    current = day.replace(day=1)
    if current == date.min:
        raise InvalidStatsPeriod("Không có tháng trước để so sánh.")
    last = current - timedelta(days=1)
    days = min(day.day, last.day)
    previous = last.replace(day=1)
    history = []
    month = current
    for _ in range(12):
        if month == date.min or tracked is None:
            break
        month = (month - timedelta(days=1)).replace(day=1)
        if month < tracked:
            break
        if monthrange(month.year, month.month)[1] >= days:
            history.append(month)
            if len(history) == 6:
                break
    return previous, current, days, history


def analyse(day, tracked, rows, revision):
    previous, current, days, history = windows(day, tracked)
    # Category totals and daily series share exactly the same expense rows.
    series = {previous: [0]*days, current: [0]*days}
    groups = defaultdict(lambda: defaultdict(list))
    amounts = defaultdict(lambda: defaultdict(int))
    categories = set()
    for row in rows:
        when = date.fromisoformat(row["timestamp"][:10])
        month = when.replace(day=1)
        if when.day > days or month > current:
            continue
        category, amount = row["category"], row["amount_vnd"]
        for key in (None, category):
            amounts[key][month] += amount
            if month in series:
                groups[key][month].append(row)
        if month in series:
            categories.add(category)
            series[month][when.day-1] += amount

    def describe(key):
        return change(groups[key][previous], groups[key][current], [amounts[key][m] for m in history])

    drivers = [CategoryDriver(category=key, **describe(key),
                              evidence=evidence(groups[key][previous], groups[key][current]))
               for key in categories]
    return SpendingDrivers(
        as_of_date=day, comparison_ready=tracked is not None and tracked <= previous,
        previous_period=Period(start_date=previous, end_date=previous.replace(day=days)),
        current_period=Period(start_date=current, end_date=current.replace(day=days)),
        daily_totals=DailySpending(previous=series[previous], current=series[current]),
        summary=SpendingChange(**describe(None)),
        drivers=sorted(drivers, key=lambda item: (-item.delta_vnd, item.category)), revision=revision)


def spending_drivers(db, owner, now, as_of):
    with db.connect() as conn, conn:
        conn.execute("BEGIN")
        today, tracked = day_and_start(conn, owner.user, now)
        day = min(today, as_of or today)
        previous, _, _, history = windows(day, tracked)
        start = history[-1] if history else previous
        revision = conn.execute("SELECT revision FROM ledger_revisions WHERE user_id=?", (owner.user_id,)).fetchone()
        rows = conn.execute("""
            SELECT t.transaction_id,t.timestamp,t.amount_vnd,t.category,t.note,d.provider_content,d.needs_review
              FROM transactions t LEFT JOIN transaction_details d USING(user_id,transaction_id)
             WHERE t.user_id=? AND t.type='expense' AND t.is_internal_transfer=0
               AND t.timestamp>=? AND t.timestamp<=?
             ORDER BY t.timestamp DESC,t.transaction_id""",
            (owner.user_id, f"{start}T00:00:00.000000+07:00", f"{day}T23:59:59.999999+07:00")).fetchall()
    return analyse(day, tracked, rows, str(revision[0] if revision else 0))
