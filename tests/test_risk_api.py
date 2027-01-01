"""F4.1 from the bank sync to the owner's answer, on a real database and the real HTTP app.

The bank is a double that never calls SePay. The model is a double too, except in the TC20 test.
"""

from datetime import datetime, timedelta, timezone
import json
import logging
import sqlite3

from fastapi.testclient import TestClient
import httpx
import pytest

from finance_api.app import create_app
from finance_api.db import Database, SCHEMA_VERSION
from finance_api.risk import service
from finance_api.risk.notify import FcmProvider, RecordingProvider, RiskNotice, deliver
from finance_ml.schema import AnomalyBatchResult, AnomalyItem
from test_api_auth import assert_schema
from test_sepay import AID, BID, event, env, setup, tx  # noqa: F401

NIGHT = "2026-12-14T00:03:00+07:00"
NOON = "2026-12-14T12:00:00+07:00"


class World:
    """One owner whose bank is followed since 2026-12-12 19:00 (Vietnam)."""

    def __init__(self, env, monkeypatch):
        self.db, self.provider, self.clock, _, self.app, self.client, self.headers = env
        self.env, self.monkeypatch = env, monkeypatch
        self.app.state.db.classifier = None
        self.cid, self.secret, self.wallets, self.cash = setup(env)
        self.sent = self.app.state.risk.provider = RecordingProvider()
        self.model(False)
        self.now("2026-12-14T19:00:00+07:00")

    def now(self, text: str) -> None:
        self.clock.value = datetime.fromisoformat(text).astimezone(timezone.utc)
        with self.db.connect() as conn, conn:  # stay signed in while days pass
            conn.execute("UPDATE sessions SET expires_at='2027-12-31T00:00:00.000000+00:00'")

    def model(self, verdict) -> None:
        """`True`/`False` for every payment, or an exception to raise."""
        def detect(frame, user_id, bundle, targets):
            if isinstance(verdict, Exception):
                raise verdict
            rows = frame.set_index("transaction_id").loc[targets]
            return AnomalyBatchResult(user_id=user_id, model_version="double", threshold=0.5, total_evaluated=len(rows),
                                      flagged_count=len(rows) if verdict else 0, items=[AnomalyItem(
                                          transaction_id=tid, timestamp=row.timestamp, amount_vnd=row.amount_vnd, category=row.category,
                                          anomaly_score=0.9 if verdict else 0.1, threshold=0.5, is_anomaly=verdict)
                                          for tid, row in rows.iterrows()])
        self.monkeypatch.setattr(service, "detect_anomalies", detect)

    def spent_before(self, count=10, amount=100_000) -> None:
        """Ordinary cash spending at noon, on separate days."""
        with self.db.connect() as conn, conn:
            conn.executemany("INSERT INTO transactions VALUES ('alice',?,?,'expense',?,'food',0,NULL)",
                             [(f"cash-{n}", f"2026-11-{n + 1:02d}T12:00:00.000000+07:00", amount) for n in range(count)])

    def bank(self, i: int, when: str, amount: int, content="CAFE", account=AID, direction="out") -> str:
        self.provider.rows.append({**tx(i, account, direction, amount, content), "transaction_date": when})
        return "sepay-" + self.provider.rows[-1]["id"]

    def sync(self, check=True) -> None:
        self.app.state.banking.queue(type("Owner", (), {"user_id": "alice"})())
        self.app.state.banking.tick()
        with self.db.connect() as conn:
            assert conn.execute("SELECT last_error FROM sepay_connections WHERE user_id='alice'").fetchone()[0] is None
        if check:
            self.check()

    def check(self) -> None:
        while self.app.state.risk.tick():
            pass

    def get(self, path, expected=200, headers=None, **params):
        reply = self.client.get(path, headers=headers or self.headers, params=params)
        assert reply.status_code == expected, reply.text
        return reply.json()

    def post(self, path, body=None, status=200, headers=None):
        reply = self.client.post(path, headers=headers or self.headers, json=body)
        assert reply.status_code == status, reply.text
        return reply.json()

    def risk(self, tid):
        return self.get(f"/transactions/{tid}/risk")

    def alerts(self, **params):
        return self.get("/risk-alerts", **params)["items"]

    def count(self, table):
        with self.db.connect() as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.fixture
