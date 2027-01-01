"""K2-04: HTTP/SQLite acceptance traced to issue #9 and K1 F2/F5."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import sqlite3

from fastapi.testclient import TestClient
import jsonschema
import pytest
import yaml

from finance_api.app import create_app
from finance_api.db import Database, SCHEMA_VERSION
from finance_api.models import SeedTransaction
from finance_api.seed import seed_demo


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
BUDGET = dict(monthly_income_vnd=8_000_000, essential_expense_vnd=4_000_000,
              discretionary_expense_vnd=3_000_000, target_vnd=12_000_000,
              current_savings_vnd=2_000_000)
MAX_MONEY = 9_007_199_254_740_991


class Clock:
    def __init__(self):
        self.instant = datetime(2026, 12, 7, 13, tzinfo=timezone.utc)

    def now(self):
        return self.instant

    def monotonic(self):
        return 1000.0


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("stats-template") / "template.sqlite3")
    db.initialize()
    seed_demo(db, ROOT / "data/demo/k1_demo_manifest.json")
    with db.connect() as conn, conn:
        conn.execute("DELETE FROM transactions")
    return db


@pytest.fixture
def db(tmp_path, template_db):
    path = tmp_path / "stats.sqlite3"
    shutil.copyfile(template_db.path, path)
    return Database(path)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(db, clock):
    with TestClient(create_app(db.path, clock=clock), raise_server_exceptions=False) as client:
        yield client


def auth(client, user="user_001"):
    response = client.post("/auth/login", json={"user_id": user, "password": "demo"})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.fixture
def headers(client):
    return auth(client)


def add(db, ident="tx", day="2026-11-09", amount=100, kind="expense", category="food",
        user="user_001", transfer=False, timestamp=None):
    record = SeedTransaction(transaction_id=ident, user_id=user,
                             timestamp=timestamp or f"{day}T12:00:00+07:00", type=kind,
                             amount_vnd=amount, category=category, is_internal_transfer=transfer)
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", (
            record.user_id, record.transaction_id, record.timestamp, record.type,
            record.amount_vnd, record.category, int(record.is_internal_transfer), record.note))


def test_month_drivers_snapshot_and_auth(db, client, headers):
    url = "/stats/spending-drivers"
    assert client.get(url).status_code == 401
    for invalid in ("user_id=user_002", "as_of_date=2026-02-30", "as_of_date=0001-01-01"):
        assert client.get(url + "?" + invalid, headers=headers).status_code == 422
    add(db, "a", "2026-07-21", 100)
    add(db, "b", "2026-08-21", 170)
    add(db, "c", "2026-08-20", 45, category="shopping")
    add(db, "old", "2026-07-22")
    add(db, "other", "2026-08-21", user="user_002")
    add(db, "income", "2026-08-21", kind="income", category="salary")
    add(db, "transfer", "2026-08-21", transfer=True, category="transfer")
    response = client.get(url+"?as_of_date=2027-01-01", headers=headers)
    assert response.status_code == 200, response.text
    schema(response, "SpendingDrivers")
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["as_of_date"] == "2026-08-21"
    assert body["summary"]["delta_vnd"] == sum(d["delta_vnd"] for d in body["drivers"]) == 115
    assert sum(body["daily_totals"]["current"]) == 215
    assert body["drivers"][0]["evidence"] == [{"service":None, "previous_ids":["a"], "current_ids":["b"]}]
    assert body["revision"] == client.get("/transactions",headers=headers).json()["revision"]
    add(db, "new", "2026-08-01", 10)
    assert body["revision"] != client.get(url,headers=headers).json()["revision"]


def load_duy(db):
    with (ROOT / "contracts/samples/http_stats_duy.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            add(db, row["transaction_id"], amount=int(row["amount_vnd"]), kind=row["type"],
                category=row["category"], transfer=row["is_internal_transfer"] == "true",
                timestamp=row["timestamp"])


def schema(response, name):
    jsonschema.Draft202012Validator({**CONTRACT, "$ref": f"#/components/schemas/{name}"},
                                   format_checker=jsonschema.FormatChecker()).validate(response.json())


def get_stats(client, headers, start=None, end=None):
    params = {} if start is None else {"start_date": start, "end_date": end}
    response = client.get("/stats", headers=headers, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    schema(response, "StatsResult")
    return response.json()


def error(response, status=422, code="VALIDATION_ERROR"):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    schema(response, "ErrorResponse")
    assert "Traceback" not in response.text


def test_duy_totals_categories_weeks_and_equal_length_comparison(client, headers, db):
    load_duy(db)
    result = get_stats(client, headers)
    assert result["user_id"] == "user_001" and result["unit"] == "VND"
    assert result["period"] == {"start_date": "2026-11-01", "end_date": "2026-11-13"}
    assert result["totals"] == dict(income_vnd=8_000_000, expense_vnd=750_000, balance_vnd=7_250_000)
    assert result["categories"] == [
        dict(category="food", expense_vnd=300_000, share=0.4),
        dict(category="shopping", expense_vnd=300_000, share=0.4),
        dict(category="transport", expense_vnd=150_000, share=0.2),
    ]
    assert result["weeks"] == [
        dict(week_start_date="2026-10-26", income_vnd=8_000_000, expense_vnd=0),
        dict(week_start_date="2026-11-02", income_vnd=0, expense_vnd=170_000),
        dict(week_start_date="2026-11-09", income_vnd=0, expense_vnd=580_000),
    ]
    assert result["comparison"]["previous_period"] == {"start_date": "2026-10-19", "end_date": "2026-10-31"}
    current = get_stats(client, headers, "2026-11-09", "2026-11-15")
    comparison = current["comparison"]
    assert comparison["previous_period"] == {"start_date": "2026-11-02", "end_date": "2026-11-08"}
    assert (comparison["previous_expense_vnd"], comparison["current_expense_vnd"], comparison["status"]) == (170_000, 580_000, "comparable")
    assert comparison["change_percent"] == pytest.approx(241.1764705882353)
    assert comparison["categories"] == [
        dict(category="food", previous_expense_vnd=120_000, current_expense_vnd=180_000,
             change_percent=50.0, status="comparable", is_strong_increase=True),
        dict(category="shopping", previous_expense_vnd=0, current_expense_vnd=300_000,
             change_percent=None, status="new_spending", is_strong_increase=False),
        dict(category="transport", previous_expense_vnd=50_000, current_expense_vnd=100_000,
             change_percent=100.0, status="comparable", is_strong_increase=True),
    ]
    extended = get_stats(client, headers, "2026-11-01", "2026-11-22")
    assert extended["weeks"][-1] == dict(week_start_date="2026-11-16", income_vnd=0, expense_vnd=0)


def test_empty_user_and_explicit_empty_period(client, headers):
    result = get_stats(client, headers)
    assert result == dict(user_id="user_001", unit="VND", period=dict(start_date=None, end_date=None),
                          totals=dict(income_vnd=0, expense_vnd=0, balance_vnd=0),
                          categories=[], weeks=[], comparison=None)
    selected = get_stats(client, headers, "2026-11-04", "2026-11-10")
    assert selected["period"] == dict(start_date="2026-11-04", end_date="2026-11-10")
    assert selected["categories"] == []
    assert selected["weeks"] == [dict(week_start_date=day, income_vnd=0, expense_vnd=0)
                                  for day in ("2026-11-02", "2026-11-09")]
    assert selected["comparison"] == dict(
        previous_period=dict(start_date="2026-10-28", end_date="2026-11-03"),
        previous_expense_vnd=0, current_expense_vnd=0, change_percent=None,
        status="no_previous_spending", categories=[])


def test_default_range_includes_income_and_both_transfer_directions(client, headers, db):
    add(db, "first", "2026-10-31", kind="income", category="transfer", transfer=True)
    add(db, "salary", "2026-11-01", amount=1000, kind="income", category="salary")
    add(db, "last", "2026-11-09", category="transfer", transfer=True)
    result = get_stats(client, headers)
    assert result["period"] == dict(start_date="2026-10-31", end_date="2026-11-09")
    assert result["totals"] == dict(income_vnd=1000, expense_vnd=0, balance_vnd=1000)
    assert result["categories"] == []
    assert result["comparison"]["status"] == "no_previous_spending"


@pytest.mark.parametrize("previous,current,status,percent,strong", [
    (0, 0, "no_previous_spending", None, False), (0, 100, "new_spending", None, False),
    (100, 0, "comparable", -100, False), (100, 119, "comparable", 19, False),
    (100, 120, "comparable", 20, True), (100, 121, "comparable", 21, True),
    (100, 50, "comparable", -50, False),
])
def test_category_comparison_zero_decrease_and_20_percent_boundary(client, headers, db, previous, current, status, percent, strong):
    if previous:
        add(db, "old", "2026-11-08", previous)
    if current:
        add(db, "new", "2026-11-09", current)
    result = get_stats(client, headers, "2026-11-09", "2026-11-09")
    comparison = result["comparison"]
    assert (comparison["status"], comparison["change_percent"]) == (status, percent)
    expected = [] if not (previous or current) else [dict(
        category="food", previous_expense_vnd=previous, current_expense_vnd=current,
        change_percent=percent, status=status, is_strong_increase=strong)]
    assert comparison["categories"] == expected


def test_day_boundary_timezone_and_microseconds(client, headers, db):
    for ident, stamp, amount in [
        ("before", "2026-11-08T16:59:59.999999Z", 1000),
        ("start", "2026-11-08T17:00:00Z", 20),
        ("end", "2026-11-09T23:59:59.999999+07:00", 30),
        ("after", "2026-11-10T00:00:00+07:00", 2000),
    ]:
        add(db, ident, timestamp=stamp, amount=amount)
    result = get_stats(client, headers, "2026-11-09", "2026-11-09")
    assert result["totals"] == dict(income_vnd=0, expense_vnd=50, balance_vnd=-50)
    assert result["weeks"] == [dict(week_start_date="2026-11-09", income_vnd=0, expense_vnd=50)]
    assert result["comparison"]["previous_expense_vnd"] == 1000


@pytest.mark.parametrize("start,end,previous_start,previous_end,weeks", [
    ("2027-01-01", "2027-01-04", "2026-12-28", "2026-12-31", ["2026-12-28", "2027-01-04"]),
    ("2028-02-29", "2028-03-01", "2028-02-27", "2028-02-28", ["2028-02-28"]),
    ("9999-12-31", "9999-12-31", "9999-12-30", "9999-12-30", ["9999-12-27"]),
])
def test_calendar_year_leap_day_and_max_date(client, headers, start, end, previous_start, previous_end, weeks):
    result = get_stats(client, headers, start, end)
    assert result["comparison"]["previous_period"] == dict(start_date=previous_start, end_date=previous_end)
    assert [row["week_start_date"] for row in result["weeks"]] == weeks


@pytest.mark.parametrize("params", [
    {"start_date": "2026-11-01"}, {"end_date": "2026-11-01"},
    {"start_date": "2026-11-02", "end_date": "2026-11-01"},
    {"start_date": "2026-02-29", "end_date": "2026-03-01"},
    {"start_date": "2026-1-01", "end_date": "2026-11-01"},
    {"start_date": "2026-11-01T00:00:00", "end_date": "2026-11-01"},
    {"start_date": "", "end_date": ""}, {"user_id": "user_002"},
    {"limit": "50"}, {"type": "expense"}, {"category": "food"},
    {"start_date": "0001-01-01", "end_date": "0001-01-01"},
    {"start_date": "0001-01-02", "end_date": "0001-01-04"},
])
def test_invalid_stats_query_is_422(client, headers, params):
    error(client.get("/stats", headers=headers, params=params))


def test_default_unrepresentable_previous_period_is_422(client, headers, db):
    add(db, day="0001-01-01")
    error(client.get("/stats", headers=headers))


def test_money_totals_exceed_int64_without_overflow_or_float_loss(client, headers, db):
    with db.connect() as conn, conn:
        conn.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", [
            ("user_001", f"big-{i}", "2026-11-09T12:00:00.000000+07:00", "expense", MAX_MONEY, "food", 0, None)
            for i in range(1025)])
    result = get_stats(client, headers)
    # (2**53 - 1) * (2**10 + 1) = 2**63 + 2**53 - 2**10 - 1.
    assert result["totals"] == dict(income_vnd=0, expense_vnd=9_232_379_236_109_515_775,
                                     balance_vnd=-9_232_379_236_109_515_775)
    assert result["categories"][0]["expense_vnd"] == result["weeks"][0]["expense_vnd"] == 9_232_379_236_109_515_775


def test_stats_and_budget_are_scoped_to_session(client, headers, db):
    other = auth(client, "user_002")
    add(db, amount=120)
    add(db, amount=9999, user="user_002", day="2020-01-01")
    assert get_stats(client, headers)["totals"]["expense_vnd"] == 120
    assert get_stats(client, other)["totals"]["expense_vnd"] == 9999
    assert client.put("/budget", headers=headers, json=BUDGET).status_code == 200
    assert client.get("/budget", headers=other).json() == dict(status="not_configured", budget=None)
    other_budget = {key: 42 for key in BUDGET}
    assert client.put("/budget", headers=other, json=other_budget).status_code == 200
    assert client.get("/budget", headers=headers).json()["budget"]["target_vnd"] == 12_000_000


@pytest.mark.parametrize("method,path", [("GET", "/stats"), ("GET", "/budget"), ("PUT", "/budget")])
@pytest.mark.parametrize("state", ["missing", "malformed", "unknown", "expired", "revoked"])
def test_all_new_operations_require_live_session(client, headers, clock, method, path, state):
    request_headers = headers
    if state == "missing":
        request_headers = {}
    elif state == "malformed":
        request_headers = {"Authorization": "Basic bad"}
    elif state == "unknown":
        request_headers = {"Authorization": "Bearer " + "a" * 43}
    elif state == "expired":
        clock.instant += timedelta(hours=8)
    else:
        assert client.post("/auth/logout", headers=headers).status_code == 204
    response = client.request(method, path, headers=request_headers,
                              **({"json": BUDGET} if method == "PUT" else {}))
    error(response, 401, "UNAUTHENTICATED")
    assert response.headers["www-authenticate"] == "Bearer"


def test_budget_round_trip_replace_restart_and_metadata(client, headers, db, clock):
    load_duy(db)
    metadata = client.get("/auth/me", headers=headers).json()
    before = get_stats(client, headers)
    missing = client.get("/budget", headers=headers)
    schema(missing, "BudgetResult")
    assert missing.json() == dict(status="not_configured", budget=None)
    saved = client.put("/budget", headers=headers, json=BUDGET)
    assert saved.status_code == 200
    assert saved.headers["cache-control"] == "no-store"
    schema(saved, "BudgetResult")
    expected = dict(status="configured", budget={**BUDGET, "user_id": "user_001", "updated_at": "2026-12-07T20:00:00+07:00"})
    assert saved.json() == expected
    read = client.get("/budget", headers=headers)
    assert read.json() == expected and read.headers["cache-control"] == "no-store"
    assert get_stats(client, headers) == before
    assert client.get("/auth/me", headers=headers).json() == metadata
    clock.instant += timedelta(seconds=1)
    replaced = {key: 0 for key in BUDGET}
    result = client.put("/budget", headers=headers, json=replaced)
    assert result.status_code == 200
    with TestClient(create_app(db.path, clock=clock)) as restarted:
        assert restarted.get("/budget", headers=headers).json() == result.json()
    assert result.json()["budget"] == {**replaced, "user_id": "user_001", "updated_at": "2026-12-07T20:00:01+07:00"}
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM budgets").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


@pytest.mark.parametrize("changes", [
    {"target_vnd": 0}, {"current_savings_vnd": 12_000_000},
    {"discretionary_expense_vnd": 0}, {"monthly_income_vnd": 0},
    {key: MAX_MONEY for key in BUDGET},
])
def test_budget_accepts_valid_f5_edges(client, headers, changes):
    payload = {**BUDGET, **changes}
    response = client.put("/budget", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    schema(response, "BudgetResult")
    assert {key: response.json()["budget"][key] for key in BUDGET} == payload


@pytest.mark.parametrize("field", list(BUDGET))
@pytest.mark.parametrize("invalid", [-1, MAX_MONEY + 1, True, 1.0, "1", None])
def test_budget_rejects_invalid_money_without_modification(client, headers, field, invalid):
    saved = client.put("/budget", headers=headers, json=BUDGET)
    assert saved.status_code == 200
    error(client.put("/budget", headers=headers, json={**BUDGET, field: invalid}))
    assert client.get("/budget", headers=headers).json() == saved.json()


@pytest.mark.parametrize("field", list(BUDGET))
def test_budget_requires_all_five_values(client, headers, field):
    payload = {key: value for key, value in BUDGET.items() if key != field}
    error(client.put("/budget", headers=headers, json=payload))
    assert client.get("/budget", headers=headers).json() == dict(status="not_configured", budget=None)


@pytest.mark.parametrize("extra", [{"user_id": "user_002"}, {"updated_at": "2026-01-01T00:00:00Z"}, {"unknown": 1}])
def test_budget_rejects_owner_timestamp_and_unknown_fields(client, headers, extra):
    error(client.put("/budget", headers=headers, json={**BUDGET, **extra}))


def test_budget_write_error_rolls_back_and_hides_database_details(client, headers, db):
    initial = client.put("/budget", headers=headers, json=BUDGET)
    assert initial.status_code == 200
    with db.connect() as conn, conn:
        conn.execute("""CREATE TRIGGER fail_budget AFTER UPDATE ON budgets
                     BEGIN SELECT RAISE(ABORT, 'private database failure'); END""")
    error(client.put("/budget", headers=headers, json={key: 42 for key in BUDGET}), 500, "INTERNAL_ERROR")
    assert client.get("/budget", headers=headers).json() == initial.json()


def test_concurrent_budget_puts_return_their_own_complete_record(client, headers):
    first = {key: 111 for key in BUDGET}
    second = {key: 222 for key in BUDGET}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda payload: client.put("/budget", headers=headers, json=payload), [first, second]))
    for payload, response in zip([first, second], responses):
        assert response.status_code == 200, response.text
        assert {key: response.json()["budget"][key] for key in BUDGET} == payload
    final = client.get("/budget", headers=headers).json()["budget"]
    assert {key: final[key] for key in BUDGET} in [first, second]


def test_stats_uses_one_read_snapshot_for_range_and_aggregates(client, headers, db, monkeypatch):
    add(db, amount=100)
    with db.connect() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
    original = Database.connect
    fired = []

    class Connection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            cursor = super().execute(sql, parameters)
            if "min(timestamp)" in sql.lower() and not fired:
                cursor.fetchall()  # Materialize the range before the other writer commits.
                fired.append(True)
                with original(db) as writer, writer:
                    writer.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", (
                        "user_001", "concurrent", "2026-11-10T12:00:00.000000+07:00", "expense", 900, "food", 0, None))
                # Re-execute within the same snapshot to return an unconsumed cursor.
                return super().execute(sql, parameters)
            return cursor

    @contextmanager
    def connect(database):
        conn = sqlite3.connect(database.path, factory=Connection)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
        finally:
            conn.close()

    monkeypatch.setattr(Database, "connect", connect)
    result = get_stats(client, headers)
    assert fired
    assert result["period"] == dict(start_date="2026-11-09", end_date="2026-11-09")
    assert result["totals"]["expense_vnd"] == 100
    assert sum(row["expense_vnd"] for row in result["weeks"]) == 100
    assert sum(row["expense_vnd"] for row in result["categories"]) == 100
    assert get_stats(client, headers)["totals"]["expense_vnd"] == 1000


def test_http_manual_crud_changes_reconcile_statistics_and_budget(client, headers):
    import json
    rows = json.loads((ROOT / "qa/fixtures/manual_transactions.json").read_text(encoding="utf-8"))
    for row in rows:
        assert client.post('/transactions',headers=headers,json=row).status_code == 201
    assert get_stats(client, headers)["totals"] == dict(income_vnd=8_000_000, expense_vnd=750_000, balance_vnd=7_250_000)

    other = auth(client, "user_002")
    body = dict(transaction_id="GD002", timestamp="2026-11-02T12:00:00+07:00", type="expense",
                amount_vnd=9_999, category="food", is_internal_transfer=False)
    assert client.post("/transactions", headers=other, json=body).status_code == 201
    assert get_stats(client, other)["totals"]["expense_vnd"] == 9_999
    assert get_stats(client, headers)["totals"]["expense_vnd"] == 750_000

    assert client.patch("/transactions/GD002", headers=headers, json={"amount_vnd": 220_000}).status_code == 200
    assert get_stats(client, headers)["totals"]["expense_vnd"] == 850_000
    assert client.post("/transactions", headers=headers, json={
        **body, "transaction_id": "new_json", "amount_vnd": 50_000}).status_code == 201
    assert get_stats(client, headers)["totals"]["expense_vnd"] == 900_000
    assert client.patch("/transactions/GD007", headers=headers, json={
        "category": "shopping", "is_internal_transfer": False}).status_code == 200
    assert get_stats(client, headers)["totals"]["expense_vnd"] == 1_400_000
    assert client.post("/transactions", headers=headers, json={
        **body, "transaction_id": "hidden_transfer", "type": "income", "amount_vnd": 1_000_000,
        "category": "transfer", "is_internal_transfer": True}).status_code == 201
    assert client.delete("/transactions/GD005", headers=headers).status_code == 204
    result = get_stats(client, headers)
    assert result["totals"] == dict(income_vnd=8_000_000, expense_vnd=1_100_000, balance_vnd=6_900_000)
    assert sum(row["expense_vnd"] for row in result["categories"]) == 1_100_000
    assert sum(row["expense_vnd"] for row in result["weeks"]) == 1_100_000
    assert {row["category"]: row["expense_vnd"] for row in result["categories"]} == {
        "food": 450_000, "shopping": 500_000, "transport": 150_000}

    saved = client.put("/budget", headers=headers, json=BUDGET)
    assert saved.status_code == 200
    assert get_stats(client, headers) == result
    duplicate = client.post('/transactions',headers=headers,json=rows[0])
    assert duplicate.status_code == 409
    invalid = client.post('/transactions',headers=headers,json={**rows[0], 'transaction_id':'invalid-new','amount_vnd':-1})
    assert invalid.status_code == 422
    assert get_stats(client, headers) == result
    assert client.get("/budget", headers=headers).json() == saved.json()
    assert get_stats(client, other)["totals"]["expense_vnd"] == 9_999
