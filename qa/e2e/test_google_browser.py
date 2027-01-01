"""Real browser redirects/cookies; Google identity exchange is simulated only in test."""
from contextlib import contextmanager
import socket
import threading
import time
from urllib.parse import urlencode

from playwright.sync_api import expect
import uvicorn

from finance_api.app import create_app
from finance_api.flutter_web import mount_flutter
from finance_api.db import Database
from scripts.ci.run_flutter_acceptance import ROOT, press


@contextmanager
def google_server(tmp_path, monkeypatch, bank_provider=None):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    monkeypatch.setenv("FINANCE_APP_ORIGIN", base)
    monkeypatch.setenv("FINANCE_GOOGLE_CLIENT_ID", "browser-test")
    monkeypatch.setenv("FINANCE_GOOGLE_CLIENT_SECRET", "browser-test-secret")
    db = Database(tmp_path / "personal.sqlite3")
    db.initialize()
    app = create_app(db.path, start_worker=bank_provider is not None, sepay_client=bank_provider)
    class Provider:
        subject = "browser-a"
        def authorize(self, state, nonce, verifier):
            self.nonce, self.verifier = nonce, verifier
            return base + "/auth/google/callback?" + urlencode({"state": state, "code": self.subject})
        def exchange(self, code, nonce, verifier):
            assert (nonce, verifier) == (self.nonce, self.verifier)
            return {"sub": code, "email": code + "@example.com", "email_verified": True, "name": "Browser User"}
    provider = Provider()
    app.state.google_provider = provider
    import os
    mount_flutter(app, os.environ.get("SOMAY_E2E_WEB_DIR", str(ROOT / "mobile/build/web")))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, timeout_graceful_shutdown=3))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline
            time.sleep(.05)
        yield base, provider
    finally:
        server.should_exit = True
        thread.join(20)
        sock.close()
        assert not thread.is_alive()


def test_google_browser_redirect_restore_and_isolation(browser, tmp_path, monkeypatch):
    with google_server(tmp_path, monkeypatch) as (base, provider):
        context = browser.new_context()
        other = browser.new_context()
        try:
            page = context.new_page()
            page.goto(base)
            press(page.get_by_role("button", name="Đăng nhập với Google", exact=True))
            expect(page).to_have_url(base + "/?auth=ok")
            expect(page.get_by_text("Bắt đầu với Sổ Mây", exact=True)).to_be_visible(timeout=15000)
            session = context.request.get(base + "/auth/session").json()
            uid = session["user"]["user_id"]
            headers = {"Origin": base, "X-CSRF-Token": session["csrf_token"]}
            assert context.request.put(base + "/onboarding", data={"tracking_mode": "cash", "dismissed": True}, headers=headers).ok
            assert context.request.post(base + "/wallets", data={"name": "Only A"}, headers=headers).ok
            page.reload()
            assert context.request.get(base + "/auth/session").json()["user"]["user_id"] == uid
            assert context.request.get(base + "/onboarding").json()["dismissed"]
            provider.subject = "browser-b"
            other.request.get(base + "/auth/google/start")
            assert other.request.get(base + "/auth/session").json()["user"]["user_id"] != uid
            assert other.request.get(base + "/wallets").json()["items"] == []
            assert context.request.post(base + "/auth/logout", headers=headers).status == 204
            assert context.request.get(base + "/auth/session").status == 401
        finally:
            context.close()
            other.close()


def test_glass_onboarding_cash_skip_resume(browser, tmp_path, monkeypatch):
    from scripts.ci.run_flutter_acceptance import fill
    with google_server(tmp_path, monkeypatch) as (base, provider):
        context = browser.new_context(viewport={"width":1360,"height":900})
        try:
            page = context.new_page()
            page.goto(base)
            press(page.get_by_role('button',name='Đăng nhập với Google',exact=True))
            expect(page.get_by_text('Bắt đầu với Sổ Mây',exact=True)).to_be_visible()
            press(page.get_by_role('button',name='Thiết lập sau',exact=True))
            expect(page.get_by_text('Tổng quan tài chính',exact=True)).to_be_visible()
            data=context.request.get(base+'/onboarding').json()
            assert data['dismissed'] and data['tracking_mode'] is None
            page.reload()
            expect(page.get_by_text('Tổng quan tài chính',exact=True)).to_be_visible()
            press(page.get_by_role('button',name='Thiết lập ví',exact=True))
            press(page.get_by_role('button',name='Dùng ví tiền mặt',exact=True))
            press(page.get_by_role('button',name='Tạo ví tiền mặt',exact=True))
            expect(page.get_by_role('button',name='Tiếp tục',exact=True)).to_be_enabled()
            press(page.get_by_role('button',name='Tiếp tục',exact=True))
            expect(page.get_by_text('Số dư ban đầu',exact=True)).to_be_visible()
            press(page.get_by_role('button',name='Xác nhận số dư',exact=True))
            fill(page,'Số dư (VND)','1000000')
            press(page.get_by_role('button',name='Xác nhận',exact=True))
            expect(page.get_by_role('button',name='Tiếp tục',exact=True)).to_be_enabled()
            press(page.get_by_role('button',name='Tiếp tục',exact=True))
            expect(page.get_by_role('button',name='Vào Tổng quan',exact=True)).to_be_enabled()
            press(page.get_by_role('button',name='Vào Tổng quan',exact=True))
            assert context.request.get(base+'/onboarding').json()['complete']
            assert len(context.request.get(base+'/wallets').json()['items']) == 1
            for width in (390,768,1360,1920):
                page.set_viewport_size({'width':width,'height':900})
                press(page.get_by_role('tab' if width < 900 else 'button',name='Ví',exact=True))
                expect(page.get_by_text('Ví & ngân hàng',exact=True)).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                output = ROOT/'.cache/glass-visual'
                output.mkdir(parents=True,exist_ok=True)
                page.screenshot(path=output/f'wallet-{width}.png')
            press(page.get_by_role('button',name='Cài đặt',exact=True))
            expect(page.get_by_text('Cảnh báo và khoản định kỳ', exact=True)).to_have_count(0)
            press(page.get_by_role('button', name='Hệ thống đã học gì?', exact=True))
            expect(page.get_by_text('Cảnh báo và khoản định kỳ', exact=True)).to_be_attached()
            press(page.get_by_role('button', name='Đóng', exact=True))
            expect(page.get_by_text('Hỏi Sổ Mây', exact=True)).to_have_count(0)
            press(page.get_by_role('switch',name='Giảm hiệu ứng',exact=False))
            page.reload()
            assert context.request.get(base+'/auth/session').ok
        finally:
            context.close()
