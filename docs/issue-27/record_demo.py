"""Record a narrated-by-caption F1–F5 run on isolated Streamlit and SQLite."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from playwright.sync_api import expect, sync_playwright

from acceptance.browser_sync import act, idle, watch
from acceptance.conftest import ROOT, Services
from acceptance.test_browser import button, db_rows, login, nav, stats_period, upload
from finance_api.db import Database
from finance_api.seed import seed_demo


def caption(page, title, details):
    page.evaluate(
        """([title, details]) => {
            let bar = document.getElementById("demo-captions");
            if (!bar) {
                bar = document.createElement("aside");
                bar.id = "demo-captions";
                Object.assign(bar.style, {
                    position: "fixed", zIndex: "9999", left: "0", right: "0", bottom: "0",
                    display: "flex", alignItems: "center", gap: "26px",
                    padding: "12px 26px", background: "#122d26", color: "#fff",
                    font: "17px Arial, sans-serif", pointerEvents: "none"
                });
                bar.append(document.createElement("strong"), document.createElement("span"));
                document.body.append(bar);
            }
            bar.firstElementChild.textContent = title;
            bar.lastElementChild.textContent = details;
        }""",
        [title, details],
    )


def show(page, locator, out, name, milliseconds=5600):
    locator.scroll_into_view_if_needed()
    expect(locator).to_be_visible()
    page.wait_for_timeout(milliseconds)
    page.evaluate("document.getElementById('demo-captions').hidden = true; document.getElementById('demo-captions').style.display = 'none';")
    page.screenshot(path=out / (name + ".png"))
    page.evaluate("document.getElementById('demo-captions').hidden = false; document.getElementById('demo-captions').style.display = 'flex';")


def demonstrate(page, servers, out):
    page.goto(servers.ui_url)
    idle(page)
    caption(page, "SỔ MÂY", "Demo tích hợp F1–F5 · Tài khoản U001 · Dữ liệu synthetic")
    page.wait_for_timeout(3200)
    login(page)
    nav(page, "Thu chi")
    caption(page, "F1 · THU CHI", "Thêm một khoản tạm 123.456 VND rồi đối chiếu mã giao dịch")
    page.get_by_label("Mã giao dịch", exact=True).fill("demo-d427")
    page.get_by_label("Thời điểm (ISO-8601, có múi giờ)", exact=True).fill("2026-11-01T12:34:56.123456+07:00")
    page.get_by_label("Số tiền (VND)", exact=True).fill("123456")
    page.wait_for_timeout(1800)
    button(page, "Lưu giao dịch")
    expect(page.get_by_text("Đã lưu giao dịch vào SQLite.", exact=True)).to_be_visible()
    page.get_by_label("Từ ngày (YYYY-MM-DD)", exact=True).fill("2026-11-01")
    page.get_by_label("Đến ngày (YYYY-MM-DD)", exact=True).fill("2026-11-01")
    button(page, "Áp dụng bộ lọc")
    expect(page.get_by_text("Tổng 1 giao dịch", exact=False)).to_be_visible()
    act(page, lambda: page.get_by_text("Sửa / xóa", exact=True).click())
    page.get_by_label("Mã giao dịch cần sửa / xóa", exact=True).fill("demo-d427")
    act(page, lambda: page.get_by_label("Mã giao dịch cần sửa / xóa", exact=True).press("Enter"))
    act(page, lambda: page.get_by_text("Xác nhận xóa giao dịch và feedback liên quan", exact=True).click())
    button(page, "Xóa giao dịch")
    expect(page.get_by_text("Đã xóa giao dịch.", exact=True)).to_be_visible()
    assert not db_rows(servers, "SELECT 1 FROM transactions WHERE transaction_id='demo-d427'")

    caption(page, "F1 · NHẬP CSV", "Tệp mẫu tháng 11 được nhận đủ 7 dòng")
    upload(page)
    show(page, page.get_by_text("Số dòng chấp nhận: 7", exact=True), out, "f1-csv")

    caption(page, "F2 · DASHBOARD", "Tháng 11/2026: thu 8 triệu, chi 750 nghìn, chênh lệch 7,25 triệu VND")
    stats_period(page)
    values = page.get_by_test_id("stMetricValue")
    expect(values.filter(has_text="8.000.000 VND")).to_be_visible()
    expect(values.filter(has_text="750.000 VND")).to_be_visible()
    expect(values.filter(has_text="7.250.000 VND")).to_be_visible()
    show(page, values.filter(has_text="7.250.000 VND"), out, "f2-dashboard", 6500)

    caption(page, "F3 · DỰ BÁO", "Tổng chi dự kiến 709.187 VND trong 7 ngày từ 22–28/08/2026")
    nav(page, "Dự báo")
    expect(page.get_by_text("Ngày gốc 2026-08-21", exact=False)).to_be_visible()
    expect(values).to_have_text("709.187 VND")
    show(page, values.first, out, "f3-forecast")

    caption(page, "F4 · CẢNH BÁO", "Mở lý do, đánh dấu Đúng và kiểm tra xác nhận đã lưu")
    nav(page, "Cảnh báo")
    button(page, "Mở / tải lại chi tiết")
    page.wait_for_timeout(2200)
    button(page, "Đúng")
    show(page, page.get_by_text("Đã lưu SQLite: Đúng", exact=True), out, "f4-feedback")
    feedback = db_rows(servers, "SELECT is_confirmed_anomaly,model_version FROM anomaly_feedback WHERE user_id='user_001'")
    assert feedback == [(1, "v1.0.0")]

    caption(page, "F5 · TIẾT KIỆM", "Mục tiêu 12 triệu, đã có 2 triệu. Ba kịch bản mất 10, 8 và 7 tháng.")
    nav(page, "Tiết kiệm")
    button(page, "Lưu và so sánh kịch bản")
    expect(values).to_have_text(["10 tháng", "8 tháng", "7 tháng"])
    show(page, values.last, out, "f5-savings", 7000)
    caption(page, "HOÀN TẤT F1–F5", "Streamlit · FastAPI · SQLite · Model v1.0.0 · Hồ sơ QA tại #26")
    page.wait_for_timeout(4600)


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory(prefix="somay-d427-") as scratch:
        scratch = Path(scratch)
        db = Database(scratch / "template.sqlite3")
        db.initialize()
        assert seed_demo(db, ROOT / "data/demo/k1_demo_manifest.json") == 1191
        services = Services(scratch, db.path, "real")
        try:
            services.start("api")
            services.start("ui")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                viewport = {"width": 1360, "height": 900}
                context = browser.new_context(
                    viewport=viewport, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh",
                    record_video_dir=str(scratch / "recordings"), record_video_size=viewport,
                )
                page = context.new_page()
                watch(page)
                page.set_default_timeout(15000)
                video = page.video
                try:
                    demonstrate(page, services, output)
                finally:
                    context.close()
                video.save_as(output / "so-may-f1-f5.webm")
                browser.close()
        finally:
            for name in ("ui", "api"):
                if os.name == "nt" and name in services.processes:
                    process, _ = services.processes[name]
                    if process.poll() is None:
                        subprocess.run(
                            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                            check=False, capture_output=True, timeout=15,
                        )
                services.stop(name)
    receipt = {
        "develop_sha": sha,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "manifest": "k1_synthetic_three_users v1.0.0",
        "dataset_rows": 1191,
        "model_version": "v1.0.0",
        "flows_observed": ["F1", "F2", "F3", "F4", "F5"],
        "capture_elapsed_s_including_startup": round(time.monotonic() - started, 3),
    }
    (output / "recording.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
