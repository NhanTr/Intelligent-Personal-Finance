"""Personal forecast over HTTP: history rules, isolation, learning loop and migration."""

from datetime import date, datetime, timedelta, timezone
import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from finance_api.app import create_app
from finance_api.db import Database, MIGRATION_1, MIGRATION_2, MIGRATION_3, MIGRATION_4, MIGRATION_5, SCHEMA_VERSION
from finance_api.forecast_learning import FACTOR_LIMITS, History, Period, compare_budget, personalize
from finance_api.ml_service import record_daily_forecasts
from finance_api.security import hash_password
from finance_ml.recurring import Payment
from test_api_auth import assert_schema

OPENED = "2026-12-01T00:00:00+07:00"


class Clock:
    def __init__(self):
        self.on(date(2026, 12, 28))

    def on(self, day):
        self.value = datetime(day.year, day.month, day.day, 12, tzinfo=timezone(timedelta(hours=7)))

    def now(self):
        return self.value

    def monotonic(self):
        return 10.0


def add_wallet(db, uid, kind, opened, active=1):
    with db.connect() as conn, conn:
        conn.execute("""INSERT INTO wallets(wallet_id,user_id,name,kind,opening_balance_vnd,opening_at,active,created_at)
            VALUES (?,?,?,?,?,?,?,?)""", (f"{uid}-{kind}", uid, kind, kind, 0 if opened else None, opened, active, OPENED))


def spend(db, uid, day, amount, name="x"):
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO transactions VALUES (?,?,?,'expense',?,'food',0,NULL)",
                     (uid, f"{day}-{name}", f"{day}T12:00:00+07:00", amount))


@pytest.fixture
def env(tmp_path):
    db, clock = Database(tmp_path / "personal.sqlite3"), Clock()
    db.initialize()
    with db.connect() as conn, conn:
        for uid in ("alice", "bob"):
            conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                         (uid, hash_password("test-password"), OPENED))
    with TestClient(create_app(db.path, clock=clock, start_worker=False)) as client:
        def ask(uid="alice", **params):
            token = client.post("/auth/login", json={"user_id": uid, "password": "test-password"}).json()["access_token"]
            headers = {"Authorization": "Bearer " + token}
            reply = client.get("/forecast", headers=headers, params=params)
            assert reply.status_code == 200, reply.text
            assert_schema(reply, "ForecastResult")
            return reply.json(), headers
        yield db, clock, client, ask


def fill(db, uid="alice", days=28, amount=100_000, start=date(2026, 12, 1)):
    for i in range(days):
        spend(db, uid, start + timedelta(days=i), amount + (i % 5) * 10_000)


@pytest.mark.parametrize("day,days,stage", [(1, 1, "collecting"), (6, 6, "collecting"), (7, 7, "early"), (19, 19, "early"),
                                            (27, 27, "early"), (28, 28, "full")])
def test_stages_by_history_length(env, day, days, stage):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    clock.on(date(2026, 12, day))
    result, _ = ask()
    personal = result["personal"]
    assert (result["days_available"], personal["stage"], personal["history_source"]) == (days, stage, "estimated")
    if stage == "collecting":
        assert result["predicted_total_vnd"] is None and personal["next_step"] == "keep_recording"
    else:
        assert 0 < personal["low_vnd"] <= result["predicted_total_vnd"] <= personal["high_vnd"]
        assert personal["confidence"] == "low"  # Estimated history never earns more.


def test_no_wallet_or_no_spending_explains_the_next_step(env):
    db, clock, client, ask = env
    spend(db, "alice", date(2026, 12, 1), 50_000)
    result, _ = ask()
    assert (result["days_available"], result["personal"]["next_step"]) == (0, "set_opening_balance")
    add_wallet(db, "bob", "cash", OPENED)
    result, _ = ask("bob")
    assert result["predicted_total_vnd"] is None and result["personal"]["next_step"] == "record_spending"


