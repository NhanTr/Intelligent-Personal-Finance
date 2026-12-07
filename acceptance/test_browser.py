"""#22: UI → real HTTP → SQLite → trusted ML bundle, including rejection paths."""

import json
from pathlib import Path
import sqlite3
import statistics
import time

from playwright.sync_api import expect
import pytest


ROOT = Path(__file__).resolve().parents[1]


def settle(page):
    # Streamlit sends widget events over a websocket, then replaces the page tree.
    # Allow that event to start before waiting for the explicit script-idle state.
    page.wait_for_timeout(200)
    expect(page.get_by_test_id("stApp")).to_have_attribute("data-test-script-state", "notRunning", timeout=15000)


def button(page, name):
    page.get_by_role("button", name=name, exact=True).click()
    settle(page)


def login(page, account="U001"):
    page.get_by_label("Tài khoản", exact=True).click()
    page.get_by_role("option", name=account, exact=True).click()
    page.get_by_label("Mật khẩu", exact=True).fill("demo")
    button(page, "Đăng nhập")
    expect(page.get_by_role("button", name="Đăng xuất / đổi tài khoản")).to_be_visible()


def nav(page, name):
    page.get_by_test_id("stSidebar").get_by_text(name, exact=True).click()
    settle(page)


def db_rows(services, sql, params=()):
    with sqlite3.connect(services.db) as connection:
        return connection.execute(sql, params).fetchall()


def upload(page, content=None, name="stats.csv"):
    nav(page, "Thu chi")
    page.get_by_text("Nhập CSV", exact=True).click()
    settle(page)
    page.locator('input[type="file"]').set_input_files(
        {"name": name, "mimeType": "text/csv", "buffer": content}
        if content is not None else str(ROOT / "contracts/samples/http_stats_duy.csv"))
    settle(page)
    button(page, "Nhập toàn bộ CSV")


def stats_period(page, start="2026-11-01", end="2026-11-30"):
    nav(page, "Dashboard")
    page.get_by_label("Kỳ từ ngày (YYYY-MM-DD)", exact=True).fill(start)
    page.get_by_label("Kỳ đến ngày (YYYY-MM-DD)", exact=True).fill(end)
    button(page, "Xem thống kê")


