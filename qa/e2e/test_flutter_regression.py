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
from playwright.sync_api import expect

from finance_api.db import Database
from finance_api.seed import seed_demo
from scripts.ci.run_flutter_acceptance import (
    MANIFEST,
    ROOT,
    button,
    press,
    fill as stable_fill,
    serve_flutter,
    sql,
    text,
)

STAMP = "2026-11-14T12:00:00+07:00"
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
    path = Path(os.environ.get("SOMAY_E2E_WEB_DIR", ROOT / "mobile" / "build" / "web"))
    assert (path / "main.dart.js").is_file(), "Build Flutter Web before running this suite"
    return path


@pytest.fixture
def base(web_dir, demo_db, evidence):
    with serve_flutter(web_dir, demo_db, evidence / "api.log") as url:
        yield url


@pytest.fixture
def make_page(browser, evidence):
    contexts = []

    def new_page(*, viewport=None):
        context = browser.new_context(
            viewport=viewport or {"width": 1360, "height": 900},
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
            permissions=["clipboard-read", "clipboard-write"],
        )
        context.tracing.start(screenshots=True, snapshots=True, sources=False)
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
        context.tracing.stop(path=evidence / f"trace-{index}.zip")
        context.close()


def fill(page, name, value):
    stable_fill(page, name, value)


def fill_moment(page, stamp):
    """Type an ISO timestamp the way a person does: day, then hour and minute in Vietnam."""
    moment = datetime.fromisoformat(stamp).astimezone(timezone(timedelta(hours=7)))
    fill(page, 'Ngày', moment.strftime('%d/%m/%Y'))
    fill(page, 'Giờ', moment.strftime('%H:%M'))


def nav(page, destination):
    heading = {
        "Tổng quan": "Tổng quan tài chính", "Thu chi": "Thu chi",
        "Dự báo": "Dự báo chi tiêu", "Cảnh báo": "Cảnh báo bất thường",
        "Tiết kiệm": "Kế hoạch tiết kiệm",
    }[destination]
    if destination in ("Dự báo", "Cảnh báo", "Tiết kiệm"):
        press(page.get_by_role('tab' if page.viewport_size['width'] < 900 else 'button', name='Phân tích', exact=True))
    target = page.get_by_role("heading", name=heading, exact=True)
    # The bottom bar on a phone consists of tabs; the sidebar on a wide screen shows plain text.
    is_tab = destination in ('Dự báo', 'Cảnh báo', 'Tiết kiệm') or page.viewport_size['width'] < 900
    press(page.get_by_role('tab', name=destination, exact=True) if is_tab else page.get_by_text(destination, exact=True).first)
    try:
        expect(target).to_be_attached(timeout=3000)
    except AssertionError:
        press(page.get_by_role('tab' if page.viewport_size['width'] < 900 or destination in ('Dự báo','Cảnh báo','Tiết kiệm') else 'button', name=destination, exact=True))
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
    data=json.loads(body)
    if path=='/auth/web/login' and status==200:
        data['access_token']=next(c['value'] for c in page.context.cookies() if c['name']=='somay_session')
    return data


def login(page, base, user="U001", *, navigate=True):
    if navigate:
        assert page.goto(base, wait_until="domcontentloaded").ok
    expect(page.get_by_role("button", name="Vào không gian tài chính")).to_be_attached(timeout=30000)
    if user != "U001":
        select_menu(page, "^Tài khoản demo", user + ".*", regex=True)
    fill(page, "Mật khẩu demo", "demo")
    session = response(page, "POST", "/auth/web/login", lambda: button(page, "Vào không gian tài chính"), 200)
    assert session["user"]["user_id"] == "user_" + user[1:]
    if session["user"].get("demo_context") is None:
        press(page.get_by_role("button", name="Tổng quan", exact=True))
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
    press(control)
    option = page.get_by_role("menuitem", name=re.compile(name) if regex else name, exact=not regex)
    press(option)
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


def create_manual(page, *, amount=100, note='E2E tiền mặt'):
    button(page, 'Bỏ lọc')
    button(page, 'Thêm giao dịch')
    fill_moment(page, STAMP)
    select_menu(page, '^Danh mục', 'Ăn uống', last=True)
    fill(page, 'Số tiền (VND)', str(amount))
    fill(page, 'Ghi chú', note)
    return response(page, 'POST', '/transactions', lambda: button(page, 'Lưu'), 201)