def world(env, monkeypatch):  # noqa: F811
    return World(env, monkeypatch)


@pytest.fixture
def alert(world):
    """The 20 million payment at 00:03 with a model that agrees: CRITICAL, 70 points."""
    world.spent_before()
    world.model(True)
    world.bank(1, NIGHT, 20_000_000, "CHUYEN TIEN")
    world.sync()
    return world.alerts()[0]


def points(result) -> dict:
    return {r["code"]: r["points"] for r in result["assessment"]["rules"] if r["status"] == "triggered"}


def test_tc01_tc02_low_scores_are_stored_without_an_alert(world):
    world.spent_before()
    noon, night = world.bank(1, NOON, 50_000), world.bank(2, NIGHT, 50_000)
    world.sync()
    assert [world.risk(t)["assessment"]["risk_score"] for t in (noon, night)] == [0, 15]
    assert {world.risk(t)["assessment"]["risk_level"] for t in (noon, night)} == {"LOW"}
    assert world.alerts() == [] and world.sent.sent == []
    assert world.get("/risk-alerts/summary") == {"unread_count": 0, "medium_count": 0, "high_count": 0, "critical_count": 0,
                                                 "pending_confirmation_count": 0, "pending": []}


def test_tc03_large_at_night_is_high(world):
    world.spent_before()
    tid = world.bank(1, NIGHT, 20_000_000)
    world.sync()
    result = world.risk(tid)
    assert points(result) == {"R01": 15, "R02": 25, "R06": 25}
    assert result["assessment"]["risk_score"] == 40 and result["assessment"]["risk_level"] == "HIGH"
    assert result["assessment"]["detection_mode"] == "hybrid" and result["assessment"]["is_ml_anomaly"] is False


def test_tc04_detail_explains_and_asks(world, alert):
    assert alert["risk_score"] == 70 and alert["risk_level"] == "CRITICAL" and alert["needs_confirmation"]
    detail = world.get("/risk-alerts/" + alert["alert_id"])
    assert detail["amount_vnd"] == 20_000_000 and detail["bank_name"] == "MBBank" and len(detail["reasons"]) == 4
    assert detail["account_masked"] == "••••"
    shown = json.dumps({k: v for k, v in detail.items() if not k.endswith("_id")}, ensure_ascii=False)
    assert "111" not in shown and "CHUYEN TIEN" not in shown and "hack" not in shown.lower()
    assert any("kênh chính thức" in action for action in detail["actions"])
    summary = world.get("/risk-alerts/summary")
    assert (summary["unread_count"], summary["critical_count"], summary["pending_confirmation_count"]) == (1, 1, 1)
    assert [n.level for n in world.sent.sent] == ["CRITICAL"]
    assert "20" not in world.sent.sent[0].title + world.sent.sent[0].body


def test_tc05_fifth_payment_within_five_minutes(world):
    world.spent_before()
    ids = [world.bank(n + 1, f"2026-12-14T12:0{n}:00+07:00", 50_000) for n in range(5)]
    outside = world.bank(9, "2026-12-14T12:09:01+07:00", 50_000)  # one second too late for the fifth in its window
    world.sync()
    scores = [world.risk(t)["assessment"]["risk_score"] for t in ids]
    assert scores == [0, 0, 0, 0, 30]
    assert world.risk(ids[4])["assessment"]["risk_level"] == "MEDIUM" and points(world.risk(outside)) == {}
    assert world.alerts()[0]["needs_confirmation"] is False and world.sent.sent == []