def test_f1_f5_chain_persistence_and_hand_checked_numbers(page, services):
    login(page)
    nav(page, "Thu chi")
    expect(page.get_by_text("Tổng 388 giao dịch", exact=False)).to_be_visible()
    button(page, "Trang sau")
    expect(page.get_by_role("button", name="Trang trước")).to_be_enabled()
    page.get_by_label("Mã giao dịch", exact=True).fill("requested-id")
    stamp = "2026-11-01T12:34:56.123456+07:00"
    page.get_by_label("Thời điểm (ISO-8601, có múi giờ)", exact=True).fill(stamp)
    page.get_by_label("Số tiền (VND)", exact=True).fill("123456")
    time.sleep(1.1)  # Exposes the historical changing-default form regression.
    button(page, "Lưu giao dịch")
    expect(page.get_by_text("Đã lưu giao dịch vào SQLite.", exact=True)).to_be_visible()
    assert db_rows(services, "SELECT timestamp,amount_vnd FROM transactions WHERE transaction_id='requested-id'") == [(stamp, 123456)]
    page.get_by_label("Từ ngày (YYYY-MM-DD)", exact=True).fill("2026-11-01")
    page.get_by_label("Đến ngày (YYYY-MM-DD)", exact=True).fill("2026-11-01")
    button(page, "Áp dụng bộ lọc")
    expect(page.get_by_text("Tổng 1 giao dịch", exact=False)).to_be_visible()
    page.get_by_text("Sửa / xóa", exact=True).click()
    settle(page)
    page.get_by_label("Mã giao dịch cần sửa / xóa", exact=True).fill("requested-id")
    page.get_by_label("Mã giao dịch cần sửa / xóa", exact=True).press("Enter")
    settle(page)
    page.get_by_label("Ghi chú", exact=True).fill("đã sửa qua UI")
    button(page, "Lưu thay đổi")
    expect(page.get_by_text("Đã lưu thay đổi.", exact=True)).to_be_visible()
    assert db_rows(services, "SELECT timestamp,note FROM transactions WHERE transaction_id='requested-id'") == [(stamp, "đã sửa qua UI")]
    page.get_by_text("Xác nhận xóa giao dịch và feedback liên quan", exact=True).click()
    expect(page.get_by_label("Xác nhận xóa giao dịch và feedback liên quan", exact=True)).to_be_checked()
    settle(page)
    button(page, "Xóa giao dịch")
    expect(page.get_by_text("Đã xóa giao dịch.", exact=True)).to_be_visible()
    assert not db_rows(services, "SELECT 1 FROM transactions WHERE transaction_id='requested-id'")
    upload(page)
    expect(page.get_by_text("Số dòng chấp nhận: 7", exact=True)).to_be_visible()
    stats_period(page)
    for value in ("8.000.000 VND", "750.000 VND", "7.250.000 VND"):
        expect(page.get_by_test_id("stMetricValue").filter(has_text=value)).to_be_visible()
    expect(page.get_by_text("Kỳ trước 2026-10-02 – 2026-10-31", exact=True)).to_be_visible()
    expect(page.get_by_role("table", name="Chi theo danh mục")).to_contain_text("300.000 VND")
    nav(page, "Dự báo")
    expect(page.get_by_text("Ngày gốc 2026-08-21", exact=False)).to_be_visible()
    expect(page.get_by_test_id("stMetricValue")).to_have_text("709.187 VND")
    nav(page, "Cảnh báo")
    button(page, "Mở / tải lại chi tiết")
    button(page, "Đúng")
    expect(page.get_by_text("Đã lưu SQLite: Đúng", exact=True)).to_be_visible()
    first = db_rows(services, "SELECT transaction_id,is_confirmed_anomaly,model_version,created_at FROM anomaly_feedback WHERE user_id='user_001'")
    assert len(first) == 1 and first[0][1:3] == (1, "v1.0.0")
    button(page, "Đúng")
    expect(page.get_by_text("Đã lưu SQLite: Đúng", exact=True)).to_be_visible()
    assert db_rows(services, "SELECT transaction_id,is_confirmed_anomaly,model_version,created_at FROM anomaly_feedback WHERE user_id='user_001'") == first
    button(page, "Sai")
    expect(page.get_by_text("Đã lưu SQLite: Sai", exact=True)).to_be_visible()
    with page.expect_download() as downloaded:
        page.get_by_role("button", name="Xuất feedback CSV").click()
    content = Path(downloaded.value.path()).read_text(encoding="utf-8")
    assert content.splitlines()[0] == "transaction_id,user_id,is_confirmed_anomaly,model_version,created_at"
    assert ",user_001,false,v1.0.0," in content
    nav(page, "Tiết kiệm")
    button(page, "Lưu và so sánh kịch bản")
    expect(page.get_by_test_id("stMetricValue")).to_have_text(["10 tháng", "8 tháng", "7 tháng"])
    services.restart("api")
    services.restart("ui")
    page.reload()
    login(page)
    stats_period(page)
    expect(page.get_by_test_id("stMetricValue").filter(has_text="7.250.000 VND")).to_be_visible()
    nav(page, "Tiết kiệm")
    expect(page.get_by_test_id("stMetricValue")).to_have_text(["10 tháng", "8 tháng", "7 tháng"])
    nav(page, "Cảnh báo")
    button(page, "Mở / tải lại chi tiết")
    expect(page.get_by_text("Đã lưu SQLite: Sai", exact=True)).to_be_visible()


