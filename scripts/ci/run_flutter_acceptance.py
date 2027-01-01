"""Verify a built Flutter Web client through the real API, SQLite and ML."""

from argparse import ArgumentParser
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import statistics
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit

import httpx
from playwright.sync_api import expect, sync_playwright

from finance_api.db import Database
from finance_api.seed import seed_demo

# Shared CI machines are slow at times; waiting longer never turns a wrong result into a pass.
expect.set_options(timeout=15_000)

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data/demo/k1_demo_manifest.json"
MANUAL_TRANSACTIONS = ROOT / "qa/fixtures/manual_transactions.json"


@contextmanager
def serve_flutter(web, db, logs, *, model_pointer=ROOT / "artifacts/models/active.json"):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with logs.open("ab") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "finance_api", "--db-path", str(db), "serve",
             "--port", str(port), "--web-dir", str(web)],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "FINANCE_MODEL_POINTER": str(model_pointer), "FINANCE_APP_ORIGIN": base},
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        process_record = logs.parent / "processes.jsonl"
        with process_record.open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps({"pid": process.pid, "state": "started", "command": process.args}) + "\n")
        try:
            with httpx.Client(timeout=1.0, trust_env=False) as client:
                until = time.monotonic() + 40
                while time.monotonic() < until:
                    if process.poll() is not None:
                        raise RuntimeError(f"API stopped during startup; see {logs}")
                    try:
                        if client.get(base + "/health").status_code == 200:
                            break
                    except httpx.RequestError:
                        pass
                    time.sleep(0.1)
                else:
                    raise TimeoutError(f"API readiness timeout; see {logs}")
            yield base
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        capture_output=True, check=False, timeout=15,
                    )
                if process.poll() is None:
                    process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            with process_record.open("a", encoding="utf-8") as ledger:
                ledger.write(json.dumps({"pid": process.pid, "state": "stopped", "exit_code": process.poll()}) + "\n")


def vietnam_today():
    """The app works in Vietnam time; a CI machine in UTC is a day behind for seven hours."""
    return datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")


def press(target):
    """Click a Flutter control once it is ready and no longer moving.

    A forced click skips Playwright's own stability check, so a control that is
    still moving (screen loading, dialog opening, message appearing) would be missed.
    """
    expect(target).to_be_enabled(timeout=30_000)
    until, previous = time.monotonic() + 5, None
    while time.monotonic() < until:
        box = target.bounding_box()
        if box is not None and box == previous:
            break
        previous = box
        target.page.wait_for_timeout(100)
    target.click(force=True)


def button(page, name):
    press(page.get_by_role("button", name=name, exact=True))


def nav(page, label):
    if label in ('Dự báo', 'Cảnh báo', 'Tiết kiệm'):
        press(page.get_by_text('Phân tích', exact=True).first)
        press(page.get_by_role('tab', name=label, exact=True))
        return
    press(page.get_by_text(label, exact=True).first)


def text(page, value):
    expect(page.get_by_text(value, exact=True).first).to_be_attached(timeout=20000)


def response(page, method, path, action, status):
    with page.expect_response(
        lambda reply: reply.request.method == method and urlsplit(reply.url).path == path,
        timeout=25000,
    ) as captured:
        action()
    reply = captured.value
    assert reply.status == status, (method, path, reply.status)
    data = None if status == 204 else reply.json()
    if path == '/auth/web/login' and status == 200:
        data['access_token'] = next(c['value'] for c in page.context.cookies() if c['name']=='somay_session')
    return data


def fill(page, name, value):
    field = page.get_by_label(name, exact=True)
    # Flutter replaces the semantics input after focus. On a busy/headless
    # renderer the first click can precede that focus transition. Retry only
    # reversible text entry, never the submit request, and assert the real value.
    for attempt in range(3):
        field.click(force=True)
        page.wait_for_timeout(150)
        page.keyboard.press("Control+A")
        page.keyboard.insert_text(value)
        try:
            expect(field).to_have_value(value, timeout=1500)
            return
        except AssertionError:
            if attempt == 2:
                raise


def screenshot(page, output, name, recording):
    page.evaluate("document.getElementById('evidence-caption')?.remove()")
    page.screenshot(path=output / (name + ".png"))
    if recording:
        captions = {
            "flutter-login": "Sổ Mây Flutter Web · Dữ liệu demo · Đăng nhập U001",
            "f1-manual": "F1 · Tạo, sửa, xóa giao dịch thủ công · Dữ liệu thống kê qua API",
            "f2-dashboard": "F2 · Thu 8.000.000 ₫, chi 750.000 ₫, chênh lệch 7.250.000 ₫",
            "f3-forecast": "F3 · Dự báo 709.187 ₫ cho 22–28/08/2026",
            "f4-feedback": "F4 · Xem lý do và lưu xác nhận vào SQLite",
            "f5-savings": "F5 · Ba kịch bản tiết kiệm mất 10, 8 và 7 tháng",
        }
        page.evaluate("""caption => {
            const bar = document.createElement('aside');
            bar.id = 'evidence-caption';
            bar.textContent = caption;
            Object.assign(bar.style, {position:'fixed',bottom:'0',left:'0',right:'0',
                background:'#16352c',color:'white',padding:'13px 25px',
                zIndex:'100000',font:'18px Arial',pointerEvents:'none'});
            document.body.append(bar);
        }""", captions[name])
        page.wait_for_timeout(5500)