def test_velocity_window_includes_exactly_five_minutes(world):
    world.spent_before()
    for n, second in enumerate(("12:00:00", "12:01:00", "12:02:00", "12:03:00")):
        world.bank(n + 1, f"2026-12-14T{second}+07:00", 50_000)
    edge = world.bank(5, "2026-12-14T12:05:00+07:00", 50_000)
    world.sync()
    assert points(world.risk(edge)) == {"R03": 30}


def test_tc07_tc14_model_failure_leaves_rules_and_sync_working(world):
    world.model(RuntimeError("model broke"))
    tid = world.bank(1, NIGHT, 20_000_000)
    world.sync()
    result = world.risk(tid)["assessment"]
    assert result["detection_mode"] == "rules_only" and result["risk_score"] == 40 and result["risk_level"] == "HIGH"
    assert result["anomaly_score"] is result["is_ml_anomaly"] is result["model_version"] is None
    status = {r["code"]: r["status"] for r in result["rules"]}
    assert status["R05"] == status["R04"] == "unavailable" and status["R02"] == "insufficient_history"
    assert world.get("/transactions/" + tid)["amount_vnd"] == 20_000_000


def test_tc08_repeated_webhook_creates_nothing_twice(world, alert):
    raw, headers = event(world.env, world.cid, world.secret, transactionDate="2026-12-14 00:03:00", transferAmount=20_000_000)
    for _ in range(3):
        assert world.client.post(f"/webhooks/sepay/{world.cid}", content=raw, headers=headers).status_code == 200
    # Receiving a webhook only queues a sync: nothing is scored inside the bank's request.
    assert world.count("transaction_risk_jobs") == 0
    world.app.state.banking.tick()
    world.check()
    world.sync()
    assert world.count("transaction_risk_assessments") == world.count("transaction_risk_alerts") == 1
    assert len(world.sent.sent) == 1


def test_tc09_confirmed_alert_leaves_the_waiting_list(world, alert):
    path = f"/risk-alerts/{alert['alert_id']}"
    answered = world.post(path + "/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE"})
    assert answered["status"] == "CONFIRMED_LEGITIMATE" and answered["resolved_at"] and not answered["needs_confirmation"]
    summary = world.get("/risk-alerts/summary")
    assert summary["pending"] == [] and summary["pending_confirmation_count"] == summary["unread_count"] == 0
    assert [a["status"] for a in world.alerts(status="CONFIRMED_LEGITIMATE")] == ["CONFIRMED_LEGITIMATE"]
    # The same answer again is harmless; another answer needs the owner's explicit change.
    assert world.post(path + "/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE"}) == answered
    conflict = world.post(path + "/feedback", {"feedback_type": "REPORTED_UNAUTHORIZED"}, 409)
    assert conflict["error"]["code"] == "RISK_ALREADY_ANSWERED"
    changed = world.post(path + "/feedback", {"feedback_type": "REPORTED_UNAUTHORIZED", "change": True})
    assert changed["status"] == "REPORTED_UNAUTHORIZED" and world.count("transaction_risk_feedback") == 1
    # Reading an answered alert keeps the answer.
    assert world.post(path + "/read")["status"] == "REPORTED_UNAUTHORIZED"


def test_tc10_report_keeps_the_payment_and_f4_labels(world, alert):
    world.post(f"/risk-alerts/{alert['alert_id']}/feedback", {"feedback_type": "REPORTED_UNAUTHORIZED"})
    assert world.count("anomaly_feedback") == 0
    assert world.get("/transactions/" + alert["transaction_id"])["amount_vnd"] == 20_000_000
    assert world.get("/integrations/sepay")["connection"]["status"] == "active"


def test_read_marks_once(world, alert):
    first = world.post(f"/risk-alerts/{alert['alert_id']}/read")
    assert first["status"] == "READ" and first["needs_confirmation"]
    world.now("2026-12-14T20:00:00+07:00")
    assert world.post(f"/risk-alerts/{alert['alert_id']}/read")["read_at"] == first["read_at"]
    assert world.get("/risk-alerts/summary")["unread_count"] == 0


