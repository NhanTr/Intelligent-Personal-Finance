"""Exercise the Flutter follow-up cases through Chromium, FastAPI and SQLite."""

from contextlib import contextmanager
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import urlsplit

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

from finance_api.db import Database
from finance_api.seed import seed_demo
from scripts.ci.run_flutter_acceptance import (
    MANIFEST,
    ROOT,
    SAMPLE,
    button,
    serve_flutter,
    sql,
    text,
)

STAMP = "2026-11-14T12:00:00+07:00"
CSV_FIELDS = "transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer\n"
SAVE_BUDGET = "Lưu và so sánh kịch bản"
ACCEPT_ALERT = "Đúng · cần xem xét"
REJECT_ALERT = "Sai · bình thường"
CONNECTION_ERROR = "Không kết nối được máy chủ. Kiểm tra kết nối rồi thử lại."


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("flutter-snapshot") / "demo.sqlite3")
    db.initialize()
    assert seed_demo(db, MANIFEST) == 1191
    return db.path


@pytest.fixture
def demo_db(tmp_path, template_db):
    path = tmp_path / "demo.sqlite3"
    shutil.copyfile(template_db, path)
    return path


@pytest.fixture
def evidence(request):
    root = Path(os.environ.get("SOMAY_REGRESSION_OUTPUT", ROOT / ".cache" / "issue-28" / "regression"))
    case = request.node.name.removeprefix("test_")
    directory = root / case
    directory.mkdir(parents=True, exist_ok=True)
    return directory


@pytest.fixture
def web_dir():
    path = ROOT / "mobile" / "build" / "web"
    assert (path / "main.dart.js").is_file(), "Build Flutter Web before running this suite"
    return path


@pytest.fixture
def base(web_dir, demo_db, evidence):
    with serve_flutter(web_dir, demo_db, evidence / "api.log") as url:
        yield url


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def make_page(browser, evidence):
    contexts = []

    def new_page():
        context = browser.new_context(
            viewport={"width": 1360, "height": 1000},
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            permissions=["clipboard-read", "clipboard-write"],
        )
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(8000)
        return page

    yield new_page
    for index, context in enumerate(contexts, 1):
        for page in context.pages:
            if page.url != "about:blank" and not page.is_closed():
                page.screenshot(path=evidence / f"browser-{index}.png", timeout=8000)
                (evidence / f"browser-{index}.txt").write_text(
                    page.locator("body").aria_snapshot(timeout=5000), encoding="utf-8",
                )
        context.close()


def fill(page, name, value):
    field = page.get_by_label(name, exact=True)
    field.click(force=True)
    try:
        expect(field).to_be_focused(timeout=1500)
    except AssertionError:
        # Flutter may still be closing a semantic overlay from the previous action.
        field.click(force=True)
        expect(field).to_be_focused()
    page.keyboard.press("Control+A")
    page.keyboard.insert_text(value)
    expect(field).to_have_value(value)


def nav(page, destination):
    heading = {
        "Tổng quan": "Tổng quan tài chính", "Thu chi": "Thu chi",
        "Dự báo": "Dự báo chi tiêu", "Cảnh báo": "Cảnh báo bất thường",
        "Tiết kiệm": "Kế hoạch tiết kiệm",
    }[destination]
    target = page.get_by_role("heading", name=heading, exact=True)
    button(page, destination)
    try:
        expect(target).to_be_attached(timeout=3000)
    except AssertionError:
        button(page, destination)
        expect(target).to_be_attached(timeout=12000)


