"""The month outlook over HTTP: what is said, what is stored, and what happened afterwards."""

from datetime import date, datetime, timedelta, timezone
import sqlite3
from types import SimpleNamespace

import numpy as np

from finance_api import db as schema
from finance_api.db import Database
from finance_api.month_outlook import (
    MonthView, first_tracked_day, month_reviews, read_view, record_daily_outlooks, shown_chance, spending_room,
)
from finance_api.repository import public_user
from finance_ml.models.month_outlook import LEVELS, MonthForecaster, warning_level
from finance_ml.recurring import Payment
from test_api_auth import assert_schema
from personal_accounts import OPENED, add_wallet, env, spend  # noqa: F401

BUDGET = {"monthly_income_vnd": 9_000_000, "essential_expense_vnd": 2_000_000, "discretionary_expense_vnd": 1_500_000,
          "target_vnd": 0, "current_savings_vnd": 0}


def fill(db, first=date(2026, 12, 1), last=date(2027, 1, 12), amount=100_000):
    while first <= last:
        spend(db, "alice", first, amount + first.day % 5 * 10_000)
        first += timedelta(days=1)


def outlook(client, headers):
    reply = client.get("/forecast/month", headers=headers)
    assert reply.status_code == 200, reply.text
    assert reply.headers["Cache-Control"] == "no-store"
    assert_schema(reply, "MonthOutlook")
    return reply.json()


def log(db):
    with db.connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM month_outlook_log ORDER BY user_id,as_of_date")]


def test_first_month_only_shows_sums(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db, last=date(2026, 12, 20))
    clock.on(date(2026, 12, 20))
    headers = sign_in()
    client.put("/budget", headers=headers, json=BUDGET)
    data = outlook(client, headers)
    assert (data["status"], data["months_used"], data["expected"]) == ("short_history", 0, None)
    assert data["room"]["spent_vnd"] == sum(data["daily_vnd"]) and len(data["daily_vnd"]) == 20
    assert log(db) == []


def test_outlook_is_private_and_matches_the_home_card(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2027, 1, 12))
    headers = sign_in()
    client.put("/budget", headers=headers, json=BUDGET)
    data = outlook(client, headers)
    expected, room = data["expected"], data["room"]
    assert (data["status"], data["months_used"], data["as_of_date"]) == ("ok", 1, "2027-01-12")
    assert room["spent_vnd"] <= expected["low_vnd"] <= expected["predicted_vnd"] <= expected["high_vnd"]
    assert expected["level"] in ("likely", "unsure", "unlikely") and 0 < expected["chance_over"] < 1
    assert data["usual_vnd"] == sum(100_000 + day % 5 * 10_000 for day in range(1, 32))
    today = client.get("/advice/today", headers=headers).json()
    assert today["month"] == expected and today["room"] == room
    other = sign_in("bob")
    assert outlook(client, other)["status"] == "short_history"
    assert client.get("/forecast/month").status_code == 401


def test_without_a_budget_there_is_a_total_but_no_chance(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2027, 1, 12))
    headers = sign_in()
    expected = outlook(client, headers)["expected"]
    assert expected["predicted_vnd"] > 0 and expected["level"] is None and expected["chance_over"] is None
    assert log(db) == []


def test_one_row_a_day_and_over_budget_is_a_fact(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2027, 1, 12))
    headers = sign_in()
    client.put("/budget", headers=headers, json=BUDGET)
    outlook(client, headers)
    record_daily_outlooks(db, client.app.state.month_forecaster, clock.now())
    first = log(db)
    assert [(row["user_id"], row["as_of_date"]) for row in first] == [("alice", "2027-01-12")]
    spend(db, "alice", date(2027, 1, 12), 5_000_000, "big")
    data = outlook(client, headers)
    assert (data["expected"]["level"], data["expected"]["chance_over"]) == ("over", 1.0)
    later = log(db)
    assert len(later) == 1 and later[0]["level"] == "over" and later[0]["spent_vnd"] == first[0]["spent_vnd"] + 5_000_000
    clock.on(date(2027, 1, 13))
    headers = sign_in()  # the earlier session has ended
    outlook(client, headers)
    assert [row["as_of_date"] for row in log(db)] == ["2027-01-12", "2027-01-13"]


def test_a_purchase_never_lowers_the_chance(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2027, 1, 5))
    headers = sign_in()
    client.put("/budget", headers=headers, json=BUDGET)
    with db.connect() as conn:
        user = public_user(conn.execute("SELECT * FROM users WHERE user_id='alice'").fetchone())
        view = read_view(conn, user, clock.now(), client.app.state.month_forecaster)
    chances = [view.chance_over(purchase) for purchase in range(0, 6_000_000, 250_000)]
    assert chances == sorted(chances) and chances[0] < chances[-1] == 1.0
    assert view.level(6_000_000) == "over" and view.expected(1_000_000).predicted_vnd == view.expected().predicted_vnd + 1_000_000