def test_tc11_other_users_cannot_see_or_answer(world, alert):
    token = world.client.post("/auth/login", json={"user_id": "bob", "password": "test-password"}).json()["access_token"]
    bob, path = {"Authorization": "Bearer " + token}, f"/risk-alerts/{alert['alert_id']}"
    world.get(path, 404, bob)
    world.post(path + "/read", None, 404, bob)
    world.post(path + "/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE"}, 404, bob)
    world.get(f"/transactions/{alert['transaction_id']}/risk", 404, bob)
    assert world.get("/risk-alerts", headers=bob)["total"] == 0
    assert world.get("/risk-alerts/summary", headers=bob)["unread_count"] == 0
    assert world.get(path)["status"] == "UNREAD"
    for call in ("/risk-alerts", "/risk-alerts/summary", path):
        assert world.client.get(call).status_code == 401
    world.post(path + "/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE", "user_id": "bob"}, 422)
    world.get("/risk-alerts/not-an-id", 422)


def test_tc12_linking_a_transfer_closes_the_alert_and_keeps_the_audit(world, alert):
    world.bank(2, "2026-12-14T00:04:00+07:00", 20_000_000, account=BID, direction="in")
    world.sync()
    incoming = "sepay-" + world.provider.rows[-1]["id"]
    linked = world.post("/transfers", {"outgoing_id": alert["transaction_id"], "incoming_id": incoming})
    world.check()
    assert world.alerts() == [] and world.risk(alert["transaction_id"])["status"] == "not_applicable"
    assert world.risk(incoming)["status"] == "not_applicable"
    assert world.post(f"/risk-alerts/{alert['alert_id']}/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE"}, 409)["error"]["code"] == "RISK_ALERT_CLOSED"
    with world.db.connect() as conn:
        kept = [json.loads(r[0]) for r in conn.execute("SELECT before_json FROM transaction_audit WHERE transaction_id=?", (alert["transaction_id"],))]
    assert any(k.get("risk_assessment", {}).get("risk_score") == 70 for k in kept)
    # Undoing the link brings the same alert back instead of a second one.
    assert world.client.delete("/transfers/" + linked["transfer_id"], headers=world.headers).status_code == 204
    world.check()
    assert [a["alert_id"] for a in world.alerts()] == [alert["alert_id"]] and len(world.sent.sent) == 1


def test_transfer_wording_alone_does_not_skip_the_check(world):
    world.spent_before()
    tid = world.bank(1, NIGHT, 20_000_000, "CHUYEN NOI BO")
    world.sync(check=False)
    with world.db.connect() as conn, conn:
        conn.execute("UPDATE transactions SET category='transfer',is_internal_transfer=1 WHERE transaction_id=?", (tid,))
        conn.execute("UPDATE transaction_details SET classification_source='rule' WHERE transaction_id=?", (tid,))
    world.check()
    assert world.risk(tid)["assessment"]["risk_level"] == "HIGH" and len(world.alerts()) == 1


def test_tc13_cash_and_income_are_not_checked_and_f4_still_works(world):
    world.spent_before()
    world.post("/transactions", {"transaction_id": "cash-night", "timestamp": NIGHT, "type": "expense", "amount_vnd": 20_000_000,
                                 "category": "other", "is_internal_transfer": False}, 201)
    income = world.bank(1, NIGHT, 20_000_000, direction="in")
    world.sync()
    assert world.risk("cash-night")["status"] == world.risk(income)["status"] == "not_applicable"
    assert world.count("transaction_risk_assessments") == 0
    found = world.get("/anomalies")
    assert found["status"] == "ok" and "cash-night" in {i["transaction_id"] for i in found["items"]}


