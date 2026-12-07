"""The UI adapter exercises FastAPI/SQLite without replacing its responses."""

import httpx
import pytest
from fastapi.testclient import TestClient

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.seed import seed_demo
from frontend.http_client import HttpApiClient, HttpApiError


@pytest.fixture
def ui_client(tmp_path):
    db = Database(tmp_path / "ui.sqlite3")
    db.initialize()
    seed_demo(db, "data/demo/k1_demo_manifest.json")
    with TestClient(create_app(db.path)) as transport:
        client = HttpApiClient(session=transport)
        client.login("U001", "demo")
        yield client, db


def payload(txid="ui-test"):
    return {"transaction_id": txid, "timestamp": "2026-11-01T12:34:56.123456+07:00",
            "type": "expense", "amount_vnd": 123456, "category": "food",
            "is_internal_transfer": False, "note": "ghi chú"}


def test_login_crud_pagination_and_restart_state(ui_client):
    client, db = ui_client
    assert client.user["user_id"] == "user_001"
    rows = client.transactions()
    assert len(rows) == 388  # More than one API page.
    assert len({r["transaction_id"] for r in rows}) == 388
    created = client.create_transaction(payload())
    client.patch_transaction(created["transaction_id"], {"note": "đã sửa"})
    row = client.transaction("ui-test")
    assert row["timestamp"] == "2026-11-01T12:34:56.123456+07:00"
    with db.connect() as conn:
        assert conn.execute("SELECT note FROM transactions WHERE transaction_id='ui-test'").fetchone()[0] == "đã sửa"
    assert len(client.transactions({"start_date": "2026-11-01", "end_date": "2026-11-01"})) == 1
    client.delete_transaction("ui-test")
    assert not client.transactions({"start_date": "2026-11-01"})


def test_logout_invalid_session_and_owner_boundary(ui_client):
    client, _ = ui_client
    client.create_transaction(payload())
    client.login("U002", "demo")
    with pytest.raises(HttpApiError) as denied:
        client.transaction("ui-test")
    assert denied.value.status == 404
    client.logout()
    assert client.user is None and client.token is None
    with pytest.raises(HttpApiError) as unauthenticated:
        client.transactions()
    assert unauthenticated.value.status == 401


def test_csv_error_keeps_line_details_and_is_atomic(ui_client):
    client, db = ui_client
    data = b'transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer\nx,2026-11-01T12:00:00+07:00,expense,100,food,false\ny,broken,expense,-1,food,false\n'
    with pytest.raises(HttpApiError) as rejected:
        client.import_csv("bad.csv", data)
    assert rejected.value.csv_result["accepted"] == 0
    assert {e["line"] for e in rejected.value.csv_result["errors"]} == {3}
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM transactions WHERE transaction_id='x'").fetchone()[0] == 0


def test_network_failure_has_no_write_retry_or_mock_fallback():
    attempts = []

    def fail(request):
        attempts.append(request)
        raise httpx.ReadTimeout("simulated", request=request)

    with httpx.Client(transport=httpx.MockTransport(fail), base_url="http://local") as session:
        client = HttpApiClient(session=session)
        with pytest.raises(HttpApiError, match="kết nối"):
            client.create_transaction(payload())
    assert len(attempts) == 1


def test_invalid_response_is_rejected_and_401_clears_session():
    responses = iter([httpx.Response(200, json={"items": []}),
                      httpx.Response(401, json={"error": {"code": "UNAUTHENTICATED", "message": "Hết phiên", "details": []}})])
    with httpx.Client(transport=httpx.MockTransport(lambda request: next(responses)), base_url="http://local") as session:
        client = HttpApiClient(session=session)
        client.token, client.user = "secret", {"user_id": "user_001"}
        with pytest.raises(HttpApiError) as invalid:
            client.transactions()
        assert invalid.value.code == "INVALID_RESPONSE"
        with pytest.raises(HttpApiError):
            client.transactions()
        assert client.token is None and client.user is None


def test_stats_and_budget_are_owner_scoped_http_data(ui_client):
    client, _ = ui_client
    from pathlib import Path
    client.import_csv("stats.csv", Path("contracts/samples/http_stats_duy.csv").read_bytes())
    result = client.stats("2026-11-01", "2026-11-30")
    assert result["totals"] == {"income_vnd": 8000000, "expense_vnd": 750000, "balance_vnd": 7250000}
    assert {r["category"]: r["expense_vnd"] for r in result["categories"]} == {"food": 300000, "transport": 150000, "shopping": 300000}
    assert result["comparison"]["previous_period"] == {"start_date": "2026-10-02", "end_date": "2026-10-31"}
    assert client.budget()["status"] == "not_configured"
    values = {"monthly_income_vnd": 8000000, "essential_expense_vnd": 4000000,
              "discretionary_expense_vnd": 3000000, "target_vnd": 12000000, "current_savings_vnd": 2000000}
    saved = client.save_budget(values)
    assert all(saved["budget"][key] == value for key, value in values.items())
    assert client.budget() == saved
    client.login("U002", "demo")
    assert client.budget()["status"] == "not_configured"
    assert client.stats("2026-11-01", "2026-11-30")["totals"]["expense_vnd"] == 0