def sql(db, query, args=()):
    with closing(sqlite3.connect(db)) as connection:
        return connection.execute(query, args).fetchall()


def create_statistics_fixtures(base, token):
    """Create fixed rows through the manual JSON API after the UI CRUD checks."""
    rows = json.loads(MANUAL_TRANSACTIONS.read_text(encoding="utf-8"))
    with httpx.Client(base_url=base, headers={"Authorization": f"Bearer {token}"},
                      trust_env=False, timeout=15) as client:
        for row in rows:
            reply = client.post("/transactions", json=row)
            assert reply.status_code == 201, reply.text
            saved = reply.json()
            assert saved["user_id"] == "user_001"
            assert saved["is_internal_transfer"] == row["is_internal_transfer"]
        duplicate = client.post("/transactions", json={**rows[0], "amount_vnd": 999})
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "DUPLICATE_TRANSACTION"
    return len(rows)


def measure(base, token):
    timings = {}
    with httpx.Client(base_url=base, headers={"Authorization": f"Bearer {token}"},
                      trust_env=False, timeout=15) as client:
        for route in ("/forecast?as_of_date=2026-08-21", "/anomalies"):
            assert client.get(route).status_code == 200
            samples = []
            for _ in range(20):
                started = time.perf_counter()
                reply = client.get(route)
                elapsed = (time.perf_counter() - started) * 1000
                assert reply.status_code == 200
                samples.append(elapsed)
            assert max(samples) <= 3000, (route, samples)
            timings[route] = {
                "samples_ms": samples, "median_ms": statistics.median(samples),
                "p95_ms": sorted(samples)[18], "max_ms": max(samples),
            }
    return timings