def test_tc16_same_payment_before_and_after_five_answers(world):
    world.spent_before()
    world.model(True)  # night + model = 45, so each one asks the owner
    for n in range(6):
        world.now(f"2026-12-{14 + n}T08:00:00+07:00")
        tid = world.bank(n + 1, f"2026-12-{14 + n}T00:30:00+07:00", 80_000)
        world.sync()
        result = world.risk(tid)["assessment"]
        assert result["risk_level"] == "HIGH" and result["raw_risk_score"] == 45
        assert (result["risk_score"], result["personalization_applied"]) == ((45, False) if n < 5 else (40, True))
        world.post(f"/risk-alerts/{world.alerts(status='UNREAD')[0]['alert_id']}/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE"})
    assert "5 giao dịch đêm" in result["personalization_reason"]
    learned = world.get("/learning")["risk"]
    assert learned == {"confirmed": 6, "reported": 0, "adjusted": 1}
    assert world.count("anomaly_feedback") == 0


def test_tc17_history_is_scored_quietly(world):
    old = [world.bank(n + 1, f"2026-12-{3 + n:02d}T00:03:00+07:00", 20_000_000) for n in range(6)]
    new = world.bank(50, NIGHT, 20_000_000)
    world.sync()
    assert all(world.risk(t)["status"] == "assessed" and world.risk(t)["alert_id"] is None for t in old)
    assert [a["transaction_id"] for a in world.alerts()] == [new] and len(world.sent.sent) == 1


def test_payment_arriving_late_is_judged_by_its_own_time(world):
    world.spent_before(5)
    later = world.bank(1, "2026-12-14T13:00:00+07:00", 600_000)
    world.sync()
    assert points(world.risk(later)) == {"R02": 25}
    early = world.bank(2, "2026-12-13T09:00:00+07:00", 600_000)
    world.sync()
    # The earlier payment does not see the later one, and a stored result is not rewritten by new history.
    assert points(world.risk(early)) == {"R02": 25} and points(world.risk(later)) == {"R02": 25}


def test_tc19_restart_finishes_the_waiting_check_once(world, caplog):
    world.spent_before()
    tid = world.bank(1, NIGHT, 20_000_000)
    world.sync(check=False)
    assert world.risk(tid)["status"] == "pending"
    worker = service.RiskWorker(Database(world.db.path), lambda: world.app.state.ml_bundle, world.clock.now, provider=world.sent)
    worker.resume()
    assert worker.tick() == 1 and worker.tick() == 0
    worker.resume()
    assert worker.tick() == 0
    assert world.count("transaction_risk_alerts") == len(world.sent.sent) == 1 and world.risk(tid)["status"] == "assessed"


def test_failing_check_backs_off_then_stops_and_a_restart_tries_again(world, monkeypatch, caplog):
    tid = world.bank(1, NIGHT, 20_000_000, "NOI DUNG RIENG TU")
    world.sync(check=False)
    with monkeypatch.context() as broken, caplog.at_level(logging.INFO):
        broken.setattr(service, "score", lambda *_: (_ for _ in ()).throw(ValueError("20000000 NOI DUNG RIENG TU")))
        assert world.app.state.risk.tick() == 1 and world.app.state.risk.tick() == 0  # waits before the next try
        for _ in range(10):
            world.clock.value += timedelta(seconds=301)
            world.app.state.risk.tick()
    world.now("2026-12-14T22:00:00+07:00")
    assert world.risk(tid)["status"] == "failed" and world.get("/transactions/" + tid)["amount_vnd"] == 20_000_000
    assert "RIENG TU" not in caplog.text and "20000000" not in caplog.text
    with world.db.connect() as conn:
        assert tuple(conn.execute("SELECT attempts,last_error FROM transaction_risk_jobs").fetchone()) == (6, "ValueError")
    world.app.state.risk.resume()
    world.check()
    assert world.risk(tid)["status"] == "assessed"