def choose_period(page, button_name, start, end):
    if button_name == 'Khoảng ngày':
        press(page.get_by_role('button', name=re.compile('^Chọn thời gian')))
        press(page.get_by_role('menuitem', name='Khoảng ngày', exact=True))
    else:
        button(page, button_name)
    button(page, "Chuyển sang chế độ nhập")
    dialog = page.get_by_role("dialog")
    for name, value in (("Ngày bắt đầu", start), ("Ngày kết thúc", end)):
        # Flutter adds the placeholder to the accessible name while the field is empty.
        field = dialog.get_by_role("textbox", name=re.compile(f"^{name}"))
        press(field)
        page.keyboard.press("Control+A")
        page.keyboard.insert_text(value)
        expect(field).to_have_value(value)
    press(dialog.get_by_role("button", name="OK", exact=True))
    expect(dialog).to_be_hidden()


@pytest.mark.parametrize(("amount", "category", "message"), [
    ("0", True, "Nhập số nguyên VND lớn hơn 0."),
    ("-1", True, "Nhập số nguyên VND lớn hơn 0."),
    ("", False, "Nhập số nguyên VND lớn hơn 0."),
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
    fill_moment(page, STAMP)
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
    press(page.get_by_role('checkbox', name='Chi', exact=True))
    button(page, 'Bộ lọc')
    press(page.get_by_role('checkbox', name='Ăn uống', exact=True))
    button(page, 'Áp dụng')
    expect(page.get_by_role("button",name=re.compile("^qa28-match "))).to_be_attached()
    for note in ("qa28-other-date", "qa28-other-kind", "qa28-other-category"):
        expect(page.get_by_role("button", name=re.compile("^"+re.escape(note)+" "))).to_have_count(0)


def test_transaction_csv_removed(make_page, base, demo_db):
    page = make_page()
    token = login(page, base)
    nav(page, 'Thu chi')
    expect(page.get_by_text('Nhập CSV', exact=True)).to_have_count(0)
    expect(page.locator('input[type="file"]')).to_have_count(0)
    before = user_count(demo_db)
    with client(base, token) as api:
        assert '/transactions/import' not in api.get('/openapi.json').json()['paths']
        assert api.post('/transactions/import', files={'file': ('old.csv', b'invalid', 'text/csv')}).status_code in (404, 405)
    assert user_count(demo_db) == before


def test_T13_T14_T42_account_isolation(make_page, base, demo_db):
    first = make_page()
    token_a = login(first, base)
    row = transaction("qa28-private", amount=123, note="Nội dung riêng U001")
    with client(base, token_a) as api:
        assert api.post("/transactions", json=row).status_code == 201
    second = make_page()
    token_b = login(second, base, "U002")
    nav(second, "Thu chi")
    expect(second.get_by_role("heading", name="Thu chi", exact=True)).to_be_attached()
    button(second, "Bỏ lọc")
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
    button(first, "Bỏ lọc")
    fill(first, "Tìm giao dịch", "Nội dung riêng U002")
    expect(first.get_by_role("button", name=re.compile("^Nội dung riêng U002 "))).to_be_attached()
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
        create_manual(page, amount=750000, note="Khoản chi đầu tiên")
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
    press(page.get_by_text("Tự nhập", exact=True))
    for field, amount in zip(BUDGET_LABELS, changes, strict=True):
        fill(page, field, str(amount))
    expect(page.get_by_role("button", name=SAVE_BUDGET, exact=True)).to_be_enabled()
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
    # Without demo metadata this is a personal account, which needs seven days and a wallet balance.
    assert result["days_available"] == days and result["min_days_required"] == (28 if origin else 7)
    if origin:
        assert result["as_of_date"] == origin
    if days < 28:
        assert result["status"] == "insufficient_data" and result["predicted_total_vnd"] is None
        if origin:
            text(page, "Chưa đủ lịch sử để dự báo")
            text(page, f"Hiện có {days} ngày. Cần ít nhất 28 ngày để có kết quả.")
        else:
            assert result["personal"]["next_step"] == "set_opening_balance"
            text(page, "Chưa bắt đầu tính lịch sử")
        expect(page.get_by_text("Tổng chi dự kiến trong 7 ngày", exact=True)).to_have_count(0)
    else:
        assert result["status"] == "ok" and result["predicted_total_vnd"] is not None
        press(page.get_by_role("button", name="Nguồn kết quả", exact=True))
        text(page, "28 ngày lịch sử")
        text(page, "Tổng chi dự kiến trong 7 ngày")


def test_month_outlook_warns_before_the_budget_is_exceeded(make_page, base, evidence):
    page = make_page()
    with client(base, login(page, base)) as api:
        def dong(amount):
            return f"{amount:,} ₫".replace(",", ".")

        before = api.get("/forecast/month").json()
        assert before["status"] == "ok" and before["expected"]["level"] is None
        # Between what is spent and what is expected: not exceeded yet, but likely.
        spent, low = before["room"]["spent_vnd"], before["expected"]["low_vnd"]
        budget = (spent + low) // 2 // 1000 * 1000
        assert spent < budget < low
        plan = dict(zip(BUDGET_FIELDS, (12000000, 0, budget + 1000000, budget, 0), strict=True))
        assert api.put("/budget", json=plan).status_code == 200
        outlook = api.get("/forecast/month").json()
        assert outlook["expected"]["level"] == "likely" and outlook["expected"]["chance_over"] >= .6
        page.reload()
        text(page, "Nhiều khả năng vượt ngân sách tháng này")
        button(page, "Xem vì sao")
        text(page, "Cuối tháng này")
        text(page, dong((outlook["expected"]["predicted_vnd"] + 500) // 1000 * 1000))
        page.screenshot(path=evidence / "likely.png")

        # A demo account stays on its own day, so the payment must be on that day.
        payment = transaction("txn_month_over", note="Khoản làm vượt ngân sách", amount=budget - spent + 1000,
                              date=outlook["as_of_date"])
        assert api.post("/transactions", json=payment).status_code == 201
        assert api.get("/forecast/month").json()["expected"]["level"] == "over"
        page.reload()
        text(page, "Tổng quan tài chính")
        nav(page, "Dự báo")
        text(page, "Đã vượt ngân sách tháng này")
        page.screenshot(path=evidence / "over.png")


def say(page, sentence):
    # While focused and empty, the field also announces its example after the label.
    fill(page, re.compile("^Hỏi hoặc ghi một khoản"), sentence)
    return response(page, "POST", "/assistant/ask", lambda: button(page, "Gửi câu hỏi"), 200)


def test_assistant_records_only_after_saving(make_page, base, demo_db, evidence):
    page = make_page(viewport={"width": 390, "height": 844})
    login(page, base)
    before = user_count(demo_db)
    reply = say(page, "hôm qua ăn bún riêu 45k")
    assert reply["status"] == "draft" and reply["draft"]["note"] == "Ăn bún riêu"
    text(page, "45.000 ₫")
    page.screenshot(path=evidence / "draft.png")
    assert user_count(demo_db) == before
    saved = response(page, "POST", "/transactions", lambda: button(page, "Lưu"), 201)
    assert (saved["amount_vnd"], saved["note"], saved["type"]) == (45000, "Ăn bún riêu", "expense")
    text(page, "Đã ghi vào sổ")
    assert user_count(demo_db) == before + 1
    nav(page, "Thu chi")
    # Tài khoản mẫu có ngày riêng (08/2026), còn sổ mặc định lọc tháng hiện tại.
    press(page.get_by_role("button", name=re.compile("^Chọn thời gian")))
    press(page.get_by_role("menuitem", name="Tất cả thời gian"))
    fill(page, "Tìm giao dịch", "bún riêu")
    expect(page.get_by_role("button", name=re.compile("^Ăn bún riêu "))).to_be_attached()


def test_assistant_learns_a_new_way_of_speaking_for_one_account(make_page, base, evidence):
    page = make_page()
    login(page, base)
    assert say(page, "sắp cháy túi chưa")["status"] == "choose"
    button(page, "Ý khác")
    taught = response(page, "POST", "/assistant/ask", lambda: button(page, "Xem còn được tiêu bao nhiêu"), 200)
    assert taught["meaning"] == "left"
    similar = say(page, "cháy túi chưa ta")
    assert (similar["status"], similar["meaning"], similar["learned"]) == ("answer", "left", True)
    text(page, "Hiểu là: Xem còn được tiêu bao nhiêu. Nhờ câu bạn đã chỉ trước đó.")
    page.screenshot(path=evidence / "learned.png")
    other = make_page()
    login(other, base, "U002")
    assert say(other, "cháy túi chưa ta")["status"] == "choose"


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
        press(page.get_by_text("Nguồn kết quả", exact=True))
        text(page, "Dự báo cơ sở")
        text(page, "679.000 ₫")
        nav(page, "Cảnh báo")
        result = response(page, "GET", "/anomalies", lambda: button(page, "Tải lại cảnh báo"), 200)
        assert result["status"] == "model_unavailable"
        text(page, "Mô hình chưa sẵn sàng")
        expect(page.get_by_role("button", name=ACCEPT_ALERT, exact=True)).to_have_count(0)
        page.screenshot(path=evidence / "model-unavailable.png")
        nav(page, "Thu chi")
        created = create_manual(page, amount=1000, note="Thu chi vẫn dùng khi model lỗi")
        assert created["amount_vnd"] == 1000
        fill(page, "Tìm giao dịch", "Thu chi vẫn dùng khi model lỗi")
        expect(page.get_by_role("button", name=re.compile("^Thu chi vẫn dùng khi model lỗi "))).to_be_attached()


def shown_alert(batch):
    """The app opens on the newest alert that is not a monthly bill."""
    waiting = [item for item in batch["items"] if item["is_anomaly"] and item["review_group"] == "review"]
    return max(waiting, key=lambda item: datetime.fromisoformat(item["timestamp"]))


def alert_group(page, name):
    press(page.get_by_role("checkbox", name=re.compile(rf"^{name} \(\d+\)$")))


def feedback_row(db, tx_id):
    return sql(db, "SELECT is_confirmed_anomaly, created_at, model_version FROM anomaly_feedback "
                   "WHERE user_id='user_001' AND transaction_id=?", (tx_id,))


def test_T24_T25_T27_T41_alert_details_and_feedback(make_page, web_dir, demo_db, evidence):
    with serve_flutter(web_dir, demo_db, evidence / "api.log") as base:
        page = make_page()
        token, batch = login_with_response(page, base, "/anomalies")
        nav(page, "Cảnh báo")
        alert = shown_alert(batch)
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
        press(page.get_by_role("button", name="Chi tiết kỹ thuật", exact=True))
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
        alert_group(page, "Đã xem")
        response(page, "GET", "/learning", lambda: button(page, "Cài đặt"), 200)
        text(page, "Hệ thống đã học gì từ bạn")
        expect(page.get_by_text(re.compile("0/1 đáng xem")).first).to_be_attached()
        page.screenshot(path=evidence / "learning.png")
        payload = response(page, "GET", "/feedback/export",
                           lambda: button(page, "Sao chép CSV phản hồi"), 200, raw=True)
        exported = list(csv.DictReader(io.StringIO(payload.decode("utf-8"))))
        assert len(exported) == 1
        assert exported[0]["transaction_id"] == tx_id and exported[0]["user_id"] == "user_001"
        assert exported[0]["model_version"] == version and exported[0]["is_confirmed_anomaly"].lower() == "false"
        text(page, "Đã sao chép CSV phản hồi.")
        with client(base, token) as api:
            bills = api.get("/recurring").json()["items"]
        nav(page, "Cảnh báo")
        alert_group(page, "Định kỳ")
        page.screenshot(path=evidence / "monthly-bills.png")
        response(page, "PUT", "/recurring/" + bills[0]["transaction_id"],
                 lambda: press(page.get_by_role("button", name="Đúng, hằng tháng", exact=True).first), 200)
        text(page, "Bạn đã xác nhận")
        assert sql(demo_db, "SELECT user_id, confirmed FROM recurring_decisions") == [("user_001", 1)]
    with serve_flutter(web_dir, demo_db, evidence / "api.log") as restarted:
        second = make_page()
        login(second, restarted)
        nav(second, "Cảnh báo")
        alert_group(second, "Đã xem")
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
    first = shown_alert(batch)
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


@pytest.mark.parametrize('state', ['expired', 'revoked'])
def test_session_expiry_returns_to_login(make_page, base, demo_db, state):
    page = make_page()
    token = login(page, base)
    nav(page, 'Cảnh báo')
    text(page, 'Vì sao bị đánh dấu?')
    with sqlite3.connect(demo_db) as connection:
        if state == 'expired':
            connection.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00+00:00'")
        else:
            connection.execute('DELETE FROM sessions')
    # The application polls through its normal UI lifecycle and handles the 401.
    expect(page.get_by_role('heading', name='Chào mừng đến Sổ Mây', exact=True)).to_be_attached(timeout=25000)
    expect(page.get_by_role('button', name='Vào không gian tài chính', exact=True)).to_be_attached()
    with client(base, token) as api:
        assert api.get('/auth/me').status_code == 401


@pytest.mark.parametrize('width,height', [(1360, 900), (390, 844)])
def test_all_screens_and_theme_reload(make_page, base, width, height):
    page = make_page(viewport={'width': width, 'height': height})
    login(page, base)
    for destination, title in [('Tổng quan', 'Tổng quan tài chính'), ('Thu chi', 'Thu chi'),
                               ('Dự báo', 'Dự báo chi tiêu'), ('Cảnh báo', 'Cảnh báo bất thường'),
                               ('Tiết kiệm', 'Kế hoạch tiết kiệm'), ('Ví', 'Ví & ngân hàng')]:
        if destination in ('Dự báo', 'Cảnh báo', 'Tiết kiệm'):
            press(page.get_by_role('tab' if page.viewport_size['width'] < 900 else 'button', name='Phân tích', exact=True))
        press(page.get_by_role('tab' if page.viewport_size['width'] < 900 or destination in ('Dự báo','Cảnh báo','Tiết kiệm') else 'button', name=destination, exact=True))
        expect(page.get_by_role('heading', name=title, exact=True)).to_be_attached()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    button(page, 'Giao diện')
    press(page.get_by_role('menuitemcheckbox', name='Tối', exact=True))
    button(page, 'Giao diện')
    expect(page.get_by_role('menuitemcheckbox', name='Tối', exact=True)).to_be_checked()
    page.keyboard.press('Escape')
    page.reload()
    text(page, 'Tổng quan tài chính')
    button(page, 'Giao diện')
    expect(page.get_by_role('menuitemcheckbox', name='Tối', exact=True)).to_be_checked()
    page.keyboard.press('Escape')
    page.screenshot(path=Path(os.environ.get('SOMAY_REGRESSION_OUTPUT', '.cache/e2e')) / f'theme-{width}.png')


def test_cash_checkpoint_edit_delete_and_restart(make_page, web_dir, tmp_path, evidence):
    from finance_api.security import hash_password
    db = Database(tmp_path / 'personal.sqlite3')
    db.initialize()
    with db.connect() as connection, connection:
        connection.execute('INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)',
                           ('cash-qa', hash_password('local-only-password'), STAMP))
    with serve_flutter(web_dir, db.path, evidence / 'api.log') as base:
        page = make_page()
        page.goto(base)
        button(page, 'Dùng tài khoản hiện có')
        fill(page, 'Tên đăng nhập', 'cash-qa')
        fill(page, 'Mật khẩu', 'local-only-password')
        session = response(page, 'POST', '/auth/web/login', lambda: button(page, 'Vào không gian tài chính'), 200)
        with client(base, session['access_token']) as api:
            cash = api.post('/wallets', json={'name':'Tiền mặt'}).json()
            assert api.get('/balances').json()['cash_vnd'] is None
            assert api.put('/wallets/'+cash['wallet_id']+'/opening-balance',
                           json={'amount_vnd':1000000,'as_of':'2026-11-01T00:00:00+07:00'}).status_code == 200
        nav(page, 'Thu chi')
        created = create_manual(page, amount=50000, note='Tiền mặt E2E')
        with client(base, session['access_token']) as api:
            assert api.get('/balances').json()['cash_vnd'] == 950000
        press(page.get_by_role('button', name='Thao tác với Ăn uống', exact=True).first)
        press(page.get_by_role('menuitem', name='Sửa', exact=True))
        fill(page, 'Số tiền (VND)', '60000')
        response(page, 'PATCH', '/transactions/'+created['transaction_id'], lambda: button(page, 'Lưu'), 200)
        with client(base, session['access_token']) as api:
            assert api.get('/balances').json()['cash_vnd'] == 940000
    with serve_flutter(web_dir, db.path, evidence / 'api.log') as base:
        with client(base) as api:
            token = api.post('/auth/login',json={'user_id':'cash-qa','password':'local-only-password'}).json()['access_token']
        with client(base, token) as api:
            assert api.get('/balances').json()['cash_vnd'] == 940000
            assert api.get('/transactions/'+created['transaction_id']).json()['amount_vnd'] == 60000
            assert api.delete('/transactions/'+created['transaction_id']).status_code == 204
            assert api.get('/balances').json()['cash_vnd'] == 1000000