def exercise(page, base, db, output, record):
    assert page.goto(base, wait_until="domcontentloaded").ok
    expect(page.get_by_role("button", name="Vào không gian tài chính")).to_be_attached(timeout=60000)
    screenshot(page, output, "flutter-login", record)
    fill(page, "Mật khẩu demo", "sai")
    response(page, "POST", "/auth/web/login", lambda: button(page, "Vào không gian tài chính"), 401)
    text(page, "Thông tin đăng nhập không hợp lệ.")
    fill(page, "Mật khẩu demo", "demo")
    signed_in = response(page, "POST", "/auth/web/login", lambda: button(page, "Vào không gian tài chính"), 200)
    assert signed_in["user"]["user_id"] == "user_001"
    text(page, "Tổng quan tài chính")

    nav(page, "Thu chi")
    # Fixed-date acceptance transactions must remain visible in every calendar month.
    button(page, "Bỏ lọc")
    button(page, "Thêm giao dịch")
    # Flutter fills the semantics input only while the field has focus.
    press(page.get_by_label("Ngày", exact=True))
    expect(page.get_by_label("Ngày", exact=True)).to_have_value(re.compile(r"^\d\d/\d\d/\d{4}$"))
    fill(page, "Ngày", "31/02/2026")
    fill(page, "Giờ", "12:34")
    press(page.get_by_role("button", name=re.compile("^Danh mục")).last)
    press(page.get_by_role("menuitem", name="Ăn uống", exact=True))
    fill(page, "Số tiền (VND)", "123456")
    fill(page, "Ghi chú", "QA Flutter")
    button(page, "Lưu")
    text(page, "Nhập ngày dạng 31/12/2026.")
    assert sql(db, "SELECT COUNT(*) FROM transactions WHERE user_id='user_001'") == [(388,)]
    button(page, "Hủy")
    button(page, "Thêm giao dịch")
    fill(page, "Ngày", "14/11/2026")
    fill(page, "Giờ", "12:34")
    press(page.get_by_role("button", name=re.compile("^Danh mục")).last)
    press(page.get_by_role("menuitem", name="Ăn uống", exact=True))
    fill(page, "Số tiền (VND)", "123456")
    fill(page, "Ghi chú", "QA Flutter")
    entry = response(page, "POST", "/transactions", lambda: button(page, "Lưu"), 201)
    entry_id = entry["transaction_id"]
    assert entry["timestamp"] == "2026-11-14T12:34:00.000000+07:00", entry["timestamp"]
    fill(page, "Tìm giao dịch", "QA Flutter")
    expect(page.get_by_text(re.compile(r"^QA Flutter(?:\s|$)")).first).to_be_attached()
    press(page.get_by_role("button", name="Thao tác với Ăn uống", exact=True).first)
    press(page.get_by_role("menuitem", name="Sửa", exact=True))
    text(page, "Sửa giao dịch")
    fill(page, "Ghi chú", "QA Flutter đã sửa")
    button(page, "Chọn ngày")
    button(page, "OK")
    press(page.get_by_label("Ngày", exact=True))
    expect(page.get_by_label("Ngày", exact=True)).to_have_value("14/11/2026")
    button(page, "Chọn giờ")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("group", name=re.compile(r"Chọn giờ \(Việt Nam\)"))).to_be_attached()
    press(dialog.get_by_role("button", name="OK", exact=True))
    expect(dialog).to_be_hidden()
    updated = response(page, "PATCH", f"/transactions/{entry_id}", lambda: button(page, "Lưu"), 200)
    text(page, "Đã cập nhật giao dịch.")
    assert updated["timestamp"] == entry["timestamp"]
    stored = sql(db, "SELECT timestamp, note FROM transactions WHERE transaction_id=?", (entry_id,))
    assert stored == [(entry["timestamp"], "QA Flutter đã sửa")]
    # Reopen the persisted record after refresh before the independent delete check.
    page.reload()
    text(page, "Tổng quan tài chính")
    nav(page, "Thu chi")
    button(page, "Bỏ lọc")
    fill(page, "Tìm giao dịch", "QA Flutter")
    expect(page.get_by_text(re.compile(r"^QA Flutter đã sửa(?:\s|$)")).first).to_be_attached()
    press(page.get_by_role("button", name="Thao tác với Ăn uống", exact=True).first)
    page.get_by_role("menuitem", name="Xóa", exact=True).click()
    response(page, "DELETE", f"/transactions/{entry_id}", lambda: button(page, "Xóa"), 204)
    assert sql(db, "SELECT note FROM transactions WHERE transaction_id=?", (entry_id,)) == []

    expect(page.get_by_role("button", name="Nhập CSV", exact=True)).to_have_count(0)
    expect(page.locator('input[type="file"]')).to_have_count(0)
    fill(page, "Tìm giao dịch", "")
    created_fixtures = create_statistics_fixtures(base, signed_in["access_token"])
    assert created_fixtures == 7
    assert sql(db, "SELECT amount_vnd FROM transactions WHERE user_id='user_001' AND transaction_id='GD001'") == [(8000000,)]
    nav(page, "Tổng quan")
    nav(page, "Thu chi")
    screenshot(page, output, "f1-manual", record)
    assert sql(db, "SELECT COUNT(*) FROM transactions WHERE user_id='user_001'") == [(395,)]

    nav(page, "Tổng quan")
    text(page, "8.000.000 ₫")
    text(page, "750.000 ₫")
    text(page, "7.250.000 ₫")
    screenshot(page, output, "f2-dashboard", record)

    nav(page, "Dự báo")
    text(page, "709.187 ₫")
    text(page, "22/08/2026 – 28/08/2026")
    screenshot(page, output, "f3-forecast", record)

    nav(page, "Cảnh báo")
    text(page, "Vì sao bị đánh dấu?")
    with page.expect_response(lambda r: r.request.method == "POST" and
                              urlsplit(r.url).path.endswith("/feedback")) as feedback:
        button(page, "Đúng · cần xem xét")
    assert feedback.value.status == 200
    assert feedback.value.json()["is_confirmed_anomaly"] is True
    text(page, "Đã xác nhận cần xem xét")
    assert sql(db, "SELECT is_confirmed_anomaly, model_version FROM anomaly_feedback") == [(1, feedback.value.json()["model_version"])]
    screenshot(page, output, "f4-feedback", record)

    nav(page, "Tiết kiệm")
    text(page, "Đề xuất")
    press(page.get_by_text("Tự nhập", exact=True))
    for name, amount in (("Mục tiêu", 12000000), ("Đã tiết kiệm", 2000000), ("Thu nhập mỗi tháng", 8000000),
                         ("Chi thiết yếu mỗi tháng", 4000000), ("Chi tùy chọn mỗi tháng", 3000000)):
        fill(page, name, str(amount))
    saved = response(page, "PUT", "/budget", lambda: button(page, "Lưu và so sánh kịch bản"), 200)
    assert saved["budget"]["target_vnd"] == 12000000
    assert sql(db, "SELECT user_id, target_vnd FROM budgets") == [("user_001", 12000000)]
    for months in ("10 tháng", "8 tháng", "7 tháng"):
        text(page, months)
    screenshot(page, output, "f5-savings", record)
    timing = None if record else measure(base, signed_in["access_token"])
    if timing:
        (output / "latency.json").write_text(json.dumps(timing, indent=2) + "\n", encoding="utf-8")
    if not record:
        with page.expect_response(lambda r: r.request.method == "POST" and
                                  urlsplit(r.url).path == "/auth/logout") as logout:
            nav(page, "Đổi tài khoản")
        assert logout.value.status == 204
        text(page, "Chào mừng đến Sổ Mây")
        assert sql(db, "SELECT COUNT(*) FROM sessions") == [(0,)]
        press(page.get_by_role("button", name=re.compile("^Tài khoản demo")))
        press(page.get_by_role("menuitem", name=re.compile("^U002")))
        fill(page, "Mật khẩu demo", "demo")
        second = response(page, "POST", "/auth/web/login", lambda: button(page, "Vào không gian tài chính"), 200)
        assert second["user"]["user_id"] == "user_002"
        nav(page, "Tiết kiệm")
        press(page.get_by_text("Tự nhập", exact=True))
        text(page, "Chưa thể tính kịch bản")
        assert not sql(db, "SELECT 1 FROM budgets WHERE user_id='user_002'")
        assert httpx.get(base + "/auth/me", headers={"Authorization": "Bearer " + signed_in["access_token"]}).status_code == 401

    return {
        "flows": ["F1 auth and manual UI CRUD", "F2 statistics", "F3 forecast",
                  "F4 persistent feedback", "F5 persistent budget"],
        "statistics_fixtures_created_via_json_api": created_fixtures, "forecast_vnd": 709187, "savings_months": [10, 8, 7],
        "invalid_login": "rejected",
        "date_only_entry": "rejected",
        "timestamp_after_picker": updated["timestamp"],
        "duplicate_manual_id": "rejected",
        "transaction_upload_ui": "absent",
        "cross_account_saved_budget": None if record else "isolated",
        "warm_http_samples_per_route": None if record else 20,
    }


