"""Sample Vietnamese spenders by income fifth and by urban or rural area.

How much each group spends, and on what, comes from the household living standards survey of the
National Statistics Office (KSMS 2024, `data/reference/ksms_2024.csv`, every number with its table
and page). The survey says nothing about days, so the daily rhythm comes from aggregate measurements
of real card payments (`data/reference/spending_rhythm.json`).

This is simulated data. It can look like the survey and still say nothing about how well a forecast
works for a real Vietnamese person. `scripts/validate_vietnam.py` states what was checked.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
import pandas as pd

from finance_ml.data.population import DAILY_COLUMNS
from finance_ml.recurring import Payment
from finance_ml.schema import ESSENTIAL_CATEGORIES

REFERENCE = Path(__file__).resolve().parents[3] / "data/reference"
AREAS = ("urban", "rural")
QUINTILES = tuple(f"quintile_{i}" for i in range(1, 6))
GROUPS = tuple(f"{area}/{quintile}" for area in AREAS for quintile in QUINTILES)
# The survey's spending items, joined where the app or the card data cannot tell them apart.
BLOCKS = {
    "food": ("staple", "foodstuff", "eating_out", "drink_smoke"),
    "home": ("fuel", "housing_utilities"),
    "travel_phone": ("travel_communication",),
    "shopping": ("clothing", "furnishing"),
    "health": ("health",), "education": ("education",), "entertainment": ("culture",), "other": ("other",),
}
# Assumptions, not survey results: the published tables do not say who rents or who pays school fees.
RENTERS = {"urban": 0.15, "rural": 0.05}
RENT_TIMES = 5.0  # A renter's home spending next to the group's average.
FEE_PAYERS = 0.5
DAYS_PER_MONTH = 30.4
CONTENT = {"rent": "tien nha", "home": "dien nuoc", "education": "hoc phi", "food": "an uong", "transport": "di lai", "phone": "dien thoai",
           "shopping": "mua sam", "entertainment": "giai tri", "health": "thuoc", "other": "chi khac"}
CATEGORY = {"rent": "housing", "home": "utilities", "phone": "utilities"}
BILLS = ("rent", "home", "education")


@lru_cache(maxsize=1)
def survey() -> dict[tuple[str, str, str], float]:
    table = pd.read_csv(REFERENCE / "ksms_2024.csv", dtype={"table": str})
    return {(row.table, row.group, row.item): float(row.value) for row in table.itertuples()}


@lru_cache(maxsize=1)
def rhythm() -> dict:
    return json.loads((REFERENCE / "spending_rhythm.json").read_text(encoding="utf-8"))


def blocks(table: str, group: str) -> np.ndarray:
    """Spending per person and month in VND for each block, as published."""
    return np.array([sum(survey()[table, group, item] for item in items) for items in BLOCKS.values()]) * 1000


def shares_at(total: float) -> np.ndarray:
    """Spending shares expected at this total, read between the five published income groups."""
    points = [blocks("6.14", quintile) for quintile in QUINTILES]
    level = np.log([point.sum() for point in points])
    shares = np.array([point / point.sum() for point in points])
    at = np.clip(np.log(total), level[0], level[-1])
    found = np.array([np.interp(at, level, column) for column in shares.T])
    return found / found.sum()


@lru_cache(maxsize=1)
def budgets() -> dict[str, np.ndarray]:
    """VND per person and month for each of the ten groups and each block.

    Group totals (table 6.7) are published. The split into blocks is published by income and by area
    separately, so the two are combined by iterative proportional fitting.
    """
    result = {}
    for area in AREAS:
        totals = np.array([survey()["6.7", f"{area}/{quintile}", "total"] for quintile in QUINTILES]) * 1000
        table = np.array([shares_at(total) * total for total in totals])
        wanted = blocks("6.10", area)
        wanted = wanted / wanted.sum() * totals.sum()
        for _ in range(200):
            table *= wanted / table.sum(axis=0)
            table *= (totals / table.sum(axis=1))[:, None]
        result |= {f"{area}/{quintile}": row for quintile, row in zip(QUINTILES, table)}
    return result


@lru_cache(maxsize=None)
def _amount_steps(kind: str) -> np.ndarray:
    """How far one payment is from the person's usual one (log scale), at evenly spaced ranks."""
    return np.array(rhythm()["kinds"][kind]["amount_steps"])


