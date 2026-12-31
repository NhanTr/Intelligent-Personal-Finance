"""Exercise the live runner against real HTTP/SQLite/Flutter with a simulated provider."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import re
from pathlib import Path
import socket
import threading
import time
from types import SimpleNamespace
from uuid import UUID

from fastapi.staticfiles import StaticFiles
import httpx
from playwright.sync_api import expect
import uvicorn

from finance_api.app import create_app
from finance_api.sepay_client import SePayClient
from finance_api.webhook_gateway import create_gateway
from qa.e2e.test_banking_runtime import Provider, ACCOUNT, PASSWORD, TOKEN, eventually
from scripts.ci import e2e_live
from scripts.ci.run_flutter_acceptance import fill


def test_live_runner_observes_outage_and_preserves_edits(tmp_path, monkeypatch, browser):
    web = Path(os.environ.get("SOMAY_E2E_WEB_DIR", Path(__file__).resolve().parents[2] / "mobile/build/web"))
    assert (web / "index.html").exists(), "Build Flutter web before the live runner rehearsal"
    provider, processes, browsers = Provider(), [], []
    public = "https://rehearsal.trycloudflare.com"
    actual_get = httpx.get
    attempt = {"number": 1}

    class LocalService:
        def __init__(self, argv, env, log, ledger):
            self.argv, self.env, self.log, self.ledger = argv, env, log, ledger
            self.process = None
            processes.append(self)

        def start(self, health=None):
            assert self.process is None
            self.process = SimpleNamespace(poll=lambda: None)
            self.ledger.append({"state": "started", "command": self.argv})
            if self.argv[0] == "rehearsal-cloudflared":
                self.log.write_text(public)
                return
            db = Path(self.argv[self.argv.index("--db-path") + 1])
            monkeypatch.setenv("FINANCE_CLASSIFIER_ENABLED", self.env["FINANCE_CLASSIFIER_ENABLED"])
            if "serve-webhooks" in self.argv:
                monkeypatch.setenv("FINANCE_SEPAY_KEY", self.env["FINANCE_SEPAY_KEY"])
                app = create_gateway(db)
            else:
                app = create_app(db, sepay_key=self.env["FINANCE_SEPAY_KEY"],
                                 sepay_client=SePayClient(transport=httpx.MockTransport(provider)))
                app.mount("/", StaticFiles(directory=web, html=True))
            port = int(self.argv[self.argv.index("--port") + 1])
            self.base = f"http://127.0.0.1:{port}"
            if hasattr(app.state, "settings"):
                from dataclasses import replace
                app.state.settings=replace(app.state.settings,app_origin=self.base)
            self.sock = socket.socket()
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(("127.0.0.1", port))
            self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
            self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)
            self.thread.start()
            eventually(lambda: self.server.started)

        def stop(self):
            if self.process is None:
                return
            if hasattr(self, "server"):
                self.server.should_exit = True
                self.thread.join(20)
                self.sock.close()
                assert not self.thread.is_alive()
            self.ledger.append({"state": "stopped"})
            self.process = None

    class BrowserRuntime:
        def __enter__(self):
            def launch(**kwargs):
                launched = browser.browser_type.launch(headless=True)
                browsers.append(launched)
                return launched
            return SimpleNamespace(chromium=SimpleNamespace(launch=launch))

        def __exit__(self, *args):
            return False

    def public_get(url, **kwargs):
        if url.startswith(public):
            url = processes[-2].base + url[len(public):]
        return actual_get(url, **kwargs)

    def answer(prompt, expected=None):
        print("Rehearsal step:", prompt, flush=True)
        api, gateway = processes[-3:-1]
        page = browsers[-1].contexts[0].pages[0]
        if prompt.startswith("Đăng nhập, cấu hình"):
            with httpx.Client(base_url=api.base, trust_env=False) as client:
                session = client.post("/auth/login", json={"user_id": "e2e-live", "password": PASSWORD}).json()
                client.headers["Authorization"] = "Bearer " + session["access_token"]
                if attempt["number"] == 1:
                    client.post("/wallets", json={"name": "Tiền mặt"}).raise_for_status()
                    connected = client.put("/integrations/sepay", json={"api_token": TOKEN}).json()
                    answer.cid = connected["connection"]["connection_id"]
                    answer.secret = connected["webhook_secret"]
                    client.post("/integrations/sepay/accounts", json={"account_ids": [ACCOUNT]}).raise_for_status()
                    for wallet in client.get("/wallets").json()["items"]:
                        client.put("/wallets/"+wallet["wallet_id"]+"/opening-balance", json={"amount_vnd": 1000000,
                            "as_of": (datetime.now(timezone.utc)-timedelta(days=1)).isoformat()}).raise_for_status()
                client.post("/integrations/sepay/webhook-url", json={"url": public}).raise_for_status()
            page.get_by_role("button", name="Dùng tài khoản hiện có", exact=True).click(force=True)
            fill(page, "Tên đăng nhập", "e2e-live")
            fill(page, "Mật khẩu", PASSWORD)
            with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/auth/web/login")) as login:
                page.get_by_role("button", name="Vào không gian tài chính", exact=True).click(force=True)
            assert login.value.status == 200
            expect(page.get_by_text(re.compile(r"^e2e-live(?:\s|$)")).first).to_be_attached(timeout=20000)
            return "ready"
        if prompt.startswith("Số tiền "):
            assert attempt["number"] == 1, "Resume must not replan transferred amounts"
            return "10000"
        if prompt.startswith("Xác nhận tài khoản đối ứng"):
            return "different-owner"
        if prompt.startswith("Gõ done sau khi ngân hàng"):
            assert attempt["number"] == 1, "Resume must not ask for an executed transfer"
            state = json.loads((tmp_path / "live-private/state.json").read_text(encoding="utf-8"))
            name = "outgoing" if "outgoing" in state["movements"] else "incoming"
            movement = state["movements"][name]
            if name == "outgoing":
                assert api.process is None, "Outgoing transfer must happen while the worker is stopped"
            direction = "in" if name == "incoming" else "out"
            provider.rows.append({"id": str(UUID(int=len(provider.rows)+100)), "bank_account_id": ACCOUNT,
                "transfer_type": direction, "amount_in": 10000 if direction == "in" else 0,
                "amount_out": 10000 if direction == "out" else 0,
                "transaction_date": datetime.now(timezone.utc).isoformat(),
                "transaction_content": movement["content"], "reference_number": None, "accumulated": 0})
            body = json.dumps({"id": len(provider.rows), "gateway": "MBBank", "accountNumber": "111",
                "transactionDate": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "transferType": direction, "transferAmount": 10000, "content": movement["content"]}).encode()
            ts = str(int(time.time()))
            signature = "sha256=" + hmac.new(answer.secret.encode(), ts.encode()+b"."+body, hashlib.sha256).hexdigest()
            httpx.post(gateway.base+"/webhooks/sepay/"+answer.cid, content=body,
                       headers={"X-SePay-Signature": signature, "X-SePay-Timestamp": ts}).raise_for_status()
            return "done"
        if prompt.startswith("Trong UI mở đúng"):
            assert attempt["number"] == 1, "Resume must verify completed edits, not rewrite them"
            page.get_by_text("Thu chi", exact=True).first.click(force=True)
            page.get_by_role("button", name="Thao tác với Ăn uống", exact=True).click(force=True)
            page.get_by_role("menuitem", name="Sửa", exact=True).click(force=True)
            return "ready"
        if prompt.startswith("Số dư MB hiện tại"):
            if attempt["number"] == 1:
                raise EOFError("Pause after persistent note/category edit")
            return "1000000"
        if prompt.startswith("Đối chiếu"):
            return "matched"
        raise AssertionError("Unexpected interactive step: " + prompt)

    monkeypatch.setattr(e2e_live, "LocalProcess", LocalService)
    monkeypatch.setattr(e2e_live.shutil, "which", lambda _: "rehearsal-cloudflared")
    monkeypatch.setattr(e2e_live.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(e2e_live.getpass, "getpass", lambda _: PASSWORD)
    monkeypatch.setattr(e2e_live, "required_input", answer)
    monkeypatch.setattr(e2e_live.httpx, "get", public_get)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", BrowserRuntime)
    report = {}
    import pytest
    with pytest.raises(EOFError):
        e2e_live.run_live(tmp_path, web, report)
    first = e2e_live.LiveState(tmp_path / "live-private")
    assert first.data["edit_completed"]
    original_ids = [m["transaction_id"] for m in first.data["movements"].values()]
    attempt["number"] = 2
    assert e2e_live.run_live(tmp_path, web, report) == "passed"
    resumed = e2e_live.LiveState(tmp_path / "live-private")
    assert [m["transaction_id"] for m in resumed.data["movements"].values()] == original_ids
    assert report["live"]["counterparty"] == "different_owner"
    assert "restart_catchup" in report["live"]["checks"]
    assert all(p.process is None for p in processes)
    assert all(method == "GET" for method, *_ in provider.observed)