def test_csv_rollback_duplicate_and_owner_warning(page, services):
    login(page)
    broken = b'transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer\nx,2026-11-01T12:00:00+07:00,expense,100,food,false\ny,broken,expense,-1,food,false\n'
    upload(page, broken, "bad.csv")
    expect(page.get_by_text("CSV bị từ chối toàn bộ.", exact=False)).to_be_visible()
    expect(page.get_by_text("Số dòng chấp nhận: 0", exact=True)).to_be_visible()
    assert not db_rows(services, "SELECT 1 FROM transactions WHERE transaction_id='x'")
    upload(page)
    expect(page.get_by_text("Số dòng chấp nhận: 7", exact=True)).to_be_visible()
    button(page, "Nhập toàn bộ CSV")
    expect(page.get_by_text("Số dòng chấp nhận: 0", exact=True)).to_be_visible()
    assert db_rows(services, "SELECT count(*) FROM transactions WHERE transaction_id LIKE 'GD%'") == [(7,)]
    foreign = b'transaction_id,user_id,timestamp,type,amount_vnd,category,is_internal_transfer\nforeign,user_002,2026-11-01T12:00:00+07:00,expense,100,food,false\n'
    upload(page, foreign, "foreign.csv")
    expect(page.get_by_text("Số dòng chấp nhận: 1", exact=True)).to_be_visible()
    expect(page.get_by_text("Cảnh báo", exact=True).last).to_be_visible()
    assert db_rows(services, "SELECT user_id FROM transactions WHERE transaction_id='foreign'") == [("user_001",)]


def test_two_sessions_owner_isolation_and_revoked_login(page, browser, services):
    login(page)
    with services.api() as api:
        row = {"transaction_id": "private-a", "timestamp": "2026-11-01T12:00:00+07:00", "type": "expense", "amount_vnd": 123,
               "category": "food", "is_internal_transfer": False, "note": "A-private-note"}
        assert api.post("/transactions", json=row).status_code == 201
    second_context = browser.new_context()
    try:
        other = second_context.new_page()
        other.goto(services.ui_url)
        login(other, "U002")
        nav(other, "Thu chi")
        expect(other.get_by_text("A-private-note", exact=True)).to_have_count(0)
        with services.api("user_002") as api:
            for method in ("get", "patch", "delete"):
                kwargs = {"json": {"note": "denied"}} if method == "patch" else {}
                assert getattr(api, method)("/transactions/private-a", **kwargs).status_code == 404
            assert api.post("/transactions", json={**row, "amount_vnd": 456, "note": "B-private-note"}).status_code == 201
        assert db_rows(services, "SELECT user_id,amount_vnd FROM transactions WHERE transaction_id='private-a' ORDER BY user_id") == [("user_001", 123), ("user_002", 456)]
        button(page, "Đăng xuất / đổi tài khoản")
        login(page, "U002")
        nav(page, "Thu chi")
        expect(page.get_by_text("A-private-note", exact=True)).to_have_count(0)
        with sqlite3.connect(services.db) as conn:
            conn.execute("DELETE FROM sessions WHERE user_id='user_002'")
        nav(page, "Dashboard")
        expect(page.get_by_role("button", name="Đăng nhập", exact=True)).to_be_visible()
        expect(page.get_by_text("Phiên đã hết hạn.", exact=False)).to_be_visible()
    finally:
        second_context.close()


def test_forecast_boundaries_and_new_account(page, services):
    login(page)
    nav(page, "Dự báo")
    for origin, sufficient in (("2026-01-27", False), ("2026-01-28", True), ("2026-12-08", False)):
        page.get_by_label("Ngày gốc dự báo (YYYY-MM-DD)").fill(origin)
        button(page, "Chạy dự báo")
        if sufficient:
            expect(page.get_by_test_id("stMetricValue")).to_be_visible()
        else:
            expect(page.get_by_text("Chưa đủ lịch sử đã xác nhận:", exact=False)).to_be_visible()
            expect(page.get_by_test_id("stMetricValue")).to_have_count(0)
    with sqlite3.connect(services.db) as conn:
        conn.execute("DELETE FROM transactions WHERE user_id='user_003'")
        conn.execute("UPDATE users SET tracking_start_date=NULL,tracking_end_date=NULL,demo_dataset_id=NULL,demo_dataset_version=NULL,demo_forecast_as_of_date=NULL WHERE user_id='user_003'")
    button(page, "Đăng xuất / đổi tài khoản")
    login(page, "U003")
    nav(page, "Dự báo")
    expect(page.get_by_text("0 ngày; cần 28 ngày.", exact=False)).to_be_visible()
    nav(page, "Cảnh báo")
    expect(page.get_by_text("Không có giao dịch được đánh dấu", exact=False)).to_be_visible()