def test_missing_model_still_shows_sums(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2027, 1, 12))
    headers = sign_in()
    client.app.state.month_forecaster = None
    data = outlook(client, headers)
    assert data["status"] == "model_unavailable" and data["expected"] is None and data["usual_vnd"] > 0


def view_of(spent, budget, rest, gives_chance=True):
    forecaster = MonthForecaster({"version": "t", "models": [], "warn_at": 0.6, "gives_chance": gives_chance})
    today = date(2026, 6, 10)
    view = MonthView(today, None, spending_room(today, None, budget, spent, 0), [], [], [], None, forecaster)
    view.__dict__["rest"] = np.array(rest, dtype=float)  # What the model would say.
    return view


def test_levels_and_a_model_that_failed_its_test():
    rest = [value * 1_000_000 for value in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)]
    assert len(rest) == len(LEVELS)
    expected = [view_of(1_000_000, budget, rest).expected() for budget in (4_000_000, 7_000_000, 10_000_000)]
    assert [item.level for item in expected] == ["likely", "unsure", "unlikely"]
    assert [item.chance_over for item in expected] == [0.8, 0.5, 0.2]
    untested = view_of(1_000_000, 4_000_000, rest, gives_chance=False).expected()
    assert (untested.level, untested.chance_over, untested.predicted_vnd) == (None, None, 7_000_000)
    assert view_of(5_000_000, 4_000_000, rest, gives_chance=False).expected().level == "over"


def test_a_warning_is_withdrawn_only_when_the_chance_clearly_drops():
    assert [warning_level(chance, 0.6, True) for chance in (0.7, 0.6, 0.59, 0.41, 0.4)] == ["likely", "likely", "watch", "watch", "unlikely"]
    assert [warning_level(chance, 0.6, False) for chance in (0.6, 0.59, 0.41, 0.4)] == ["likely", "unsure", "unsure", "unlikely"]


def test_yesterdays_warning_is_remembered_within_the_month(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2027, 1, 12))
    headers = sign_in()
    client.put("/budget", headers=headers, json=BUDGET)
    outlook(client, headers)
    with db.connect() as conn, conn:
        user = public_user(conn.execute("SELECT * FROM users WHERE user_id='alice'").fetchone())
        for day, level, expected in (("2027-01-11", "likely", True), ("2027-01-11", "watch", True), ("2027-01-11", "unsure", False),
                                     ("2026-12-31", "likely", False)):
            conn.execute("UPDATE month_outlook_log SET as_of_date=?,level=?", (day, level))
            assert read_view(conn, user, clock.now(), client.app.state.month_forecaster).warned_before is expected


def test_shown_chance_never_contradicts_the_wording():
    for step in range(0, 1001):
        chance = step / 1000
        shown = shown_chance(chance, 0.6)
        assert 0.05 <= shown <= 0.95 and abs(shown - min(0.95, max(0.05, chance))) <= 0.05
        assert (shown >= 0.6) == (chance >= 0.6) and (shown >= 0.4) == (chance >= 0.4)


def said(month, days, levels, budget=1_000_000):
    return [{"as_of_date": month.replace(day=day).isoformat(), "level": levels(day), "budget_vnd": budget} for day in days]


def test_finished_months_are_judged_against_real_spending():
    def paid(month, day, amount):
        return Payment(f"{month}{day}", month.replace(day=day), amount, "food")

    warned, missed, false_alarm, calm, skipped, current = (date(2026, month, 1) for month in (1, 2, 3, 4, 5, 6))
    log_rows = (said(warned, range(1, 32), lambda day: "over" if day >= 20 else "likely" if day >= 9 else "unsure")
                + said(missed, range(1, 29), lambda day: "over" if day >= 20 else "unsure")
                + said(false_alarm, range(1, 32), lambda day: "likely" if 5 <= day <= 7 else "unlikely")
                + said(calm, range(1, 31), lambda day: "unlikely") + said(skipped, range(20, 31), lambda day: "likely")
                + said(current, range(1, 11), lambda day: "likely"))
    payments = [p for month, late in ((warned, 900_000), (missed, 900_000), (false_alarm, 100_000), (calm, 100_000), (skipped, 900_000))
                for p in (paid(month, 20, late), paid(month, 2, 200_000))]
    reviews = {row.month: row for row in month_reviews(log_rows, payments, date(2026, 6, 10))}
    assert {month: row.result for month, row in reviews.items()} == {
        warned: "warned", missed: "missed", false_alarm: "false_alarm", calm: "calm"}
    assert (reviews[warned].warned_on, reviews[warned].over_on) == (date(2026, 1, 9), date(2026, 1, 20))
    # Withdrawn before the budget was exceeded: that is not a warning. Started again later: only the last one counts.
    withdrawn = month_reviews(said(warned, range(1, 32), lambda day: "likely" if day in (3, 4) else "unsure"), payments, date(2026, 6, 10))
    again = month_reviews(said(warned, range(1, 32), lambda day: "likely" if day == 3 or day == 15 else "watch" if 15 < day < 20
                               else "unsure"), payments, date(2026, 6, 10))
    assert (withdrawn[0].result, again[0].warned_on) == ("missed", date(2026, 1, 15))
    assert reviews[warned].total_vnd == 1_100_000 and reviews[calm].over_on is None
    # Spending exactly the budget is not over it.
    exact = month_reviews(said(calm, range(1, 31), lambda day: "unsure", 300_000), payments, date(2026, 6, 10))
    assert exact[0].result == "calm"