def checkout_state():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=ROOT, text=True).strip()
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True)
    return sha, tree, status


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--web-dir", type=Path, default=ROOT / "mobile/build/web")
    parser.add_argument("--record", action="store_true", help="Save a video and hold each confirmed screen.")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    web = args.web_dir.resolve()
    started = datetime.now(timezone.utc)
    state = checkout_state()
    bundle_hash = sha256((web / "main.dart.js").read_bytes()).hexdigest()
    with TemporaryDirectory(prefix="somay-flutter-") as staging:
        scratch = Path(staging)
        db = Database(scratch / "demo.sqlite3")
        db.initialize()
        assert seed_demo(db, MANIFEST) == 1191
        with serve_flutter(web, db.path, output / "api.log") as base, sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            viewport = {"width": 1360, "height": 900}
            context = browser.new_context(
                viewport=viewport, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh",
                **({"record_video_dir": scratch / "recording", "record_video_size": viewport}
                   if args.record else {}),
            )
            page = context.new_page()
            page.set_default_timeout(18000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                checks = exercise(page, base, db.path, output, args.record)
                assert not errors, errors
                chromium = browser.version
            except Exception:
                page.screenshot(path=output / "failure.png")
                (output / "semantics.txt").write_text(
                    page.locator("body").aria_snapshot(), encoding="utf-8",
                )
                raise
            finally:
                video = page.video
                context.close()
                if video is not None:
                    video.save_as(output / "so-may-f1-f5.webm")
            if args.record:
                narrow = browser.new_page(viewport={"width": 390, "height": 844}, locale="vi-VN")
                assert narrow.goto(base, wait_until="domcontentloaded").ok
                expect(narrow.get_by_role("button", name="Vào không gian tài chính")).to_be_attached(timeout=60000)
                fill(narrow, "Mật khẩu demo", "demo")
                response(narrow, "POST", "/auth/web/login", lambda: button(narrow, "Vào không gian tài chính"), 200)
                text(narrow, "Tổng quan tài chính")
                text(narrow, "7.250.000 ₫")
                narrow.screenshot(path=output / "flutter-390.png")
                narrow.close()
            browser.close()

    assert checkout_state() == state, "The checkout changed during acceptance"
    assert sha256((web / "main.dart.js").read_bytes()).hexdigest() == bundle_hash, "The Flutter build changed during acceptance"
    sha, tree, status = state
    receipt = {
        "sha": sha,
        "git_tree_sha": tree,
        "worktree_dirty": bool(status.strip()),
        "started_at": started.isoformat(),
        "flutter_js_sha256": bundle_hash,
        "manifest_sha256": sha256(MANIFEST.read_bytes()).hexdigest(),
        "chromium": chromium,
        "seconds": (datetime.now(timezone.utc) - started).total_seconds(),
        **checks,
    }
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
