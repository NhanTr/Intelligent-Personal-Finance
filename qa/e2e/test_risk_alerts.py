"""F4.1 in a real Flutter browser: the demo bank, the saved model and the owner's answers."""

from dataclasses import replace
from datetime import datetime, timedelta
import os
from pathlib import Path
import re
from shutil import copytree
from urllib.parse import urlsplit

from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect
import pytest

from finance_api.app import create_app
from scripts.ci.run_flutter_acceptance import button, fill, press
from scripts.ci.run_sepay_acceptance import serve
from scripts.seed_risk_alert_demo import PASSWORD, USER, VN, DemoBank, build, pay

ROOT = Path(__file__).resolve().parents[2]
CRITICAL, WAITING = "Cần kiểm tra ngay một giao dịch", "Có giao dịch cần bạn xác nhận"


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    folder = tmp_path_factory.mktemp("risk-demo")
    build(folder, datetime.now(VN))
    return folder


@pytest.fixture
def demo(story, tmp_path):
    folder = tmp_path / "demo"
    copytree(story, folder)
    web = Path(os.environ.get("SOMAY_E2E_WEB_DIR", ROOT / "mobile/build/web"))
    app = create_app(folder / "risk-demo.sqlite3", sepay_client=DemoBank(folder / "bank.json"),
                     sepay_key=(folder / "demo.key").read_text(encoding="ascii"))
    app.mount("/", StaticFiles(directory=web, html=True))
    with serve(app) as base:
        app.state.settings = replace(app.state.settings, app_origin=base)
        yield base, folder