def test_history_starts_after_the_latest_active_opening_balance(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    add_wallet(db, "alice", "bank", "2026-12-13T20:01:00+07:00")
    fill(db)
    result, _ = ask()
    # 13 December was only partly tracked, so the first full day is the 14th.
    assert (result["personal"]["history_start_date"], result["days_available"]) == ("2026-12-14", 15)
    with db.connect() as conn, conn:
        conn.execute("UPDATE wallets SET active=0 WHERE kind='bank'")
    assert ask()[0]["days_available"] == 28


def test_confirmed_window_has_priority_and_can_be_continued(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", "2026-12-10T00:00:00+07:00")
    fill(db)
    _, headers = ask()
    window = {"start_date": "2026-12-01", "end_date": "2026-12-28", "confirmed": True}
    assert client.put("/tracking-window", headers=headers, json=window).status_code == 200
    result, _ = ask()
    assert (result["days_available"], result["personal"]["history_source"], result["personal"]["confidence"]) == (28, "confirmed", "medium")
    clock.on(date(2026, 12, 29))
    result, _ = ask()
    assert (result["days_available"], result["personal"]["history_source"]) == (29, "estimated")


def test_future_spending_and_other_users_never_change_a_forecast(env):
    db, clock, client, ask = env
    for uid in ("alice", "bob"):
        add_wallet(db, uid, "cash", OPENED)
    fill(db)
    before, _ = ask(as_of_date="2026-12-20")
    spend(db, "alice", date(2026, 12, 21), 900_000_000, "future")
    fill(db, "bob", amount=80_000_000)
    assert ask(as_of_date="2026-12-20")[0] == before
    assert before["personal"]["can_give_feedback"] is False  # Browsing the past is not a live forecast.
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM forecast_log").fetchone()[0] == 0
    assert ask(as_of_date="2026-12-29")[0]["predicted_total_vnd"] is None  # Tomorrow has not happened.


def test_live_forecast_is_logged_once_then_compared_and_rated(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db, days=40)
    clock.on(date(2026, 12, 20))
    first, _ = ask()
    ask()
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*),MAX(actual_vnd) FROM forecast_log").fetchone()[:] == (1, None)
    clock.on(date(2026, 12, 27))
    assert ask()[0]["personal"]["live_accuracy"] is None  # The seventh day is not finished yet.
    clock.on(date(2026, 12, 28))
    second, headers = ask()
    live = second["personal"]["live_accuracy"]
    actual = sum(100_000 + (i % 5) * 10_000 for i in range(20, 27))
    assert (live["source"], live["periods"], live["recent"][0]["actual_total_vnd"]) == ("live", 1, actual)
    assert live["recent"][0]["predicted_total_vnd"] == first["predicted_total_vnd"]
    with db.connect() as conn:
        assert conn.execute("SELECT actual_vnd FROM forecast_log WHERE as_of_date='2026-12-20'").fetchone()[0] == actual

    body = {"as_of_date": "2026-12-20", "model_version": first["model_version"], "rating": "too_low", "reason": "one_off_expense"}
    saved = client.put("/forecast/feedback", headers=headers, json=body)
    assert saved.status_code == 200 and saved.json() == {"rating": "too_low", "reason": "one_off_expense"}
    assert ask(as_of_date="2026-12-20")[0]["personal"]["feedback"] == saved.json()
    other = ask("bob")[1]
    assert client.put("/forecast/feedback", headers=other, json=body).status_code == 404
    assert client.put("/forecast/feedback", headers=headers, json={**body, "rating": "great"}).status_code == 422
    assert client.put("/forecast/feedback", json=body).status_code == 401


def test_replay_is_labelled_and_separate_from_live_results(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    personal = ask()[0]["personal"]
    assert personal["live_accuracy"] is None
    assert personal["replay_accuracy"]["source"] == "replay" and personal["replay_accuracy"]["periods"] == 2
    assert personal["correction_factor"] == 1.0  # Replays never drive the correction.


def test_four_finished_weeks_correct_the_next_forecast(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", "2026-09-01T00:00:00+07:00")
    fill(db, days=119, start=date(2026, 9, 1))
    plain = ask(as_of_date="2026-12-28")[0]
    with db.connect() as conn, conn:
        for back in (7, 14, 21, 28):  # Past forecasts that were all clearly too high.
            origin = date(2026, 12, 27) - timedelta(days=back)
            conn.execute("""INSERT INTO forecast_log(user_id,as_of_date,model_version,stage,history_days,history_source,
                usual_week_vnd,model_vnd,predicted_vnd,low_vnd,high_vnd,method,correction_factor,created_at)
                VALUES ('alice',?,?,'full',90,'estimated',3e6,1.6e6,1.6e6,1e6,2e6,'model',1,?)""",
                (origin.isoformat(), plain["model_version"], OPENED))
    learned = ask()[0]
    assert learned["personal"]["live_accuracy"]["periods"] == 4
    assert FACTOR_LIMITS[0] <= learned["personal"]["correction_factor"] < 1
    assert learned["predicted_total_vnd"] < plain["predicted_total_vnd"]


def period(model, usual, actual):
    return Period(date(2026, 1, 1), model, usual, model, 0, model * 2, actual)


def test_correction_needs_evidence_is_bounded_and_can_choose_the_average():
    assert personalize([period(100, 100, 300)] * 3) == ("model", 1.0)
    method, factor = personalize([period(100_000, 90_000, 9_000_000)] * 12)
    assert method == "model" and factor == FACTOR_LIMITS[1]
    assert personalize([period(900, 510, 500)] * 4)[0] == "usual_week"
    # Alternating errors contain no stable bias, so nothing is corrected.
    assert personalize([period(100, 500, a) for a in (60, 140, 60, 140)]) == ("model", 1.0)


def test_budget_comparison_uses_what_is_left_this_month(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db, amount=100_000)
    clock.on(date(2026, 12, 10))
    assert ask()[0]["personal"]["budget"] is None
    _, headers = ask()
    budget = {"monthly_income_vnd": 9_000_000, "essential_expense_vnd": 1_000_000, "discretionary_expense_vnd": 1_200_000,
              "target_vnd": 0, "current_savings_vnd": 0}
    assert client.put("/budget", headers=headers, json=budget).status_code == 200
    spent = sum(100_000 + (i % 5) * 10_000 for i in range(10))
    comparison = ask()[0]["personal"]["budget"]
    assert comparison["daily_limit_vnd"] == round((2_200_000 - spent) / 21)
    assert comparison["status"] in ("at_risk", "over")


def test_budget_sets_bills_aside_before_the_daily_limit():
    first, today = date(2026, 9, 1), date(2026, 12, 31)
    days = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    rent = [Payment(f"r{day}", day, 3_200_000, "housing", "Tiền thuê nhà") for day in days if day.day == 3]
    daily = pd.DataFrame({"date": days, "total_expense_vnd": [3_300_000.0 if d.day == 3 else 100_000.0 for d in days]})

    def compare(budget, predicted):
        return compare_budget(History(today=today, start=first, source="confirmed", known_until=today, daily=daily,
                                      log=[], payments=rent, monthly_budget=budget), today, predicted, None)

    # January: 6,300,000 minus the rent leaves 100,000 a day. A normal week with the rent in it is within budget.
    result = compare(6_300_000, 3_850_000)
    assert (result.status, result.period_budget_vnd, result.daily_limit_vnd) == ("within", 3_900_000, 100_000)
    # Once the budget cannot even cover the rent, nothing is left for everyday spending.
    result = compare(2_000_000, 3_850_000)
    assert (result.status, result.period_budget_vnd, result.daily_limit_vnd) == ("over", 2_000_000, 0)


def test_missing_model_still_answers_with_a_labelled_average(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db)
    client.app.state.forecaster = None
    result, _ = ask()
    assert (result["status"], result["model_name"]) == ("fallback_baseline", "usual_week")
    amounts = [100_000 + (i % 5) * 10_000 for i in range(28)]
    assert result["predicted_total_vnd"] == round(sum(amounts) / 4)
    assert result["personal"]["low_vnd"] is None and result["personal"]["can_give_feedback"] is False


def test_daily_job_logs_personal_accounts_only_and_survives_one_failure(env):
    db, clock, client, ask = env
    for uid in ("alice", "bob"):
        add_wallet(db, uid, "cash", OPENED)
        fill(db, uid)
    with db.connect() as conn, conn:
        conn.execute("UPDATE transactions SET timestamp='broken' WHERE user_id='alice'")
        conn.execute("""INSERT INTO users VALUES ('carol','x',?,'2026-12-01','2026-12-28','d','1','2026-12-28')""", (OPENED,))
    add_wallet(db, "carol", "cash", OPENED)
    fill(db, "carol")
    for _ in range(2):
        record_daily_forecasts(db, client.app.state.ml_bundle, client.app.state.forecaster, clock.now())
    with db.connect() as conn:
        assert [row[0] for row in conn.execute("SELECT user_id FROM forecast_log")] == ["bob"]


def test_v5_database_is_backed_up_and_keeps_its_rows(tmp_path):
    path = tmp_path / "old.sqlite3"
    with sqlite3.connect(path) as conn:
        for statement in (*MIGRATION_1, *MIGRATION_2, *MIGRATION_3, *MIGRATION_4, *MIGRATION_5):
            conn.execute(statement)
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('a','keep','now')")
        conn.execute("INSERT INTO transactions VALUES ('a','t','2026-12-01T00:00:00+07:00','expense',123,'food',0,'note')")
        conn.execute("PRAGMA user_version=5")
    db = Database(path)
    db.initialize()
    db.initialize()
    db.validate()
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert conn.execute("SELECT amount_vnd,note FROM transactions").fetchone()[:] == (123, "note")
        assert conn.execute("SELECT COUNT(*) FROM forecast_log").fetchone()[0] == 0
    assert len(list(tmp_path.glob("old.sqlite3.v5-*.bak"))) == 1


def test_forecast_lists_bills_due_and_respects_the_owner(env):
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db, days=75)
    clock.on(date(2027, 2, 1))
    for month in ("2026-12", "2027-01"):
        spend(db, "alice", f"{month}-04", 3_000_000, "rent")
    with db.connect() as conn, conn:
        conn.execute("UPDATE transactions SET category='housing', note='Tiền nhà' WHERE amount_vnd=3000000")
    result, headers = ask()
    bill, = result["personal"]["bills"]
    assert bill == {"label": "Tiền nhà", "category": "housing", "amount_vnd": 3_000_000, "due_date": "2027-02-04"}
    assert next(e["effect_vnd"] for e in result["personal"]["effects"] if e["factor"] == "bills") > 0
    assert ask("bob")[0]["personal"].get("bills") == []
    changed = client.put("/recurring/2027-01-04-rent", headers=headers, json={"status": "dismissed"})
    assert changed.status_code == 200, changed.text
    after = ask()[0]
    assert after["personal"]["bills"] == [] and after["predicted_total_vnd"] < result["predicted_total_vnd"]