@contextmanager
def record_exchange(page, method, path):
    # Forward the original request and untouched response. Capture before Chromium
    # can evict the body when Flutter re-renders or navigates.
    route_pattern = re.compile(re.escape(path) + r"(?:\?.*)?$")
    exchanges = []

    def handler(route):
        if route.request.method != method:
            route.fallback()
            return
        upstream = route.fetch(timeout=20000)
        body = upstream.body()
        exchanges.append((upstream.status, body))
        route.fulfill(response=upstream, body=body)

    page.route(route_pattern, handler)
    try:
        with page.expect_response(
            lambda reply: reply.request.method == method and urlsplit(reply.url).path == path,
            timeout=30000,
        ):
            yield exchanges
    finally:
        page.unroute(route_pattern, handler)


def response(page, method, path, action, status, *, raw=False):
    with record_exchange(page, method, path) as exchanges:
        action()
    actual, body = exchanges[0]
    assert actual == status, (method, path, actual)
    if status == 204 or raw:
        return body
    return json.loads(body)


def login(page, base, user="U001", *, navigate=True):
    if navigate:
        assert page.goto(base, wait_until="domcontentloaded").ok
    expect(page.get_by_role("button", name="Vào không gian tài chính")).to_be_attached(timeout=30000)
    if user != "U001":
        select_menu(page, "^Tài khoản demo", user + ".*", regex=True)
    fill(page, "Mật khẩu demo", "demo")
    session = response(page, "POST", "/auth/login", lambda: button(page, "Vào không gian tài chính"), 200)
    assert session["user"]["user_id"] == "user_" + user[1:]
    text(page, "Tổng quan tài chính")
    return session["access_token"]


def login_with_response(page, base, path, user="U001"):
    # IndexedStack starts loading the live screens immediately after authentication.
    with record_exchange(page, "GET", path) as exchanges:
        token = login(page, base, user)
    status, body = exchanges[0]
    assert status == 200
    return token, json.loads(body)