def test_version_7_database_keeps_its_data(tmp_path):
    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    for number in range(1, 8):
        for statement in getattr(schema, f"MIGRATION_{number}"):
            conn.execute(statement)
    conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('alice','x',?)", (OPENED,))
    conn.execute("INSERT INTO transactions VALUES ('alice','t1',?,'expense',45000,'food',0,'bun')", (OPENED,))
    conn.execute("PRAGMA user_version=7")
    conn.commit()
    conn.close()
    db = Database(path)
    db.initialize()
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == schema.SCHEMA_VERSION
        assert conn.execute("SELECT amount_vnd,note FROM transactions").fetchone()[:] == (45000, "bun")
        assert conn.execute("SELECT COUNT(*) FROM month_outlook_log").fetchone()[0] == 0
    backups = list(tmp_path.glob("old.sqlite3.v7-*.bak"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert backup.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 1


def test_demo_account_sees_an_outlook_but_stores_nothing(tmp_path):
    user = SimpleNamespace(user_id="d", demo_context=SimpleNamespace(forecast_as_of_date=date(2026, 8, 21)),
                           tracking_window=SimpleNamespace(start_date=date(2026, 1, 1)))
    db = Database(tmp_path / "demo.sqlite3")
    db.initialize()
    from finance_api.month_outlook import month_outlook
    data = month_outlook(db, user, None, datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert (data.as_of_date, data.months_used, data.status) == (date(2026, 8, 21), 3, "no_spending")
    assert log(db) == []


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


def test_daily_job_covers_personal_accounts_only_and_survives_one_failure(env):  # noqa: F811
    db, clock, client, sign_in = env
    clock.on(date(2027, 1, 12))
    for uid in ("alice", "bob"):
        add_wallet(db, uid, "cash", OPENED)
        client.put("/budget", headers=sign_in(uid), json=BUDGET)
        for day in range(1, 32):
            spend(db, uid, date(2026, 12, day), 100_000)
    with db.connect() as conn, conn:
        conn.execute("UPDATE transactions SET timestamp='broken' WHERE user_id='alice'")
        conn.execute("INSERT INTO users VALUES ('carol','x',?,'2026-12-01','2027-01-12','d','1','2027-01-12')", (OPENED,))
    for _ in range(2):
        record_daily_outlooks(db, client.app.state.month_forecaster, clock.now())
    assert [row["user_id"] for row in log(db)] == ["bob"]


def test_the_seven_day_forecast_is_gone_but_its_old_rows_are_kept(env):  # noqa: F811
    db, clock, client, sign_in = env
    headers = sign_in()
    with db.connect() as conn, conn:
        conn.execute("""INSERT INTO forecast_log(
            user_id, as_of_date, model_version, stage, history_days, history_source, usual_week_vnd,
            model_vnd, predicted_vnd, low_vnd, high_vnd, method, correction_factor, created_at)
            VALUES ('alice','2026-11-12','legacy','full',42,'confirmed',100,110,110,80,130,'model',1,?)""",
            (clock.now().isoformat(),))
        before = tuple(conn.execute("SELECT * FROM forecast_log").fetchone())
    record_daily_outlooks(db, client.app.state.month_forecaster, clock.now())
    assert client.get("/forecast/month", headers=headers).status_code == 200
    assert client.get("/forecast", headers=headers).status_code == 404
    assert client.put("/forecast/feedback", headers=headers, json={}).status_code == 404
    with db.connect() as conn:
        assert [tuple(row) for row in conn.execute("SELECT * FROM forecast_log")] == [before]