def test_change_during_scoring_is_checked_again(world, monkeypatch):
    world.spent_before()
    tid = world.bank(1, NIGHT, 20_000_000)
    world.sync(check=False)
    real = service.score

    def slow(snapshot, jobs, bundle, policy):
        # The database is free while the model runs, so an edit succeeds and is not lost.
        world.client.patch(f"/transactions/{tid}", headers=world.headers, json={"category": "shopping"})
        monkeypatch.setattr(service, "score", real)
        return real(snapshot, jobs, bundle, policy)

    monkeypatch.setattr(service, "score", slow)
    world.app.state.risk.tick()
    assert world.count("transaction_risk_jobs") == 1
    world.check()
    assert world.count("transaction_risk_jobs") == 0 and world.count("transaction_risk_alerts") == 1


def test_answer_survives_a_new_assessment(world, alert):
    world.post(f"/risk-alerts/{alert['alert_id']}/feedback", {"feedback_type": "CONFIRMED_LEGITIMATE"})
    world.model(False)
    assert world.client.patch(f"/transactions/{alert['transaction_id']}", headers=world.headers, json={"category": "shopping"}).status_code == 200
    world.check()
    after = world.get("/risk-alerts/" + alert["alert_id"])
    assert after["status"] == "CONFIRMED_LEGITIMATE" and after["risk_score"] == 40 and world.count("transaction_risk_alerts") == 1


def test_list_filters_order_and_pages(world):
    world.spent_before()
    medium = world.bank(1, "2026-12-14T15:00:00+07:00", 600_000)
    high = world.bank(2, NIGHT, 20_000_000)
    other = world.bank(3, "2026-12-14T09:00:00+07:00", 700_000)
    world.sync()
    assert [a["transaction_id"] for a in world.alerts()] == [high, medium, other]
    assert [a["transaction_id"] for a in world.alerts(risk_level="MEDIUM", limit=1, offset=1)] == [other]
    page = world.get("/risk-alerts", limit=1)
    assert page["total"] == 3 and len(page["items"]) == 1
    world.post(f"/risk-alerts/{world.alerts()[0]['alert_id']}/read")
    assert [a["transaction_id"] for a in world.alerts(status="READ")] == [high]
    world.get("/risk-alerts", 422, risk_level="LOW")
    world.get("/risk-alerts", 422, user_id="bob")


def test_f4_marks_the_payment_and_today_does_not_count_it_twice(world, alert):
    flagged = [i for i in world.get("/anomalies")["items"] if i["is_anomaly"] and i["review_group"] == "review"]
    assert {i["transaction_id"]: i["risk_alert_id"] for i in flagged}[alert["transaction_id"]] == alert["alert_id"]
    assert world.get("/advice/today")["alerts"] == len([i for i in flagged if i["risk_alert_id"] is None])


def test_switched_off_feature_has_no_endpoints_and_queues_quietly(world, monkeypatch):
    monkeypatch.setenv("FINANCE_RISK_ALERTS_ENABLED", "0")
    app = create_app(world.db.path, clock=world.clock, sepay_client=world.provider, sepay_key=world.env[3], start_worker=False)
    with TestClient(app) as client:
        assert client.get("/risk-alerts/summary", headers=world.headers).status_code == 404
        assert client.get("/anomalies", headers=world.headers).status_code == 200


def test_hush_marks_waiting_payments_as_history(world):
    tid = world.bank(1, NIGHT, 20_000_000)
    world.sync(check=False)
    world.app.state.risk.hush()
    world.check()
    assert world.risk(tid)["status"] == "assessed" and world.alerts() == [] and world.sent.sent == []