def _amount_noise(rng: np.random.Generator, kind: str, size: int, spread: float) -> np.ndarray:
    """Factors with mean one, drawn from the payments of real people; `spread` is this person's own."""
    steps = _amount_steps(kind) * spread
    ranks = np.linspace(0, 1, len(steps))
    mean = np.exp(np.interp(np.linspace(0, 1, 2001), ranks, steps)).mean()
    return np.exp(np.interp(rng.random(size), ranks, steps)) / mean


def _around_one(rng: np.random.Generator, sd: float) -> float:
    return float(np.exp(rng.normal(-sd * sd / 2, sd)))


def activity(rng: np.random.Generator, n_days: int) -> np.ndarray:
    """Busy and quiet weeks: one part fades within weeks, the other within months."""
    weeks, parts = n_days // 7 + 2, []
    spread = _around_one(rng, rhythm()["activity"]["person_sd"])
    for part in rhythm()["activity"]["parts"]:
        sd, keep = part["sd"] * spread, part["keep"]
        level = np.empty(weeks)
        level[0] = rng.normal(0, sd)
        for week in range(1, weeks):
            level[week] = keep * level[week - 1] + rng.normal(0, sd * np.sqrt(1 - keep * keep))
        parts.append(level - sd * sd / 2)
    return np.repeat(np.exp(sum(parts)), 7)[int(rng.integers(0, 7)):][:n_days]


def everyday_payments(rng: np.random.Generator, budget: dict[str, float], start: date, n_days: int) -> list[tuple[int, str, float]]:
    """(day, kind, amount) of everyday payments; `budget` is the group's average spending per month."""
    weekday = (np.arange(n_days) + start.weekday()) % 7
    busy = activity(rng, n_days) * np.array(rhythm()["weekday_payments"])[weekday]
    size_by_day = np.array(rhythm()["weekday_amount"])[weekday]
    total, result = sum(budget.values()), []
    spread = _around_one(rng, rhythm()["amount_spread_sd"])
    # Who pays more than others for food usually pays more for everything.
    level = _around_one(rng, rhythm()["person_size_sd"])
    for kind, amount in budget.items():
        facts = rhythm()["kinds"][kind]
        # A group that spends a larger part on something pays for it both more often and in larger amounts.
        rate = facts["per_month"] * (amount / total / facts["share"]) ** facts["frequency_part"]
        mean = amount / rate * level * _around_one(rng, facts["size_sd"])
        count = rng.poisson(rate * _around_one(rng, facts["rate_sd"]) / DAYS_PER_MONTH * busy)
        days = np.repeat(np.arange(n_days), count)
        noise = _amount_noise(rng, kind, len(days), spread)
        result += [(int(day), kind, float(value)) for day, value in zip(days, mean * noise * size_by_day[days])]
    return result


def monthly_bills(rng: np.random.Generator, area: str, home: float, education: float, start: date, n_days: int) -> list[tuple[int, str, float]]:
    renter, pays_fees = rng.random() < RENTERS[area], rng.random() < FEE_PAYERS
    usual = (1 - RENTERS[area] * RENT_TIMES) / (1 - RENTERS[area])  # Keeps the group's average home spending.
    bills = [("home", home * usual * _around_one(rng, 0.3), 0.12)]
    if renter:
        bills.append(("rent", home * (RENT_TIMES - usual) * _around_one(rng, 0.2), 0.0))
    if pays_fees:
        bills.append(("education", education / FEE_PAYERS * _around_one(rng, 0.5), 0.05))
    result = []
    for kind, amount, change in bills:
        due = int(rng.integers(1, 29))
        for offset in range(n_days):
            day = start + timedelta(days=offset)
            if day.day == min(due, calendar.monthrange(day.year, day.month)[1]):
                result.append((offset, kind, amount * float(rng.uniform(1 - change, 1 + change))))
    return result