@pytest.mark.parametrize("services", ["missing", "corrupt"], indirect=True)
def test_model_failure_keeps_core_working(page, services):
    login(page)
    nav(page, "Dự báo")
    expect(page.get_by_text("Dự báo cơ sở:", exact=False)).to_be_visible()
    # CSV hand-check: user_001 expenses from 15–21 August total 679,000 VND.
    expect(page.get_by_test_id("stMetricValue")).to_have_text("679.000 VND")
    nav(page, "Cảnh báo")
    expect(page.get_by_text("Mô hình phát hiện bất thường chưa sẵn sàng.", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Đúng", exact=True)).to_have_count(0)
    upload(page)
    expect(page.get_by_text("Số dòng chấp nhận: 7", exact=True)).to_be_visible()


def test_stale_feedback_requires_new_confirmation(page, services):
    login(page)
    nav(page, "Cảnh báo")
    button(page, "Mở / tải lại chi tiết")
    with services.api() as api:
        batch = api.get("/anomalies").json()
        alert = next(item for item in batch["items"] if item["is_anomaly"])
        assert api.patch("/transactions/" + alert["transaction_id"], json={"amount_vnd": int(alert["amount_vnd"]) + 1}).status_code == 200
    button(page, "Đúng")
    expect(page.get_by_text("STALE_TRANSACTION", exact=False)).to_be_visible()
    assert not db_rows(services, "SELECT 1 FROM anomaly_feedback")
    button(page, "Mở / tải lại chi tiết")
    button(page, "Đúng")
    expect(page.get_by_text("Đã lưu SQLite: Đúng", exact=True)).to_be_visible()


def test_network_loss_never_reports_feedback_saved(page, services):
    login(page)
    nav(page, "Cảnh báo")
    button(page, "Mở / tải lại chi tiết")
    services.stop("api")
    button(page, "Đúng")
    expect(page.get_by_text("CONNECTION_ERROR", exact=False)).to_be_visible()
    expect(page.get_by_text("Đã lưu SQLite:", exact=False)).to_have_count(0)
    assert not db_rows(services, "SELECT 1 FROM anomaly_feedback")


def test_savings_edges_and_empty_statistics(page, services):
    login(page, "U002")
    stats_period(page)
    expect(page.get_by_text("Hai kỳ không có chi.", exact=True)).to_be_visible()
    nav(page, "Tiết kiệm")
    for goal, income, optional, expected in ((0, 8000000, 3000000, ["0 tháng"] * 3),
                                               (12000000, 0, 3000000, ["Chưa thể đạt"] * 3),
                                               (12000000, 8000000, 0, ["3 tháng"] * 3)):
        page.get_by_label("Mục tiêu (VND)", exact=True).fill(str(goal))
        page.get_by_label("Thu nhập mỗi tháng (VND)", exact=True).fill(str(income))
        page.get_by_label("Chi tùy chọn mỗi tháng (VND)", exact=True).fill(str(optional))
        button(page, "Lưu và so sánh kịch bản")
        expect(page.get_by_test_id("stMetricValue")).to_have_text(expected)


def test_warm_http_latency(services):
    results = {}
    with services.api() as api:
        for endpoint in ("/forecast?as_of_date=2026-08-21", "/anomalies"):
            assert api.get(endpoint).status_code == 200
            samples = []
            for _ in range(20):
                start = time.perf_counter()
                assert api.get(endpoint).status_code == 200
                samples.append(time.perf_counter() - start)
            results[endpoint] = {"samples_seconds": samples, "median": statistics.median(samples),
                                 "p95": sorted(samples)[18], "max": max(samples)}
    (services.directory / "latency.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    for result in results.values():
        assert result["max"] <= 3, results


def test_desktop_and_mobile_render_without_horizontal_overflow(page, services):
    login(page)
    for width, height in ((1440, 1000), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(400)  # Let the native sidebar viewport transition finish.
        if width < 640:
            collapse = page.get_by_role("button", name="Collapse sidebar", exact=True)
            if collapse.is_visible():
                collapse.click()
                page.wait_for_timeout(400)
            expect(page.get_by_role("heading", name="Tổng quan tài chính", exact=True)).to_be_in_viewport()
        page.wait_for_function("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path=str(services.directory / f"dashboard-{width}.png"), full_page=True)
