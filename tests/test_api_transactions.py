"""K2-02: real HTTP/SQLite acceptance for the merged K1 CRUD contract."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import threading

from fastapi.testclient import TestClient
import jsonschema
import pytest
import yaml

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.seed import seed_demo
from finance_ml.schema import CANONICAL_CATEGORIES, ESSENTIAL_CATEGORIES


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
BASE = {
    "transaction_id": "demo_tx", "timestamp": "2026-08-21T10:00:00+07:00",
    "type": "expense", "amount_vnd": 100_000, "category": "food",
    "is_internal_transfer": False,
}


class Clock:
    instant = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)

    def now(self):
        return self.instant

    def monotonic(self):
        return 1000.0


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("crud-template") / "template.sqlite3")
    db.initialize()
    seed_demo(db, ROOT / "data/demo/k1_demo_manifest.json")
    return db


@pytest.fixture
def db(tmp_path, template_db):
    path = tmp_path / "crud.sqlite3"
    shutil.copyfile(template_db.path, path)
    db = Database(path)
    with db.connect() as conn, conn:
        conn.execute("DELETE FROM transactions")
    return db


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(db, clock):
    with TestClient(create_app(db.path, clock=clock), raise_server_exceptions=False) as client:
        yield client


def auth(client, user="user_001"):
    result = client.post("/auth/login", json={"user_id": user, "password": "demo"})
    assert result.status_code == 200
    return {"Authorization": "Bearer " + result.json()["access_token"]}


@pytest.fixture
def headers(client):
    return auth(client)


def create(client, headers, tx_id="demo_tx", **changes):
    response = client.post("/transactions", headers=headers,
                           json={**BASE, "transaction_id": tx_id, **changes})
    assert response.status_code == 201, response.text
    return response.json()


def schema(response, name):
    jsonschema.Draft202012Validator(
        {"$ref": f"#/components/schemas/{name}", **CONTRACT},
        format_checker=jsonschema.FormatChecker(),
    ).validate(response.json())


def error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    schema(response, "ErrorResponse")
    assert "Traceback" not in response.text


def feedback(db, user="user_001", tx_id="demo_tx"):
    with db.connect() as conn, conn:
        for version in ("v1.0.0", "v1.1.0"):
            conn.execute("INSERT INTO anomaly_feedback VALUES (?,?,?,?,?)",
                         (user, tx_id, version, 1, "2026-08-21T12:00:00+07:00"))


def feedback_rows(db):
    with db.connect() as conn:
        return [tuple(row) for row in conn.execute(
            "SELECT * FROM anomaly_feedback ORDER BY user_id,transaction_id,model_version")]


def test_http_crud_round_trip_and_restart(client, headers, db, clock):
    response = client.post("/transactions", headers=headers, json=BASE)
    assert response.status_code == 201 and response.headers["location"] == "/transactions/demo_tx"
    schema(response, "Transaction")
    expected = {**BASE, "timestamp": "2026-08-21T10:00:00.000000+07:00",
                "note": None, "user_id": "user_001", "wallet_id": response.json()["wallet_id"],
                "source": "cash", "provider_transaction_id": None, "provider_content": None,
                "classification_source": "manual", "classification_model_version": None, "needs_review": False, "transfer_id": None,
                "custom_category_id": None, "custom_category_name": None,
                "custom_category_icon": None, "custom_category_color": None}
    assert response.json() == expected
    assert client.get(response.headers["location"], headers=headers).json() == expected
    changed = client.patch("/transactions/demo_tx", headers=headers, json={"note": "Lunch"})
    assert changed.status_code == 200 and changed.json() == {**expected, "note": "Lunch"}
    schema(changed, "Transaction")
    with TestClient(create_app(db.path, clock=clock)) as restarted:
        assert restarted.get("/transactions/demo_tx", headers=headers).json() == changed.json()
    cleared = client.patch("/transactions/demo_tx", headers=headers, json={"note": None})
    assert cleared.status_code == 200 and cleared.json()["note"] is None
    removed = client.delete("/transactions/demo_tx", headers=headers)
    assert removed.status_code == 204 and removed.content == b""
    error(client.get("/transactions/demo_tx", headers=headers), 404, "NOT_FOUND")


def test_categories_follow_canonical_dictionary(client, headers):
    response = client.get("/categories", headers=headers)
    assert response.status_code == 200
    schema(response, "CategoryList")
    items = response.json()["items"]
    assert [row["code"] for row in items] == list(CANONICAL_CATEGORIES)
    assert {row["code"] for row in items if row["is_essential"]} == ESSENTIAL_CATEGORIES
    labels = {row["code"]: row["label"] for row in items}
    assert labels["food"] == "Ăn uống" and labels["transfer"] == "Chuyển nội bộ"


@pytest.mark.parametrize("changes", [
    {"transaction_id": ""}, {"transaction_id": "_bad"}, {"transaction_id": "x" * 129},
    {"transaction_id": "bad id"}, {"transaction_id": "đemo"},
    {"amount_vnd": 0}, {"amount_vnd": -1}, {"amount_vnd": 1.0},
    {"amount_vnd": "1"}, {"amount_vnd": True}, {"amount_vnd": 9_007_199_254_740_992},
    {"category": "unknown"}, {"type": "transfer"},
    {"category": "transfer"}, {"is_internal_transfer": True}, {"is_internal_transfer": 1},
    {"note": 17}, {"note": "x" * 2001}, {"user_id": "user_002"}, {"extra": 1},
    *[{key: None} for key in BASE],
])
def test_post_validation_preserves_database(client, headers, db, changes):
    error(client.post("/transactions", headers=headers, json={**BASE, **changes}), 422, "VALIDATION_ERROR")
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM transactions").fetchone()[0] == 0


@pytest.mark.parametrize("timestamp", [
    "2026-08-21", "2026-08-21T10:00:00", "2026-02-30T10:00:00+07:00",
    "2026-08-21T10:00:00.1234561+07:00", "2026-08-21T10:00:00.1234560+07:00",
    "2026-08-21T10:00:00+00:60", "2026-08-21T10:00:00+07:99",
    "2026-08-21T10:00:00+24:00", "9999-12-31T23:59:59-23:59",
    "0001-01-01T00:00:00+23:59", 123,
])
def test_post_and_patch_reject_original_invalid_timestamp(client, headers, timestamp):
    create(client, headers)
    for response in (
        client.post("/transactions", headers=headers, json={**BASE, "transaction_id": "new", "timestamp": timestamp}),
        client.patch("/transactions/demo_tx", headers=headers, json={"timestamp": timestamp}),
    ):
        error(response, 422, "VALIDATION_ERROR")
        assert any(detail["field"] == "timestamp" for detail in response.json()["error"]["details"])


@pytest.mark.parametrize("patch", [
    {}, {"transaction_id": "renamed"}, {"user_id": "user_002"}, {"extra": 1},
    {"amount_vnd": True}, {"amount_vnd": 1.0}, {"amount_vnd": "1"},
    {"amount_vnd": 0}, {"note": "x" * 2001}, {"category": "transfer"},
    {"is_internal_transfer": True}, {"type": "transfer"}, {"category": "unknown"},
    *[{key: None} for key in BASE if key != "transaction_id"],
])
def test_patch_validation_is_atomic(client, headers, db, patch):
    original = create(client, headers, note="keep")
    feedback(db)
    before = feedback_rows(db)
    error(client.patch("/transactions/demo_tx", headers=headers, json=patch), 422, "VALIDATION_ERROR")
    assert client.get("/transactions/demo_tx", headers=headers).json() == original
    assert feedback_rows(db) == before


def test_transfer_and_money_boundaries(client, headers):
    created = create(client, headers, amount_vnd=9_007_199_254_740_991,
                     category="transfer", is_internal_transfer=True, note="x" * 2000)
    assert type(created["amount_vnd"]) is int and created["is_internal_transfer"] is True
    response = client.patch("/transactions/demo_tx", headers=headers,
                            json={"category": "salary", "is_internal_transfer": False, "type": "income", "amount_vnd": 1})
    assert response.status_code == 200
    schema(response, "Transaction")


def test_same_id_is_independent_between_users_and_foreign_ids_are_hidden(client, headers, db):
    other = auth(client, "user_002")
    create(client, headers, amount_vnd=100)
    create(client, other, amount_vnd=200)
    create(client, other, "foreign_only")
    feedback(db)
    feedback(db, "user_002")
    for method, kwargs in [("GET", {}), ("PATCH", {"json": {"note": "attack"}}), ("DELETE", {})]:
        foreign = client.request(method, "/transactions/foreign_only", headers=headers, **kwargs)
        missing = client.request(method, "/transactions/nonexistent", headers=headers, **kwargs)
        error(foreign, 404, "NOT_FOUND")
        assert foreign.json() == missing.json()
    assert client.patch("/transactions/demo_tx", headers=headers, json={"amount_vnd": 300}).status_code == 200
    assert client.get("/transactions/demo_tx", headers=other).json()["amount_vnd"] == 200
    assert client.delete("/transactions/demo_tx", headers=headers).status_code == 204
    assert {row[0] for row in feedback_rows(db)} == {"user_002"}
    assert client.get("/transactions", headers=headers).json()["total"] == 0
    assert client.get("/transactions", headers=other).json()["total"] == 2


@pytest.mark.parametrize("state", ["missing", "invalid", "expired", "revoked"])
def test_all_crud_operations_require_a_valid_session(client, headers, clock, state):
    if state == "missing":
        headers = {}
    elif state == "invalid":
        headers = {"Authorization": "Bearer " + "x" * 32}
    elif state == "expired":
        clock.instant += timedelta(hours=8)
    else:
        assert client.post("/auth/logout", headers=headers).status_code == 204
    for method, path, kwargs in [
        ("GET", "/categories", {}), ("GET", "/transactions", {}),
        ("POST", "/transactions", {"json": BASE}), ("GET", "/transactions/demo_tx", {}),
        ("PATCH", "/transactions/demo_tx", {"json": {"note": "x"}}),
        ("DELETE", "/transactions/demo_tx", {}),
    ]:
        response = client.request(method, path, headers=headers, **kwargs)
        error(response, 401, "UNAUTHENTICATED")
        assert response.headers["www-authenticate"] == "Bearer"


def test_duplicate_post_is_atomic_under_concurrency(client, headers, db):
    barrier = threading.Barrier(2)
    def post():
        barrier.wait(timeout=5)
        return client.post("/transactions", headers=headers, json=BASE)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: post(), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    error(next(response for response in responses if response.status_code == 409), 409, "DUPLICATE_TRANSACTION")
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM transactions").fetchone()[0] == 1


def test_filters_local_date_order_pagination_and_empty_page(client, headers):
    create(client, headers, "boundary", timestamp="2026-08-21T00:30:00+08:00")
    create(client, headers, "a", type="income", category="salary")
    create(client, headers, "b")
    create(client, headers, "late", timestamp="2026-08-21T23:59:59.999999+07:00")
    create(client, headers, "future", timestamp="2026-08-22T00:00:00+07:00")
    create(client, auth(client, "user_002"), "other")
    response = client.get("/transactions", headers=headers,
                          params={"start_date": "2026-08-21", "end_date": "2026-08-21", "limit": 2, "offset": 1})
    assert response.status_code == 200
    schema(response, "TransactionPage")
    assert response.json() == {"items": response.json()["items"], "total": 3, "limit": 2, "offset": 1, "revision": response.json()["revision"], "next_cursor": None, "summary": {"income_vnd": "100000", "expense_vnd": "200000", "net_vnd": "-100000"}}
    assert [row["transaction_id"] for row in response.json()["items"]] == ["a", "b"]
    assert client.get("/transactions", headers=headers).json()["total"] == 5
    for params, expected in [
        ({"type": "income"}, ["a"]), ({"category": "salary"}, ["a"]),
        ({"start_date": "2026-08-22"}, ["future"]), ({"end_date": "2026-08-20"}, ["boundary"]),
        ({"start_date": "2026-08-21", "end_date": "2026-08-21", "type": "income", "category": "salary"}, ["a"]),
    ]:
        result = client.get("/transactions", headers=headers, params=params)
        assert result.status_code == 200
        assert [row["transaction_id"] for row in result.json()["items"]] == expected
    assert client.get("/transactions", headers=headers, params={"offset": 10}).json() == {
        "items": [], "total": 5, "limit": 50, "offset": 10, "revision": response.json()["revision"], "next_cursor": None, "summary": {"income_vnd": "100000", "expense_vnd": "400000", "net_vnd": "-300000"}}
    large_offset = 2**64
    assert client.get("/transactions", headers=headers, params={"offset": large_offset}).json() == {
        "items": [], "total": 5, "limit": 50, "offset": large_offset, "revision": response.json()["revision"], "next_cursor": None, "summary": {"income_vnd": "100000", "expense_vnd": "400000", "net_vnd": "-300000"}}
    assert client.get("/transactions", headers=headers, params={"end_date": "0001-01-01"}).json()["total"] == 0
    assert client.get("/transactions", headers=headers, params={"end_date": "9999-12-31"}).json()["total"] == 5


@pytest.mark.parametrize("params", [
    {"limit": 0}, {"limit": 101}, {"limit": "false"}, {"offset": -1}, {"offset": "1.5"},
    {"start_date": "2026-02-30"}, {"start_date": "20260821"}, {"end_date": "2026-8-21"},
    {"start_date": "2026-08-22", "end_date": "2026-08-21"},
    {"type": "transfer"}, {"category": "food' OR 1=1 --"}, {"user_id": "user_002"},
])
def test_invalid_filters_are_validation_errors(client, headers, params):
    error(client.get("/transactions", headers=headers, params=params), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("tx_id", ["_bad", "bad id", "x" * 129, "đemo"])
def test_path_id_validation(client, headers, tx_id):
    for method, kwargs in [("GET", {}), ("PATCH", {"json": {"note": "x"}}), ("DELETE", {})]:
        error(client.request(method, f"/transactions/{tx_id}", headers=headers, **kwargs), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("patch,keep", [
    ({"note": "changed"}, True), ({"note": None}, True), ({"amount_vnd": 100_000}, True),
    ({"timestamp": "2026-08-21T03:00:00Z"}, True),
    ({"timestamp": "2026-08-21T10:00:00.000001+07:00"}, False),
    ({"amount_vnd": 100_001}, False), ({"type": "income"}, False),
    ({"category": "shopping"}, False), ({"category": "transfer", "is_internal_transfer": True}, False),
])
def test_patch_feedback_invalidation_uses_normalized_scoring_fields(client, headers, db, patch, keep):
    create(client, headers)
    feedback(db)
    before = feedback_rows(db)
    reply = client.patch("/transactions/demo_tx", headers=headers, json=patch)
    assert reply.status_code == 200
    assert feedback_rows(db) == (before if keep else [])


@pytest.mark.parametrize("operation", ["patch", "delete"])
def test_write_failures_roll_back_transaction_and_feedback(client, headers, db, operation):
    original = create(client, headers)
    feedback(db)
    before = feedback_rows(db)
    with db.connect() as conn:
        conn.execute("""CREATE TRIGGER reject_feedback_delete BEFORE DELETE ON anomaly_feedback
                        BEGIN SELECT RAISE(ABORT, 'injected rollback test'); END""")
    kwargs = {"json": {"amount_vnd": 200_000}} if operation == "patch" else {}
    reply = client.request(operation.upper(), "/transactions/demo_tx", headers=headers, **kwargs)
    error(reply, 500, "INTERNAL_ERROR")
    assert "injected" not in reply.text
    assert client.get("/transactions/demo_tx", headers=headers).json() == original
    assert feedback_rows(db) == before


def test_concurrent_patches_merge_against_latest_row(client, headers):
    create(client, headers)
    barrier = threading.Barrier(2)
    def patch(change):
        barrier.wait(timeout=5)
        return client.patch("/transactions/demo_tx", headers=headers, json=change)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(patch, [{"amount_vnd": 200_000}, {"note": "also saved"}]))
    assert all(reply.status_code == 200 for reply in replies)
    row = client.get("/transactions/demo_tx", headers=headers).json()
    assert (row["amount_vnd"], row["note"]) == (200_000, "also saved")


def test_list_count_and_items_share_a_read_snapshot(client, headers, db, monkeypatch):
    create(client, headers)
    with db.connect() as conn:
        assert conn.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    original_connect = client.app.state.db.connect
    writes, failures = [], []
    def writer():
        try:
            with db.connect() as conn, conn:
                conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)",
                             ("user_001", "during_list", "2026-08-22T00:00:00.000000+07:00",
                              "expense", 1, "food", 0, None))
            writes.append(True)
        except Exception as exc:
            failures.append(exc)
    @contextmanager
    def concurrent_connect():
        with original_connect() as conn:
            reads = 0
            def trace(sql):
                nonlocal reads
                if sql.upper().startswith("SELECT") and "FROM TRANSACTIONS" in sql.upper():
                    reads += 1
                    if reads == 2:
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            pool.submit(writer).result(timeout=10)
            conn.set_trace_callback(trace)
            yield conn
    monkeypatch.setattr(client.app.state.db, "connect", concurrent_connect)
    result = client.get("/transactions", headers=headers)
    assert result.status_code == 200
    assert not failures and writes == [True]
    assert result.json()["total"] == len(result.json()["items"]) == 1
    assert result.json()["items"][0]["transaction_id"] == "demo_tx"
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM transactions").fetchone()[0] == 2


def test_crud_preserves_confirmed_history_and_treats_notes_as_data(client, headers):
    before = client.get("/auth/me", headers=headers).json()
    note = "Robert'); DROP TABLE users; --"
    create(client, headers, "outside", timestamp="2026-12-07T00:00:00Z", note=note)
    assert client.get("/transactions/outside", headers=headers).json()["note"] == note
    assert client.patch("/transactions/outside", headers=headers,
                        json={"timestamp": "2025-01-01T00:00:00+07:00"}).status_code == 200
    assert client.delete("/transactions/outside", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).json() == before
