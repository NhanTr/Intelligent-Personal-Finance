"""K2-03: canonical CSV HTTP/SQLite acceptance from #15 and contract 0.2.0."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import shutil
import threading

from fastapi.testclient import TestClient
import jsonschema
import pandas as pd
import pytest
import yaml

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.seed import seed_demo
from finance_ml.data.cleaning import clean_transactions


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
COLUMNS = ["transaction_id", "timestamp", "type", "amount_vnd", "category", "is_internal_transfer", "note"]
BASE = dict(transaction_id="csv_tx", timestamp="2026-11-09T12:00:00+07:00", type="expense",
            amount_vnd="80000", category="food", is_internal_transfer="false", note="")
LIMIT = 5 * 1024 * 1024


class Clock:
    def __init__(self):
        self.instant = datetime(2026, 12, 7, 14, tzinfo=timezone.utc)

    def now(self):
        return self.instant

    def monotonic(self):
        return 1000.0


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("csv-template") / "template.sqlite3")
    db.initialize()
    seed_demo(db, ROOT / "data/demo/k1_demo_manifest.json")
    with db.connect() as conn, conn:
        conn.execute("DELETE FROM transactions")
    return db


@pytest.fixture
def db(tmp_path, template_db):
    path = tmp_path / "csv.sqlite3"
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


def payload(rows=None, columns=None, newline="\n"):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns or COLUMNS, lineterminator=newline)
    writer.writeheader()
    writer.writerows([BASE] if rows is None else rows)
    return stream.getvalue().encode("utf-8")


def upload(client, headers, raw=None):
    return client.post("/transactions/import", headers=headers,
                       files={"file": ("transactions.csv", payload() if raw is None else raw, "text/csv")})


def snapshot(db):
    with db.connect() as conn:
        return {table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1,2")]
                for table in ("users", "transactions", "budgets", "anomaly_feedback")}


def schema(response, name):
    jsonschema.Draft202012Validator({**CONTRACT, "$ref": f"#/components/schemas/{name}"},
                                   format_checker=jsonschema.FormatChecker()).validate(response.json())


def accepted(response, count):
    assert response.status_code == 200, response.text
    schema(response, "CsvImportResult")
    assert response.json()["accepted"] == count and response.json()["errors"] == []
    assert response.headers["cache-control"] == "no-store"


def rejected(response, status=422, field=None, line=None, code="VALIDATION_ERROR"):
    assert response.status_code == status, response.text
    schema(response, "CsvImportResult")
    assert response.json()["accepted"] == 0 and response.json()["errors"]
    if field is not None:
        assert any(e["field"] == field and (line is None or e["line"] == line) and e["code"] == code
                   for e in response.json()["errors"]), response.json()


def test_canonical_four_rows_round_trip_and_repeat_is_atomic(client, headers, db, clock):
    raw = (ROOT / "contracts/samples/http_transactions_valid.csv").read_bytes()
    before = snapshot(db)
    response = upload(client, headers, raw)
    accepted(response, 4)
    assert response.json()["warnings"] == []
    after = snapshot(db)
    assert after["users"] == before["users"]
    assert after["budgets"] == before["budgets"] and after["anomaly_feedback"] == before["anomaly_feedback"]
    rows = after["transactions"]
    assert len(rows) == 4 and {row[0] for row in rows} == {"user_001"}
    income = sum(row[4] for row in rows if row[3] == "income" and not row[6])
    expense = sum(row[4] for row in rows if row[3] == "expense" and not row[6])
    assert (income, expense, income - expense) == (8_000_000, 750_000, 7_250_000)
    rejected(upload(client, headers, raw), field="transaction_id", code="DUPLICATE_TRANSACTION")
    assert snapshot(db) == after
    with TestClient(create_app(db.path, clock=clock)) as restarted:
        rejected(upload(restarted, headers, raw), field="transaction_id", code="DUPLICATE_TRANSACTION")
    assert snapshot(db) == after


@pytest.mark.parametrize("bom,newline", [(False, "\n"), (True, "\n"), (False, "\r\n"), (True, "\r\n")])
def test_utf8_bom_column_order_optional_note_and_quoted_text(client, headers, db, bom, newline):
    row = {**BASE, "note": 'Bữa trưa, "cà phê"'}
    raw = payload([row], list(reversed(COLUMNS)), newline)
    accepted(upload(client, headers, (b"\xef\xbb\xbf" if bom else b"") + raw), 1)
    assert snapshot(db)["transactions"][0][7] == row["note"]
    row = {key: value for key, value in BASE.items() if key != "note"}
    row["transaction_id"] = "without_note"
    accepted(upload(client, headers, payload([row], COLUMNS[:-1])), 1)
    assert next(r for r in snapshot(db)["transactions"] if r[1] == "without_note")[7] is None


@pytest.mark.parametrize("amount,expected", [("80000.0", 80000), ("000001.000", 1), ("9007199254740991", 9_007_199_254_740_991)])
def test_csv_money_conversion_is_exact(client, headers, db, amount, expected):
    accepted(upload(client, headers, payload([{**BASE, "amount_vnd": amount}])), 1)
    assert snapshot(db)["transactions"][0][4] == expected


@pytest.mark.parametrize("flag", ["true", "false", "True", "False"])
def test_csv_boolean_spellings(client, headers, db, flag):
    transfer = flag.lower() == "true"
    row = {**BASE, "is_internal_transfer": flag, "category": "transfer" if transfer else "food"}
    accepted(upload(client, headers, payload([row])), 1)
    assert snapshot(db)["transactions"][0][6] == int(transfer)


@pytest.mark.parametrize("field,value", [
    ("transaction_id", ""), ("transaction_id", "../bad"), ("transaction_id", "x" * 129),
    ("amount_vnd", "0"), ("amount_vnd", "-1"), ("amount_vnd", "1.5"),
    ("amount_vnd", "1e3"), ("amount_vnd", "1,000"), ("amount_vnd", "80.000.000"),
    ("amount_vnd", "1 VND"), ("amount_vnd", "true"), ("amount_vnd", "9007199254740992"),
    ("amount_vnd", "9" * 5000), ("amount_vnd", ""),
    ("timestamp", "2026-11-09 12:00:00+07:00"), ("timestamp", "2026-11-09T12:00:00"),
    ("timestamp", "2026-11-09T12:00:00.1234561+07:00"),
    ("timestamp", "2026-11-09T12:00:00.1234560+07:00"),
    ("timestamp", "2026-11-09T12:00:00+00:60"), ("timestamp", "2026-02-30T12:00:00+07:00"),
    ("timestamp", "9999-12-31T23:59:59-23:00"),
    ("type", "transfer"), ("category", "Ăn uống"), ("category", ""),
    ("is_internal_transfer", "1"), ("is_internal_transfer", "TRUE"),
    ("is_internal_transfer", "true"), ("note", "x" * 2001),
])
def test_error_in_middle_row_reports_field_and_preserves_database(client, headers, db, field, value):
    before = snapshot(db)
    raw = payload([{**BASE, "transaction_id": "first"}, {**BASE, field: value}, {**BASE, "transaction_id": "last"}])
    rejected(upload(client, headers, raw), field=field, line=3)
    assert snapshot(db) == before


def test_six_fractional_digits_and_equivalent_timezone_are_preserved(client, headers, db):
    row = {**BASE, "timestamp": "2026-11-09T05:00:00.123456Z"}
    accepted(upload(client, headers, payload([row])), 1)
    assert snapshot(db)["transactions"][0][2] == "2026-11-09T12:00:00.123456+07:00"


def test_collect_errors_across_fields_rows_and_all_duplicate_lines(client, headers, db):
    rows = [{**BASE, "amount_vnd": "-1", "timestamp": "bad"},
            {**BASE, "category": "unknown", "is_internal_transfer": "maybe"},
            {**BASE, "transaction_id": "another", "type": "transfer"}]
    response = upload(client, headers, payload(rows))
    rejected(response)
    found = {(e["line"], e["field"], e["code"]) for e in response.json()["errors"]}
    assert {(2, "amount_vnd", "VALIDATION_ERROR"), (2, "timestamp", "VALIDATION_ERROR"),
            (3, "category", "VALIDATION_ERROR"), (3, "is_internal_transfer", "VALIDATION_ERROR"),
            (4, "type", "VALIDATION_ERROR"), (2, "transaction_id", "DUPLICATE_TRANSACTION"),
            (3, "transaction_id", "DUPLICATE_TRANSACTION")} <= found
    assert snapshot(db)["transactions"] == []


@pytest.mark.parametrize("raw", [b"", b"\xef\xbb\xbf", b"a,b\n", b"\xff\xfeabc", b"transaction_id;timestamp;type\n",
    payload([]), payload().replace(b"note\n", b"note,note\n"), payload().replace(b"note\n", b"other\n"),
    payload().replace(b"timestamp,", b""), payload() + b"\n", payload() + b'bad,"unterminated\n',
    payload().replace(b",false,\n", b',false,"first\nsecond"\n'),
    payload().replace(b",false,\n", b",false\n"), payload().replace(b",false,\n", b",false,,extra\n")])
def test_bad_structure_encoding_blank_rows_and_multiline_cells_are_atomic(client, headers, db, raw):
    before = snapshot(db)
    rejected(upload(client, headers, raw))
    assert snapshot(db) == before


def test_existing_duplicate_mixed_with_new_rows_never_inserts_or_replaces(client, headers, db):
    accepted(upload(client, headers), 1)
    before = snapshot(db)
    raw = payload([{**BASE, "transaction_id": "new"}, {**BASE, "amount_vnd": "99999"}])
    rejected(upload(client, headers, raw), field="transaction_id", line=3, code="DUPLICATE_TRANSACTION")
    assert snapshot(db) == before


def test_same_amount_and_time_with_different_ids_are_distinct(client, headers, db):
    accepted(upload(client, headers, payload([BASE, {**BASE, "transaction_id": "different"}])), 2)
    assert len(snapshot(db)["transactions"]) == 2


@pytest.mark.parametrize("file_owner", ["user_002", "not-a-real-owner", ""])
def test_owner_in_file_is_ignored_with_warning_and_other_user_is_unchanged(client, headers, db, file_owner):
    other = auth(client, "user_002")
    accepted(upload(client, other), 1)
    original_other = [r for r in snapshot(db)["transactions"] if r[0] == "user_002"]
    raw = payload([{**BASE, "user_id": file_owner}], COLUMNS + ["user_id"])
    response = upload(client, headers, raw)
    accepted(response, 1)
    assert response.json()["warnings"] == [dict(line=2, field="user_id", code="USER_ID_IGNORED",
        message=response.json()["warnings"][0]["message"])]
    rows = snapshot(db)["transactions"]
    assert [r for r in rows if r[0] == "user_002"] == original_other
    assert len([r for r in rows if r[0] == "user_001"]) == 1


def test_matching_owner_has_no_warning(client, headers):
    response = upload(client, headers, payload([{**BASE, "user_id": "user_001"}], COLUMNS + ["user_id"]))
    accepted(response, 1)
    assert response.json()["warnings"] == []


def multipart(raw, boundary=b"csv-boundary", ending=True, field=b"file"):
    return (b"--" + boundary + b'\r\nContent-Disposition: form-data; name="' + field
            + b'"; filename="transactions.csv"\r\nContent-Type: text/csv\r\n\r\n'
            + raw + (b"\r\n--" + boundary + b"--\r\n" if ending else b""))


def asgi_upload(app, headers, chunks, *, content_type="multipart/form-data; boundary=csv-boundary"):
    messages, reads = [], []
    chunks = list(chunks)
    raw_headers = [(b"content-type", content_type.encode())] + [(k.lower().encode(), v.encode()) for k,v in headers.items()]
    scope = dict(type="http", asgi={"version":"3.0"}, http_version="1.1", method="POST", scheme="http",
                 path="/transactions/import", raw_path=b"/transactions/import", query_string=b"", root_path="",
                 server=("127.0.0.1", 8000), client=("127.0.0.1", 6000), headers=raw_headers)

    async def receive():
        index = len(reads)
        reads.append(index)
        assert index < len(chunks), "Application read beyond the supplied body"
        return {"type":"http.request", "body":chunks[index], "more_body":index < len(chunks)-1}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return start["status"], json.loads(body), len(reads)


@pytest.mark.parametrize("state", ["missing", "malformed", "unknown", "expired", "revoked"])
def test_authentication_happens_before_reading_any_body(client, headers, clock, state):
    actual = headers
    if state == "missing":
        actual = {}
    elif state == "malformed":
        actual = {"Authorization": "Basic bad"}
    elif state == "unknown":
        actual = {"Authorization": "Bearer " + "a" * 43}
    elif state == "expired":
        clock.instant += timedelta(hours=8)
    else:
        assert client.post("/auth/logout", headers=headers).status_code == 204
    status, body, reads = asgi_upload(client.app, actual, [])
    assert (status, body["error"]["code"], reads) == (401, "UNAUTHENTICATED", 0)


@pytest.mark.parametrize("chunksize", [1, 7, 97])
def test_chunked_upload_without_content_length_and_split_boundaries(client, headers, chunksize):
    raw = multipart(payload())
    status, result, reads = asgi_upload(client.app, headers, [raw[i:i+chunksize] for i in range(0, len(raw), chunksize)])
    assert status == 200 and result == dict(accepted=1, errors=[], warnings=[])
    assert reads > 1


@pytest.mark.parametrize("raw,content_type", [
    (b"", "multipart/form-data; boundary=csv-boundary"),
    (multipart(payload(), ending=False), "multipart/form-data; boundary=csv-boundary"),
    (multipart(payload()).replace(b"--csv-boundary--", b"--csv-boundary-"), "multipart/form-data; boundary=csv-boundary"),
    (multipart(payload(), field=b"other"), "multipart/form-data; boundary=csv-boundary"),
    (multipart(payload()), "multipart/form-data"),
    (multipart(payload()), "application/json"),
    (multipart(payload()).replace(b'; filename="transactions.csv"', b""), "multipart/form-data; boundary=csv-boundary"),
    (multipart(payload()).replace(b"--csv-boundary--", b'--csv-boundary\r\nContent-Disposition: form-data; name="extra"\r\n\r\nx\r\n--csv-boundary--'), "multipart/form-data; boundary=csv-boundary"),
])
def test_malformed_incomplete_or_extra_multipart_parts_never_write(client, headers, db, raw, content_type):
    before = snapshot(db)
    response = client.post("/transactions/import", headers={**headers, "Content-Type": content_type}, content=raw)
    rejected(response, field="file", line=1)
    assert snapshot(db) == before


def sized_payload(size):
    empty = payload([{**BASE, "user_id": ""}], COLUMNS + ["user_id"])
    return payload([{**BASE, "user_id": "x" * (size - len(empty))}], COLUMNS + ["user_id"])


def test_exact_file_byte_limit_is_accepted_including_bom(client, headers):
    raw = b"\xef\xbb\xbf" + sized_payload(LIMIT - 3)
    assert len(raw) == LIMIT
    response = upload(client, headers, raw)
    accepted(response, 1)
    assert response.json()["warnings"][0]["code"] == "USER_ID_IGNORED"


def test_oversize_chunked_upload_stops_before_consuming_rest_and_never_writes(client, headers, db):
    body = multipart(sized_payload(LIMIT + 1))
    chunks = [body[i:i+16384] for i in range(0, len(body), 16384)] + [b"must-not-be-read"]
    before = snapshot(db)
    status, result, reads = asgi_upload(client.app, headers, chunks)
    assert status == 413 and result["error"]["code"] == "CSV_TOO_LARGE"
    assert reads < len(chunks) and snapshot(db) == before


@pytest.mark.parametrize("count", [10000, 10001])
def test_data_row_limit_and_duplicate_lookup_larger_than_sql_parameter_limit(client, headers, db, count):
    raw = payload([{**BASE, "transaction_id": f"bulk_{i}"} for i in range(count)])
    before = snapshot(db)
    response = upload(client, headers, raw)
    if count == 10000:
        accepted(response, 10000)
        rejected(upload(client, headers, raw), field="transaction_id", line=10001, code="DUPLICATE_TRANSACTION")
        assert len(snapshot(db)["transactions"]) == 10000
    else:
        assert response.status_code == 413 and response.json()["error"]["code"] == "CSV_TOO_LARGE"
        schema(response, "ErrorResponse")
        assert snapshot(db) == before


def test_injected_write_failure_rolls_back_prior_inserts_and_preserves_feedback(client, headers, db):
    accepted(upload(client, headers), 1)
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO anomaly_feedback VALUES (?,?,?,?,?)", ("user_001", "csv_tx", "v1", 1, "2026-11-09T12:00:00+07:00"))
        conn.execute("""CREATE TRIGGER fail_import AFTER INSERT ON transactions WHEN NEW.transaction_id='fail'
                        BEGIN SELECT RAISE(ABORT, 'private injected failure'); END""")
    before = snapshot(db)
    response = upload(client, headers, payload([{**BASE, "transaction_id": "first"}, {**BASE, "transaction_id": "fail"}]))
    assert response.status_code == 500 and response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "private injected failure" not in response.text
    schema(response, "ErrorResponse")
    assert snapshot(db) == before


def test_concurrent_import_race_returns_409_and_rolls_back_entire_loser(client, headers, db, monkeypatch):
    from finance_api.csv_import import CsvImporter
    barrier = threading.Barrier(2)
    original = CsvImporter.existing_ids

    def checked(self, ids):
        found = original(self, ids)
        barrier.wait(timeout=10)
        return found

    monkeypatch.setattr(CsvImporter, "existing_ids", checked)
    raw_a = payload([{**BASE, "transaction_id": "only_a"}, BASE])
    raw_b = payload([{**BASE, "transaction_id": "only_b"}, BASE])
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda raw: upload(client, headers, raw), [raw_a, raw_b]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    rejected(next(r for r in responses if r.status_code == 409), status=409, field="transaction_id", line=3, code="DUPLICATE_TRANSACTION")
    ids = {r[1] for r in snapshot(db)["transactions"]}
    assert ids in [{"only_a", "csv_tx"}, {"only_b", "csv_tx"}]


def test_three_original_duy_files_are_rejected_without_implicit_mapping(client, headers, db):
    before = snapshot(db)
    for name in ("giao-dich-hop-le.csv", "giao-dich-co-loi.csv", "giao-dich-trung-khoa.csv"):
        rejected(upload(client, headers, (ROOT / "frontend/data" / name).read_bytes()), line=1)
    assert snapshot(db) == before


def test_200_row_canonical_handoff_preserves_source_values_and_totals(client, headers, db):
    source = list(csv.DictReader((ROOT / "data/demo/demo_transactions_valid.csv").open(encoding="utf-8", newline="")))
    path = ROOT / "contracts/samples/http_demo_transactions_200.csv"
    canonical = list(csv.DictReader(path.open(encoding="utf-8", newline="")))
    assert len(canonical) == 200
    assert [{**row, "timestamp": row["timestamp"].replace(" ", "T", 1)} for row in source] == canonical
    accepted(upload(client, headers, path.read_bytes()), 200)
    rows = snapshot(db)["transactions"]
    income = sum(r[4] for r in rows if r[3] == "income" and not r[6])
    expense = sum(r[4] for r in rows if r[3] == "expense" and not r[6])
    assert (income, expense, income - expense, sum(r[6] for r in rows)) == (18_228_000, 16_643_000, 1_585_000, 7)
    exported = []
    for offset in (0, 100):
        page = client.get("/transactions", headers=headers, params={"limit": 100, "offset": offset})
        assert page.status_code == 200 and page.json()["total"] == 200
        exported.extend(page.json()["items"])
    cleaned, report = clean_transactions(pd.DataFrame(exported))
    assert (report.input_rows, report.valid_rows, report.dropped_invalid_rows,
            report.deduplicated_rows, report.internal_transfer_rows) == (200, 200, 0, 0, 7)
    assert set(cleaned["transaction_id"]) == {row["transaction_id"] for row in canonical}
    assert set(cleaned["user_id"]) == {"user_001"}


def test_import_to_filtered_paged_crud_and_restart(client, headers, db, clock):
    raw = (ROOT / "contracts/samples/http_transactions_valid.csv").read_bytes()
    original_metadata = client.get("/auth/me", headers=headers).json()
    accepted(upload(client, headers, raw), 4)
    other = auth(client, "user_002")
    assert client.get("/transactions", headers=other).json()["total"] == 0
    selected = client.get("/transactions", headers=headers, params={
        "start_date": "2026-11-02", "end_date": "2026-11-03", "type": "expense", "limit": 1, "offset": 1})
    assert selected.status_code == 200
    schema(selected, "TransactionPage")
    assert selected.json()["total"] == 2
    assert [r["transaction_id"] for r in selected.json()["items"]] == ["http_food_001"]
    path = "/transactions/http_food_001"
    original = client.get(path, headers=headers)
    assert original.status_code == 200
    schema(original, "Transaction")
    assert original.json()["timestamp"] == "2026-11-02T12:00:00.000000+07:00"
    assert original.json()["amount_vnd"] == 500_000
    assert client.get(path, headers=other).status_code == 404
    assert client.patch(path, headers=other, json={"amount_vnd": 1}).status_code == 404
    assert client.delete(path, headers=other).status_code == 404
    modified = client.patch(path, headers=headers, json={"amount_vnd": 600_000, "note": "Imported then checked"})
    assert modified.status_code == 200
    schema(modified, "Transaction")
    with TestClient(create_app(db.path, clock=clock)) as restarted:
        assert restarted.get(path, headers=headers).json() == modified.json()
        assert restarted.get("/transactions", headers=headers).json()["total"] == 4
        assert restarted.delete(path, headers=headers).status_code == 204
        assert restarted.get(path, headers=headers).status_code == 404
        assert restarted.get("/transactions", headers=headers).json()["total"] == 3
        assert restarted.get("/auth/me", headers=headers).json() == original_metadata


def test_csv_and_json_creation_share_duplicate_keys_without_replacing(client, headers, db):
    body = {**BASE, "amount_vnd": 80_000, "is_internal_transfer": False}
    response = client.post("/transactions", headers=headers, json=body)
    assert response.status_code == 201
    before = snapshot(db)
    raw = payload([{**BASE, "transaction_id": "new_before_duplicate"}, BASE])
    rejected(upload(client, headers, raw), field="transaction_id", line=3, code="DUPLICATE_TRANSACTION")
    assert snapshot(db) == before
    accepted(upload(client, headers, payload([{**BASE, "transaction_id": "imported"}])), 1)
    before = snapshot(db)
    duplicate = client.post("/transactions", headers=headers, json={**body, "transaction_id": "imported", "amount_vnd": 999})
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "DUPLICATE_TRANSACTION"
    assert snapshot(db) == before


def test_import_route_coexists_with_a_transaction_named_import(client, headers):
    accepted(upload(client, headers, payload([{**BASE, "transaction_id": "import"}])), 1)
    path = "/transactions/import"
    assert client.get(path, headers=headers).json()["transaction_id"] == "import"
    assert client.patch(path, headers=headers, json={"note": "Literal ID"}).status_code == 200
    accepted(upload(client, headers, payload([{**BASE, "transaction_id": "another_import"}])), 1)
    assert client.delete(path, headers=headers).status_code == 204
    assert client.get(path, headers=headers).status_code == 404