def split_budget(budget: np.ndarray) -> tuple[dict[str, float], float, float]:
    """Everyday kinds of payment, then the two blocks that are paid as monthly bills."""
    by_block = dict(zip(BLOCKS, budget))
    phone = rhythm()["phone_part"]
    everyday = {"food": by_block["food"], "transport": by_block["travel_phone"] * (1 - phone), "phone": by_block["travel_phone"] * phone,
                "shopping": by_block["shopping"], "health": by_block["health"], "entertainment": by_block["entertainment"],
                "other": by_block["other"]}
    return everyday, by_block["home"], by_block["education"]


BLOCK_OF = {"food": "food", "home": "home", "rent": "home", "transport": "travel_phone", "phone": "travel_phone", "shopping": "shopping",
            "health": "health", "education": "education", "entertainment": "entertainment", "other": "other"}


def simulate_group(seed: list[int], budget: np.ndarray, area: str, n_users: int, n_days: int, start: date) -> pd.DataFrame:
    """Payments of one group, weighted like a survey so that the group's average spending equals `budget`."""
    everyday, home, education = split_budget(budget)
    rows = []
    for index, child in enumerate(np.random.SeedSequence(seed).spawn(n_users)):
        rng = np.random.default_rng(child)
        for day, kind, amount in (*everyday_payments(rng, everyday, start, n_days), *monthly_bills(rng, area, home, education, start, n_days)):
            rows.append((index, day, kind, amount))
    frame = pd.DataFrame(rows, columns=["person", "day", "kind", "amount"])
    frame["block"] = frame["kind"].map(BLOCK_OF)
    wanted = dict(zip(BLOCKS, budget * n_users * n_days / DAYS_PER_MONTH))
    frame["amount"] *= frame["block"].map(wanted) / frame.groupby("block")["amount"].transform("sum")
    frame["amount"] = np.maximum(1_000.0, (frame["amount"] / 1000).round() * 1000)
    return frame.sort_values(["person", "day"], kind="mergesort").reset_index(drop=True)


def simulate_vietnam(seed: int, n_users: int, n_days: int, start: date) -> tuple[pd.DataFrame, dict[str, list[Payment]]]:
    """`n_users` people in each of the ten groups, in the shape of `population.simulate_payments`."""
    daily, payments = [], {}
    for number, (group, budget) in enumerate(budgets().items()):
        frame = simulate_group([seed, number], budget, group.split("/")[0], n_users, n_days, start)
        days = [start + timedelta(days=offset) for offset in range(n_days)]
        for person, own in frame.groupby("person"):
            user = f"vn_{group.replace('/quintile_', '_')}_{seed}_{person:04d}"
            at, amount = own["day"].to_numpy(), own["amount"].to_numpy()
            category = own["kind"].map(lambda kind: CATEGORY.get(kind, kind))
            essential = category.isin(ESSENTIAL_CATEGORIES).to_numpy()
            daily.append(pd.DataFrame({
                "user_id": user, "date": days, "total_expense_vnd": np.bincount(at, amount, n_days),
                "tx_count": np.bincount(at, None, n_days), "essential_expense_vnd": np.bincount(at, amount * essential, n_days)}))
            payments[user] = [Payment(f"{day:04d}-{i}", days[day], float(value), name, CONTENT[kind])
                              for i, (day, value, name, kind) in enumerate(zip(at, amount, category, own["kind"]))]
    return pd.concat(daily, ignore_index=True)[DAILY_COLUMNS], payments
