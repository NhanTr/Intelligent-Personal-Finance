"""Advice on the home and savings screens: sums the owner can check, from their own data only."""

from collections import Counter
from datetime import date

import pytest

from finance_api.advice import savings_advice, savings_options
from finance_api.repository import public_user
from finance_api.budget_context import first_tracked_day, full_months, spending_room
from finance_ml.recurring import Payment
from personal_accounts import OPENED, add_wallet, env, spend  # noqa: F401
from test_api_auth import assert_schema


def test_history_starts_after_the_latest_active_opening_balance_or_at_the_confirmed_window(env):  # noqa: F811
    db, clock, client, sign_in = env

    def start(day=date(2026, 12, 28)):
        with db.connect() as conn:
            user = public_user(conn.execute("SELECT * FROM users WHERE user_id='alice'").fetchone())
            return first_tracked_day(conn, user, day)

    spend(db, "alice", date(2026, 12, 1), 50_000)
    assert start() is None  # Spending alone never proves a complete history.
    add_wallet(db, "alice", "cash", OPENED)
    add_wallet(db, "alice", "bank", "2026-12-13T20:01:00+07:00")
    assert start() == date(2026, 12, 14)  # 13 December was only partly tracked.
    window = {"start_date": "2026-11-01", "end_date": "2026-12-28", "confirmed": True}
    assert client.put("/tracking-window", headers=sign_in(), json=window).status_code == 200
    assert start() == start(date(2027, 1, 20)) == date(2026, 11, 1)  # Still continued by the opening balances.
    with db.connect() as conn, conn:
        conn.execute("UPDATE wallets SET opening_at='2027-01-10T00:00:00+07:00' WHERE user_id='alice'")
    assert start(date(2027, 1, 20)) == date(2027, 1, 10)  # Early January is unknown.
    with db.connect() as conn, conn:
        conn.execute("UPDATE wallets SET active=0 WHERE user_id='alice'")
    assert start(date(2027, 1, 20)) is None


def test_room_subtracts_spending_and_coming_bills():
    room = spending_room(date(2026, 6, 21), None, 9_000_000, 4_000_000, 3_000_000)
    assert (room.status, room.days_left, room.left_vnd, room.per_day_vnd) == ("ok", 10, 2_000_000, 200_000)


@pytest.mark.parametrize("today,spent,status,days,per_day", [
    (date(2026, 6, 30), 8_900_000, "ok", 1, 100_000),  # last day: all that is left is for today
    (date(2026, 6, 30), 9_000_000, "over", 1, 0),
    (date(2026, 6, 1), 0, "ok", 30, 300_000),
    (date(2026, 6, 15), 12_000_000, "over", 16, 0),
])
def test_room_at_the_edges_of_a_month(today, spent, status, days, per_day):
    room = spending_room(today, None, 9_000_000, spent, 0)
    assert (room.status, room.days_left, room.per_day_vnd) == (status, days, per_day)
    assert room.left_vnd == 9_000_000 - spent


def test_room_without_a_budget_or_with_a_month_tracked_from_the_middle():
    assert spending_room(date(2026, 6, 10), None, 0, 500_000, 0).status == "not_configured"
    # Tracked from 21 June: only ten thirtieths of the budget can be judged.
    assert spending_room(date(2026, 6, 21), date(2026, 6, 21), 9_000_000, 0, 0).budget_vnd == 3_000_000


def test_only_finished_months_tracked_from_the_first_day_count():
    assert full_months(date(2026, 1, 2), date(2026, 5, 31)) == [date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)]
    assert full_months(date(2025, 1, 1), date(2026, 1, 1))[0] == date(2025, 10, 1)  # the latest three
    assert full_months(date(2026, 1, 1), date(2026, 1, 31)) == []