@pytest.fixture
def shots():
    folder = Path(os.environ.get("SOMAY_RISK_OUTPUT", ROOT / ".cache/risk-evidence"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def card(page, title):
    return page.get_by_role("group", name=re.compile("^" + title))


def sign_in(browser, base, width, height, theme="Sáng"):
    context = browser.new_context(viewport={"width": width, "height": height}, locale="vi-VN",
                                  timezone_id="Asia/Ho_Chi_Minh", device_scale_factor=2)
    page = context.new_page()
    page.set_default_timeout(15000)
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.goto(base)
    button(page, "Giao diện")
    press(page.get_by_role("menuitemcheckbox", name=theme, exact=True))
    button(page, "Dùng tài khoản hiện có")
    fill(page, "Tên đăng nhập", USER)
    fill(page, "Mật khẩu", PASSWORD)
    button(page, "Vào không gian tài chính")
    expect(card(page, CRITICAL)).to_be_attached()
    return page


def api(page, path):
    reply = page.context.request.get(urlsplit(page.url)._replace(path=path, fragment="").geturl())
    assert reply.status == 200, reply.text()
    return reply.json()


@pytest.mark.parametrize("width, height, theme", [(1360, 1000, "Sáng"), (390, 844, "Tối")], ids=["desktop-light", "phone-dark"])
def test_owner_reports_a_payment_and_gets_the_protection_steps(browser, demo, shots, width, height, theme):
    base, _ = demo
    page = sign_in(browser, base, width, height, theme)
    before = api(page, "/risk-alerts/summary")
    assert before["critical_count"] == 1 and before["pending_confirmation_count"] == 2 and before["unread_count"] == 4
    # 20 million at night, the last late meal, the fifth payment in a row, and an ordinary dinner on the third day
    # of the ledger: model v1.1.0 questions that one because it still knows little about this person.
    unread = api(page, "/risk-alerts?status=UNREAD&limit=100")["items"]
    assert sorted((item["amount_vnd"], item["risk_level"]) for item in unread) == [
        (60_000, "MEDIUM"), (139_000, "MEDIUM"), (465_000, "HIGH"), (20_000_000, "CRITICAL")]
    page.wait_for_timeout(800)
    page.screenshot(path=shots / f"1-dashboard-{width}.png")
    expect(page.get_by_role("tab" if width < 900 else "button", name=re.compile("4 cảnh báo chưa đọc"))).to_be_attached()

    button(page, "Xem chi tiết")
    expect(page.get_by_text(re.compile("Điểm rủi ro 70/100")).first).to_be_attached()
    expect(page.get_by_text(re.compile("trong khung giờ 00:00–05:00")).first).to_be_attached()
    page.wait_for_timeout(500)
    page.screenshot(path=shots / f"2-detail-{width}.png")
    assert api(page, "/risk-alerts/summary")["unread_count"] == 3

    button(page, "Không phải tôi")
    expect(page.get_by_text(re.compile("Sổ Mây không thể khóa tài khoản thay bạn")).first).to_be_attached()
    page.wait_for_timeout(500)
    page.screenshot(path=shots / f"3-protect-{width}.png")
    assert "hack" not in page.locator("body").aria_snapshot().lower()
    button(page, "Đã hiểu")
    expect(page.get_by_text(re.compile("Bạn đã báo không thực hiện giao dịch này")).first).to_be_attached()
    button(page, "Đóng")
    reported = api(page, "/risk-alerts?status=REPORTED_UNAUTHORIZED")["items"]
    assert [item["amount_vnd"] for item in reported] == [20_000_000]
    # The next waiting payment takes its place; the answered one is not asked again, also after a reload.
    expect(card(page, WAITING)).to_be_attached()
    page.reload()
    expect(card(page, WAITING)).to_be_attached()
    expect(card(page, CRITICAL)).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and page.errors == []
    page.context.close()


def test_list_keeps_bank_risks_and_spending_apart(browser, demo, shots):
    page = sign_in(browser, demo[0], 1360, 1000)
    press(page.get_by_role("button", name=re.compile("Phân tích")))
    press(page.get_by_role("tab", name="Cảnh báo", exact=True))
    expect(page.get_by_role("heading", name="Giao dịch ngân hàng cần kiểm tra")).to_be_attached()
    page.wait_for_timeout(800)
    page.screenshot(path=shots / "4-list-1360.png")
    asked = {item["transaction_id"] for item in api(page, "/risk-alerts?limit=100")["items"]}
    press(page.get_by_role("checkbox", name="Chi tiêu khác thói quen", exact=True))
    expect(page.get_by_role("heading", name="Cảnh báo bất thường")).to_be_attached()
    page.wait_for_timeout(500)
    page.screenshot(path=shots / "5-spending-1360.png")
    flagged = [item for item in api(page, "/anomalies")["items"] if item["is_anomaly"]]
    assert all((item["transaction_id"] in asked) == (item["risk_alert_id"] is not None) for item in flagged)
    assert page.errors == []
    page.context.close()


def test_new_payment_is_announced_once_while_the_app_is_open(browser, demo, shots):
    base, folder = demo
    page = sign_in(browser, base, 390, 844)
    for title in (CRITICAL, WAITING):  # answer what is already waiting
        expect(card(page, title)).to_be_attached()
        button(page, "Xem chi tiết")
        button(page, "Đúng là tôi")
        expect(page.get_by_text("Bạn đã xác nhận đây là giao dịch của mình.").first).to_be_attached()
        button(page, "Đóng")
    expect(page.get_by_role("button", name="Xem chi tiết")).to_have_count(0)
    assert api(page, "/risk-alerts/summary")["pending"] == []

    past = datetime.now(VN) - timedelta(minutes=1)
    pay(folder, urlsplit(base).port, 20_000_000, past.strftime("%H:%M"), 1, "CHUYEN TIEN RIENG TU")
    notice = card(page, "Có giao dịch ngân hàng cần bạn xác nhận")
    expect(notice).to_be_attached(timeout=40_000)
    page.screenshot(path=shots / "6-live-390.png")
    assert "RIENG TU" not in page.locator("body").aria_snapshot()
    expect(notice).to_have_count(0, timeout=20_000)
    page.wait_for_timeout(16_000)  # one more refresh must stay quiet
    expect(notice).to_have_count(0)
    assert len(api(page, "/risk-alerts/summary")["pending"]) == 1 and page.errors == []
    page.context.close()