def client(base, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.Client(base_url=base, headers=headers, timeout=15, trust_env=False)


def select_menu(page, opener, name, *, regex=False, last=False):
    choices = page.get_by_role("button", name=re.compile(opener))
    control = choices.last if last else choices.first
    control.click(force=True)
    option = page.get_by_role("menuitem", name=re.compile(name) if regex else name, exact=not regex)
    option.click(force=True)
    expect(option).to_be_hidden()


def transaction(txid, *, note=None, kind="expense", category="food", amount=100, date=None):
    return {
        "transaction_id": txid,
        "timestamp": STAMP if date is None else f"{date}T12:00:00+07:00",
        "type": kind,
        "amount_vnd": amount,
        "category": category,
        "is_internal_transfer": False,
        "note": note,
    }


def user_count(db, user="user_001"):
    return sql(db, "SELECT count(*) FROM transactions WHERE user_id=?", (user,))[0][0]


def import_csv(page, path, status):
    def upload():
        with page.expect_file_chooser() as chooser:
            button(page, "Nhập CSV")
        chooser.value.set_files(path)

    return response(page, "POST", "/transactions/import", upload, status)


def save_csv(page, tmp_path, body, status, name="regression.csv"):
    path = tmp_path / name
    path.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
    return import_csv(page, path, status)


def choose_period(page, button_name, start, end):
    button(page, button_name)
    button(page, "Chuyển sang chế độ nhập")
    dialog = page.get_by_role("dialog")
    for name, value in (("Ngày bắt đầu", start), ("Ngày kết thúc", end)):
        # Flutter adds the placeholder to the accessible name while the field is empty.
        field = dialog.get_by_role("textbox", name=re.compile(f"^{name}"))
        field.click(force=True)
        page.keyboard.press("Control+A")
        page.keyboard.insert_text(value)
        expect(field).to_have_value(value)
    dialog.get_by_role("button", name="OK", exact=True).click(force=True)
    expect(dialog).to_be_hidden()


@pytest.mark.parametrize(("amount", "category", "message"), [
    ("0", True, "Nhập số nguyên VND lớn hơn 0."),
    ("-1", True, "Nhập số nguyên VND lớn hơn 0."),
    ("100", False, "Chọn danh mục."),
], ids=["T02", "T03", "T04"])
def test_invalid_transaction_form(make_page, base, demo_db, amount, category, message):
    page = make_page()
    login(page, base)
    nav(page, "Thu chi")
    baseline = user_count(demo_db)
    requests = []
    page.on("request", lambda request: requests.append(request.url)
            if request.method == "POST" and urlsplit(request.url).path == "/transactions" else None)
    button(page, "Thêm giao dịch")
    fill(page, "Thời điểm (ISO-8601)", STAMP)
    if category:
        select_menu(page, "^Danh mục", "Ăn uống", last=True)
    fill(page, "Số tiền (VND)", amount)
    button(page, "Lưu")
    text(page, message)
    assert user_count(demo_db) == baseline
    assert not requests


def test_T07_combined_filters(make_page, base):
    with client(base) as api:
        token = api.post("/auth/login", json={"user_id": "user_001", "password": "demo"}).json()["access_token"]
    with client(base, token) as api:
        for row in (
            transaction("qa28-match", note="qa28-match"),
            transaction("qa28-other-date", note="qa28-other-date", date="2026-11-15"),
            transaction("qa28-other-kind", note="qa28-other-kind", kind="income"),
            transaction("qa28-other-category", note="qa28-other-category", category="shopping"),
        ):
            assert api.post("/transactions", json=row).status_code == 201
    page = make_page()
    login(page, base)
    nav(page, "Thu chi")
    choose_period(page, "Khoảng ngày", "14/11/2026", "14/11/2026")
    select_menu(page, "^Loại giao dịch", "Chi")
    select_menu(page, "^Danh mục", "Ăn uống")
    text(page, "qa28-match")
    for note in ("qa28-other-date", "qa28-other-kind", "qa28-other-category"):
        expect(page.get_by_text(note, exact=True)).to_have_count(0)


@pytest.mark.parametrize("case", ("T09", "T29", "T32", "T33", "T34", "T35", "T36"))
def test_csv(make_page, base, demo_db, tmp_path, case):
    page = make_page()
    login(page, base)
    nav(page, "Thu chi")
    baseline = user_count(demo_db)
    row = f"qa28-row,{STAMP},expense,100,food,false\n"
    if case in ("T09", "T29", "T32", "T35", "T36"):
        files = {
            "T09": [CSV_FIELDS + row + "qa28-date,bad,expense,100,food,false\n"
                    + f"qa28-amount,{STAMP},expense,-1,food,false\n"
                    + f"qa28-category,{STAMP},expense,100,,false\n"],
            "T29": [b"\xff\xfeinvalid"],
            "T32": [CSV_FIELDS + row + row],
            "T35": [b"", "unknown,header\nx,y\n", b"\xff\xfeinvalid",
                    (CSV_FIELDS + row).replace(",", ";")],
            "T36": [CSV_FIELDS + row.replace(",100,", ',"1,000",')],
        }[case]
        for index, body in enumerate(files):
            result = save_csv(page, tmp_path, body, 422, f"invalid-{index}.csv")
            text(page, "CSV cần sửa")
            text(page, "Đã nhập 0 giao dịch.")
            assert result["accepted"] == 0 and result["errors"]
            if case == "T09":
                timestamp_message = (
                    "Thời điểm phải theo định dạng ISO-8601, có múi giờ "
                    "và tối đa 6 chữ số ở phần giây lẻ."
                )
                assert {"line": 3, "field": "timestamp", "code": "VALIDATION_ERROR",
                        "message": timestamp_message} in result["errors"]
                text(page, f"Dòng 3 · timestamp — {timestamp_message}")
            if case in ("T09", "T32", "T36"):
                expected = {
                    "T09": {(3, "timestamp"), (4, "amount_vnd"), (5, "category")},
                    "T32": {(2, "transaction_id"), (3, "transaction_id")},
                    "T36": {(2, "amount_vnd")},
                }[case]
                assert expected <= {(error["line"], error["field"]) for error in result["errors"]}
                for line, field in expected:
                    expect(page.get_by_text(re.compile(f"^Dòng {line} · {field} — ")).first).to_be_attached()
            assert user_count(demo_db) == baseline
            if case == "T35" or case == "T29":
                button(page, "Đóng")
                expect(page.get_by_text("CSV cần sửa", exact=True)).to_be_hidden()
        if case == "T29":
            nav(page, "Tổng quan")
            text(page, "Tổng quan tài chính")
        return

    if case == "T33":
        foreign = CSV_FIELDS.replace("timestamp", "user_id,timestamp") + row.replace(STAMP, f"user_002,{STAMP}")
        result = save_csv(page, tmp_path, foreign, 200)
        assert result["warnings"]
        text(page, "Dòng 2 · user_id — Bỏ qua user_id trong file; chủ sở hữu lấy từ phiên.")
    else:
        result = save_csv(page, tmp_path, CSV_FIELDS + row, 200)
    assert result["accepted"] == 1
    text(page, "Đã nhập 1 giao dịch.")
    assert sql(demo_db, "SELECT user_id, note FROM transactions WHERE transaction_id='qa28-row'") == [("user_001", None)]


def test_T13_T14_T42_account_isolation(make_page, base, demo_db):
    first = make_page()
    token_a = login(first, base)
    row = transaction("qa28-private", amount=123, note="Nội dung riêng U001")
    with client(base, token_a) as api:
        assert api.post("/transactions", json=row).status_code == 201
    second = make_page()
    token_b = login(second, base, "U002")
    nav(second, "Thu chi")
    text(second, "Giao dịch")
    expect(second.get_by_text(row["note"], exact=True)).to_have_count(0)
    with client(base, token_b) as api:
        path = "/transactions/qa28-private"
        assert api.get(path).status_code == 404
        assert api.patch(path, json={"note": "Không được lưu"}).status_code == 404
        assert api.delete(path).status_code == 404
        assert api.post("/transactions", json={**row, "amount_vnd": 456, "note": "Nội dung riêng U002"}).status_code == 201
        assert api.get(path).json()["amount_vnd"] == 456
    assert sql(demo_db, "SELECT user_id, amount_vnd, note FROM transactions WHERE transaction_id=? ORDER BY user_id",
               (row["transaction_id"],)) == [
        ("user_001", 123, row["note"]),
        ("user_002", 456, "Nội dung riêng U002"),
    ]
    with client(base, token_a) as api:
        assert api.get(path).json()["amount_vnd"] == 123
    response(first, "POST", "/auth/logout", lambda: button(first, "Đổi tài khoản"), 204)
    login(first, base, "U002", navigate=False)
    nav(first, "Thu chi")
    text(first, "Nội dung riêng U002")
    expect(first.get_by_text(row["note"], exact=True)).to_have_count(0)
    with client(base, token_a) as api:
        assert api.get("/auth/me").status_code == 401


def test_T15_requires_session(base):
    with client(base) as api:
        for path in ("/transactions", "/stats", "/forecast?as_of_date=2026-08-21", "/anomalies"):
            rejected = api.get(path)
            assert rejected.status_code == 401
            assert rejected.json()["error"]["code"] == "UNAUTHENTICATED"


def erase_demo_history(db, user="user_003"):
    # Only the copied snapshot is modified, providing an account with no confirmed history.
    with sqlite3.connect(db) as connection:
        connection.execute("DELETE FROM transactions WHERE user_id=?", (user,))
        connection.execute(
            "UPDATE users SET tracking_start_date=NULL, tracking_end_date=NULL, demo_dataset_id=NULL, "
            "demo_dataset_version=NULL, demo_forecast_as_of_date=NULL WHERE user_id=?", (user,),
        )


def test_T17_T37_dashboard_zero_and_new_spending(make_page, base, demo_db, tmp_path):
    erase_demo_history(demo_db)
    page = make_page()
    token = login(page, base, "U003")
    text(page, "Chưa có dữ liệu trong kỳ")
    with client(base, token) as api:
        params = {"start_date": "2026-11-01", "end_date": "2026-11-14"}
        empty = api.get("/stats", params=params).json()
        assert empty["totals"]["expense_vnd"] == 0
        assert empty["comparison"]["status"] == "no_previous_spending"
        assert empty["comparison"]["change_percent"] is None
        nav(page, "Thu chi")
        assert save_csv(page, tmp_path, CSV_FIELDS + f"qa28-first,{STAMP},expense,750000,food,false\n", 200)["accepted"] == 1
        button(page, "Đóng")
        expect(page.get_by_text("Đã nhập CSV", exact=True)).to_be_hidden()
        nav(page, "Tổng quan")
        text(page, "750.000 ₫")
        text(page, "Chưa có giao dịch trong kỳ trước để đối chiếu.")
        new = api.get("/stats", params=params).json()
        assert new["totals"]["expense_vnd"] == 750000
        assert new["comparison"]["status"] == "new_spending"
        assert new["comparison"]["change_percent"] is None
    expect(page.get_by_text(re.compile(r"(?:NaN|Infinity)"))).to_have_count(0)


BUDGET_LABELS = (
    "Mục tiêu", "Đã tiết kiệm", "Thu nhập mỗi tháng",
    "Chi thiết yếu mỗi tháng", "Chi tùy chọn mỗi tháng",
)
BUDGET_FIELDS = (
    "target_vnd", "current_savings_vnd", "monthly_income_vnd",
    "essential_expense_vnd", "discretionary_expense_vnd",
)


@pytest.mark.parametrize(("changes", "label", "count"), [
    ((12000000, 2000000, 8000000, 4000000, 2000000), "5 tháng", 3),
    ((2000000, 2000000, 8000000, 4000000, 3000000), "0 tháng", 3),
    ((12000000, 2000000, 0, 4000000, 3000000), "Chưa thể đạt", 3),
    ((12000000, 2000000, 8000000, 4000000, 0), "3 tháng", 3),
    ((0, 2000000, 8000000, 4000000, 3000000), "0 tháng", 3),
    ((12000000, 2000000, 1000000, 4000000, 3000000), "Chưa thể đạt", 3),
], ids=["T18", "T19", "T20", "T38", "T39-zero", "T39-negative"])
def test_savings_boundaries(make_page, base, changes, label, count):
    page = make_page()
    token = login(page, base)
    nav(page, "Tiết kiệm")
    expect(page.get_by_role("button", name=SAVE_BUDGET, exact=True)).to_be_enabled()
    for field, amount in zip(BUDGET_LABELS, changes, strict=True):
        fill(page, field, str(amount))
    saved = response(page, "PUT", "/budget", lambda: button(page, SAVE_BUDGET), 200)
    assert tuple(saved["budget"][field] for field in BUDGET_FIELDS) == changes
    expect(page.get_by_text(label, exact=True)).to_have_count(count)
    with client(base, token) as api:
        assert api.get("/budget").json()["budget"] == saved["budget"]


@pytest.mark.parametrize(("user", "origin", "days"), [
    ("U001", "2026-01-27", 27),
    ("U001", "2026-01-28", 28),
    ("U003", None, 0),
], ids=["T21-T40-day-27", "T40-day-28", "T21-empty"])
def test_forecast_boundaries(make_page, base, demo_db, user, origin, days):
    if origin:
        with sqlite3.connect(demo_db) as connection:
            connection.execute(
                "UPDATE users SET demo_forecast_as_of_date=? WHERE user_id='user_001'", (origin,),
            )
    else:
        erase_demo_history(demo_db)
    page = make_page()
    _, result = login_with_response(page, base, "/forecast", user)
    nav(page, "Dự báo")
    assert result["days_available"] == days and result["min_days_required"] == 28
    if origin:
        assert result["as_of_date"] == origin
    if days < 28:
        assert result["status"] == "insufficient_data" and result["predicted_total_vnd"] is None
        text(page, "Chưa đủ lịch sử để dự báo")
        text(page, f"Hiện có {days} ngày. Cần ít nhất 28 ngày để có kết quả.")
        expect(page.get_by_text("Tổng chi dự kiến trong 7 ngày", exact=True)).to_have_count(0)
    else:
        assert result["status"] == "ok" and result["predicted_total_vnd"] is not None
        text(page, "28 ngày lịch sử")
        text(page, "Tổng chi dự kiến trong 7 ngày")


@pytest.mark.parametrize("variant", ("missing", "corrupt"))
def test_T23_T40_model_fallback(make_page, web_dir, demo_db, evidence, tmp_path, variant):
    pointer = tmp_path / "active.json"
    if variant == "corrupt":
        pointer.write_text("invalid model pointer", encoding="utf-8")
    with serve_flutter(web_dir, demo_db, evidence / "api.log", model_pointer=pointer) as base:
        page = make_page()
        _, result = login_with_response(page, base, "/forecast")
        nav(page, "Dự báo")
        assert result["status"] == "fallback_baseline" and result["predicted_total_vnd"] == 679000
        text(page, "Dự báo cơ sở")
        text(page, "679.000 ₫")
        nav(page, "Cảnh báo")
        result = response(page, "GET", "/anomalies", lambda: button(page, "Tải lại cảnh báo"), 200)
        assert result["status"] == "model_unavailable"
        text(page, "Mô hình chưa sẵn sàng")
        expect(page.get_by_role("button", name=ACCEPT_ALERT, exact=True)).to_have_count(0)
        page.screenshot(path=evidence / "model-unavailable.png")
        nav(page, "Thu chi")
        assert import_csv(page, SAMPLE, 200)["accepted"] == 7
        text(page, "Đã nhập 7 giao dịch.")


def feedback_row(db, tx_id):
    return sql(db, "SELECT is_confirmed_anomaly, created_at, model_version FROM anomaly_feedback "
                   "WHERE user_id='user_001' AND transaction_id=?", (tx_id,))


def test_T24_T25_T27_T41_alert_details_and_feedback(make_page, web_dir, demo_db, evidence):
    with serve_flutter(web_dir, demo_db, evidence / "api.log") as base:
        page = make_page()
        token, batch = login_with_response(page, base, "/anomalies")
        nav(page, "Cảnh báo")
        alert = next(item for item in batch["items"] if item["is_anomaly"])
        tx_id, version = alert["transaction_id"], batch["model_version"]
        path = f"/anomalies/{tx_id}/feedback"
        with client(base, token) as api:
            detail = api.get("/transactions/" + tx_id).json()
            assert detail["transaction_id"] == tx_id
            assert (detail["amount_vnd"], detail["category"], datetime.fromisoformat(detail["timestamp"])) == (
                alert["amount_vnd"], alert["category"], datetime.fromisoformat(alert["timestamp"]),
            )
            categories = api.get("/categories").json()
        category = next(row["label"] for row in categories["items"] if row["code"] == alert["category"])
        instant = datetime.fromisoformat(alert["timestamp"]).astimezone(timezone(timedelta(hours=7)))
        amount = f"{int(alert['amount_vnd']):,}".replace(",", ".") + " ₫"
        text(page, category)
        text(page, amount)
        text(page, instant.strftime("%d/%m/%Y · %H:%M (UTC+7)"))
        text(page, "Điểm " + f"{alert['anomaly_score']:.5f}".replace(".", ","))
        text(page, "Ngưỡng " + f"{alert['threshold']:.5f}".replace(".", ","))
        assert alert["reasons"]
        expect(page.get_by_text(re.compile(r"^• "))).to_have_count(len(alert["reasons"]))
        assert sql(demo_db, "SELECT 1 FROM anomaly_feedback") == []
        response(page, "POST", path, lambda: button(page, ACCEPT_ALERT), 200)
        text(page, "Đã xác nhận cần xem xét")
        first = feedback_row(demo_db, tx_id)
        assert len(first) == 1 and first[0][0] == 1 and first[0][2] == version
        response(page, "POST", path, lambda: button(page, ACCEPT_ALERT), 200)
        assert feedback_row(demo_db, tx_id) == first
        response(page, "POST", path, lambda: button(page, REJECT_ALERT), 200)
        text(page, "Đã đánh giá bình thường")
        changed = feedback_row(demo_db, tx_id)
        assert len(changed) == 1 and changed[0][0] == 0 and changed[0][2] == version
        payload = response(page, "GET", "/feedback/export",
                           lambda: button(page, "Sao chép CSV phản hồi"), 200, raw=True)
        exported = list(csv.DictReader(io.StringIO(payload.decode("utf-8"))))
        assert len(exported) == 1
        assert exported[0]["transaction_id"] == tx_id and exported[0]["user_id"] == "user_001"
        assert exported[0]["model_version"] == version and exported[0]["is_confirmed_anomaly"].lower() == "false"
        text(page, "Đã sao chép CSV phản hồi.")
    with serve_flutter(web_dir, demo_db, evidence / "api.log") as restarted:
        second = make_page()
        login(second, restarted)
        nav(second, "Cảnh báo")
        text(second, "Đã đánh giá bình thường")
        assert feedback_row(demo_db, tx_id) == changed


def test_T41_empty_alerts(make_page, base, demo_db):
    erase_demo_history(demo_db)
    page = make_page()
    _, result = login_with_response(page, base, "/anomalies", "U003")
    nav(page, "Cảnh báo")
    assert not result["items"]
    text(page, "Không có cảnh báo để xem")


def test_T26_T30_reject_stale_and_offline_feedback(make_page, base, demo_db, evidence):
    page = make_page()
    token, batch = login_with_response(page, base, "/anomalies")
    nav(page, "Cảnh báo")
    first = next(item for item in batch["items"] if item["is_anomaly"])
    tx_id = first["transaction_id"]
    with client(base, token) as api:
        assert api.patch("/transactions/" + tx_id, json={"amount_vnd": int(first["amount_vnd"]) + 1}).status_code == 200
    button(page, ACCEPT_ALERT)
    text(page, "Cảnh báo đã thay đổi. Tải lại và xác nhận lần nữa.")
    assert sql(demo_db, "SELECT 1 FROM anomaly_feedback") == []
    page.screenshot(path=evidence / "stale-feedback.png")
    response(page, "GET", "/anomalies", lambda: button(page, "Tải lại cảnh báo"), 200)
    text(page, "Vì sao bị đánh dấu?")
    page.context.set_offline(True)
    try:
        button(page, ACCEPT_ALERT)
        text(page, CONNECTION_ERROR)
        expect(page.get_by_text("Đã lưu phản hồi.", exact=True)).to_have_count(0)
        assert sql(demo_db, "SELECT 1 FROM anomaly_feedback") == []
    finally:
        page.context.set_offline(False)


def test_T28_missing_seed_csv(demo_db, tmp_path, evidence):
    manifest = tmp_path / "manifest.json"
    shutil.copyfile(MANIFEST, manifest)
    before = hashlib.sha256(demo_db.read_bytes()).hexdigest()
    cli = subprocess.run(
        [sys.executable, "-m", "finance_api", "--db-path", str(demo_db), "seed-demo", "--manifest", str(manifest)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    (evidence / "startup.log").write_text(cli.stderr, encoding="utf-8")
    assert cli.returncode == 1 and "k1_demo_transactions.csv" in cli.stderr
    assert hashlib.sha256(demo_db.read_bytes()).hexdigest() == before
