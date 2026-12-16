"""Real browser redirects/cookies; Google identity exchange is simulated only in test."""
from contextlib import contextmanager
import socket
import threading
import time
from urllib.parse import urlencode

from fastapi.staticfiles import StaticFiles
from playwright.sync_api import expect
import uvicorn

from finance_api.app import create_app
from finance_api.db import Database
from scripts.ci.run_flutter_acceptance import ROOT


@contextmanager
def google_server(tmp_path, monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    monkeypatch.setenv("FINANCE_APP_ORIGIN", base)
    monkeypatch.setenv("FINANCE_GOOGLE_CLIENT_ID", "browser-test")
    monkeypatch.setenv("FINANCE_GOOGLE_CLIENT_SECRET", "browser-test-secret")
    db = Database(tmp_path / "personal.sqlite3")
    db.initialize()
    app = create_app(db.path, start_worker=False)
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
    app.mount("/", StaticFiles(directory=os.environ.get("SOMAY_E2E_WEB_DIR", str(ROOT / "mobile/build/web")), html=True))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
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
            page.get_by_role("button", name="Đăng nhập với Google", exact=True).click(force=True)
            expect(page).to_have_url(base + "/?auth=ok")
            expect(page.get_by_text("Bắt đầu với ví của bạn", exact=True)).to_be_visible(timeout=15000)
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