def test_migration_from_v9_keeps_rows_and_scores_old_payments_quietly(world):
    tid = world.bank(1, NIGHT, 20_000_000)
    world.sync(check=False)
    with world.db.connect() as conn, conn:
        for name in ("transaction_risk_feedback", "transaction_risk_alerts", "transaction_risk_assessments", "transaction_risk_jobs"):
            conn.execute(f"DROP TABLE {name}")
        for name in ("risk_job_bank_expense", "risk_job_transfer_changed", "risk_job_category_changed"):
            conn.execute(f"DROP TRIGGER {name}")
        conn.execute("PRAGMA user_version=9")
        before = {t: [tuple(r) for r in conn.execute("SELECT * FROM " + t)] for t in ("users", "transactions", "transaction_details", "anomaly_feedback")}
    db = Database(world.db.path)
    db.initialize()
    db.initialize()
    db.validate()
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert {t: [tuple(r) for r in conn.execute("SELECT * FROM " + t)] for t in before} == before
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert len(list(world.db.path.parent.glob("*.v9-*.bak"))) == 1
    world.check()
    assert world.risk(tid)["assessment"]["risk_level"] == "HIGH" and world.alerts() == []


def test_database_refuses_a_second_alert_for_one_payment(world, alert):
    with world.db.connect() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO transaction_risk_alerts SELECT 'x',user_id,transaction_id,assessment_id,status,created_at,NULL,NULL FROM transaction_risk_alerts")


def test_stored_evidence_has_no_bank_details(world, alert):
    with world.db.connect() as conn:
        row = conn.execute("SELECT * FROM transaction_risk_assessments").fetchone()
        text = " ".join(str(row[k]) for k in ("triggered_rules_json", "evidence_json", "reasons_json"))
    assert "CHUYEN" not in text and "111" not in text and world.secret not in text


def test_responses_match_the_contract(world, alert):
    path = f"/risk-alerts/{alert['alert_id']}"
    for call, schema in (("/risk-alerts", "RiskAlertPage"), ("/risk-alerts/summary", "RiskSummary"), (path, "RiskAlertDetail"),
                         (f"/transactions/{alert['transaction_id']}/risk", "TransactionRisk"), ("/learning", "LearningReport")):
        reply = world.client.get(call, headers=world.headers)
        assert reply.status_code == 200
        assert_schema(reply, schema)


def test_tc20_real_isolation_forest(world, monkeypatch):
    """The saved F4 model on the same story. The result is reported, not forced to match the double."""
    monkeypatch.undo()
    bundle = world.app.state.ml_bundle
    if bundle.fallback_only:
        pytest.skip("No trained model in this checkout")
    world.spent_before(20)
    usual, strange = world.bank(1, NOON, 100_000), world.bank(2, NIGHT, 20_000_000)
    world.sync()
    for tid in (usual, strange):
        result = world.risk(tid)["assessment"]
        assert result["detection_mode"] == "hybrid" and result["model_version"] == bundle.bundle.version
        assert result["is_ml_anomaly"] == (result["anomaly_score"] >= result["anomaly_threshold"])
        print(tid, result["risk_score"], result["risk_level"], result["anomaly_score"], result["anomaly_threshold"])
    assert world.risk(strange)["assessment"]["risk_score"] in (40, 70)


# Notifications ------------------------------------------------------------------

def test_failed_push_does_not_lose_the_alert(world):
    class Broken:
        def send(self, notice):
            raise httpx.ConnectError("offline")
    world.app.state.risk.provider = Broken()
    world.bank(1, NIGHT, 20_000_000)
    world.sync()
    assert len(world.alerts()) == 1 and world.count("transaction_risk_jobs") == 0


def test_fcm_request_has_no_amount():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    seen = []

    def reply(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"access_token": "test-token", "expires_in": 3600})
    provider = FcmProvider({"client_email": "robot@example.test", "private_key": key, "project_id": "demo"}, {"alice": ["phone"]},
                           httpx.Client(transport=httpx.MockTransport(reply)))
    deliver(provider, [RiskNotice("alice", "a" * 32, "HIGH"), RiskNotice("bob", "b" * 32, "HIGH")])
    sends = [r for r in seen if "messages:send" in str(r.url)]
    assert len(sends) == 1
    message = json.loads(sends[0].content)["message"]
    assert message["token"] == "phone" and message["data"] == {"alert_id": "a" * 32}
    assert not any(c.isdigit() for c in message["notification"]["title"] + message["notification"]["body"])