def test_options_never_go_below_what_the_person_managed():
    keep, balanced, thrifty = savings_options([
        {"housing": 3_000_000, "food": 2_000_000, "shopping": 900_000}, {"housing": 3_000_000, "food": 3_000_000},
        {"housing": 3_300_000, "food": 4_000_000, "shopping": 900_000}])
    assert [(o.essential_vnd, o.optional_vnd) for o in (keep, balanced, thrifty)] == [
        (6_100_000, 600_000), (5_600_000, 450_000), (5_100_000, 300_000)]
    # Rent is never cut. Shopping was zero once, but nobody is told to stop entirely.
    assert [(row.category, row.usual_vnd, row.planned_vnd) for row in thrifty.categories] == [
        ("food", 3_000_000, 2_000_000), ("shopping", 600_000, 300_000)]


def month_of(month, essential, optional):
    return [Payment(f"e{month}", date(2026, month, 5), essential, "housing"), Payment(f"o{month}", date(2026, month, 9), optional, "shopping")]


def test_plan_uses_real_averages_and_recommends_only_what_saves_money():
    payments = month_of(1, 4_000_000, 3_000_000) + month_of(2, 4_000_000, 1_000_000) + month_of(3, 4_000_000, 2_000_000)
    payments += month_of(4, 90_000_000, 90_000_000)  # the current month is not finished
    incomes = [(date(2026, month, 1), 8_000_000) for month in (1, 2, 3, 4)]
    today = date(2026, 4, 20)
    plan = savings_advice(date(2026, 1, 1), today, incomes, payments)
    assert (plan.status, plan.months_used, plan.income_vnd) == ("ready", 3, 8_000_000)
    assert {option.essential_vnd for option in plan.options} == {4_000_000}
    assert [option.optional_vnd for option in plan.options] == [2_000_000, 1_500_000, 1_000_000]
    assert plan.recommended == "balanced"
    tight = [(day, 5_300_000) for day, _ in incomes]
    assert savings_advice(date(2026, 1, 1), today, tight, payments).recommended == "thrifty"
    hopeless = [(day, 4_500_000) for day, _ in incomes]
    assert savings_advice(date(2026, 1, 1), today, hopeless, payments).recommended is None
    assert savings_advice(date(2026, 1, 1), today, [], payments).status == "no_income"
    assert savings_advice(date(2026, 2, 1), today, incomes, payments).status == "short_history"
    assert savings_advice(None, today, incomes, payments).status == "short_history"


def test_today_over_http_is_private_and_follows_the_ledger(env):  # noqa: F811
    db, clock, client, sign_in = env
    clock.on(date(2027, 1, 22))
    add_wallet(db, "alice", "cash", OPENED)
    for day, name in ((date(2026, 11, 28), "a"), (date(2026, 12, 28), "b")):
        spend(db, "alice", day, 3_000_000, name)
    spend(db, "alice", date(2027, 1, 10), 1_000_000)
    with db.connect() as conn, conn:
        conn.execute("UPDATE transactions SET category='housing', note='Tien nha' WHERE amount_vnd=3000000")
    headers = sign_in()
    other = sign_in("bob")
    assert client.put("/budget", headers=headers, json={
        "monthly_income_vnd": 12_000_000, "essential_expense_vnd": 6_000_000, "discretionary_expense_vnd": 3_000_000,
        "target_vnd": 0, "current_savings_vnd": 0}).status_code == 200
    reply = client.get("/advice/today", headers=headers)
    assert reply.status_code == 200, reply.text
    assert_schema(reply, "TodayAdvice")
    data = reply.json()
    assert "month" not in data
    assert data["bills"] == [{"label": "Tien nha", "category": "housing", "amount_vnd": 3_000_000, "due_date": "2027-01-28"}]
    assert data["room"] == {"status": "ok", "days_left": 10, "budget_vnd": 9_000_000, "spent_vnd": 1_000_000,
                            "bills_vnd": 3_000_000, "left_vnd": 5_000_000, "per_day_vnd": 500_000}
    nothing = client.get("/advice/today", headers=other).json()
    assert nothing["bills"] == [] and nothing["room"]["status"] == "not_configured" and nothing["room"]["spent_vnd"] == 0
    saving = client.get("/advice/savings", headers=headers)
    assert_schema(saving, "SavingsAdvice")
    assert saving.json()["status"] == "short_history"
    assert client.get("/advice/today").status_code == 401 and client.get("/advice/savings").status_code == 401
