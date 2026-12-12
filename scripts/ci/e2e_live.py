"""Interactive local MB acceptance. Never records tokens, screenshots or banking bodies."""

from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import time

from cryptography.fernet import Fernet
import httpx

from finance_api.db import Database
from finance_api.security import hash_password
from scripts.ci.run_e2e import ROOT, clean_environment, write_json


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LocalProcess:
    def __init__(self, argv, env, log, ledger):
        self.argv, self.env, self.log, self.ledger = argv, env, log, ledger
        self.process = None

    def start(self, health=None):
        self.stream = self.log.open("ab")
        self.process = subprocess.Popen(self.argv, cwd=ROOT, env=self.env, stdout=self.stream,
                                        stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.ledger.append({"pid": self.process.pid, "command": self.argv, "state": "started"})
        if health:
            with httpx.Client(timeout=1, trust_env=False) as client:
                until = time.monotonic() + 40
                while time.monotonic() < until:
                    if self.process.poll() is not None:
                        raise RuntimeError("Local process exited")
                    try:
                        if client.get(health).status_code == 200:
                            return self
                    except httpx.HTTPError:
                        pass
                    time.sleep(.1)
            raise RuntimeError("Local process readiness timeout")
        return self

    def stop(self):
        if self.process is None:
            return
        process = self.process
        if process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, timeout=20)
            else:
                process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        self.stream.close()
        self.ledger.append({"pid": process.pid, "state": "stopped", "exit_code": process.returncode})
        self.process = None


def required_input(prompt, expected=None):
    value = input(prompt).strip()
    if value.lower() in ("pause", "dung", "dừng"):
        raise EOFError()
    if not value:
        raise ValueError("A value is required")
    if expected and value.lower() not in expected:
        raise ValueError("The observation was not confirmed")
    return value


def wait_until(check, timeout=600):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        value = check()
        if value:
            return value
        time.sleep(1)
    raise TimeoutError("Live observation deadline reached")


def match_transactions(rows, marker, amount, direction, wallet):
    """Identify the planned bank movement independently of webhook numeric IDs."""
    return [row for row in rows if row["wallet_id"] == wallet and row["source"] == "sepay"
            and row["amount_vnd"] == amount and row["type"] == direction
            and marker.casefold() in (row["provider_content"] or "").casefold()]


def run_live(directory, web, report, *, interactive=True):
    if not interactive or not sys.stdin.isatty():
        report["message"] = "Tự động đã đạt. MB thật chờ anh chạy --mode full --resume trong terminal tương tác."
        return "pending"
    from playwright.sync_api import expect, sync_playwright
    private = directory / "live-private"
    private.mkdir(exist_ok=True)
    key_path, db_path = private / "key.secret", private / "personal.sqlite3"
    state_path = private / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"checks": []}
    if not key_path.exists():
        key_path.write_bytes(Fernet.generate_key())
    db = Database(db_path)
    if not db_path.exists():
        db.initialize()
    with db.connect() as connection:
        user_exists = connection.execute("SELECT 1 FROM users WHERE user_id='e2e-live'").fetchone()
    if not user_exists:
        password = getpass.getpass("Tạo mật khẩu user E2E live (12–256 ký tự): ")
        if not 12 <= len(password) <= 256 or password != getpass.getpass("Nhập lại mật khẩu: "):
            raise ValueError("Password validation failed")
        with db.connect() as connection, connection:
            connection.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                               ("e2e-live", hash_password(password), datetime.now(timezone.utc).isoformat()))
        del password
    db.validate()
    tunnel_exe = shutil.which("cloudflared")
    if not tunnel_exe:
        report["message"] = "Cần cài cloudflared để nghiệm thu webhook MB thật."
        return "pending"
    api_port, gateway_port = available_port(), available_port()
    api_base, gateway_base = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{gateway_port}"
    env = clean_environment()
    env.update(FINANCE_SEPAY_KEY=key_path.read_text().strip(), FINANCE_SEPAY_ENV="live")
    ledger = []
    server = LocalProcess([sys.executable, "-m", "finance_api", "--db-path", str(db_path),
                           "serve", "--port", str(api_port), "--web-dir", str(web)], env, private / "api.log", ledger)
    gateway = LocalProcess([sys.executable, "-m", "finance_api", "--db-path", str(db_path),
                            "serve-webhooks", "--port", str(gateway_port)], env, private / "gateway.log", ledger)
    tunnel = LocalProcess([tunnel_exe, "tunnel", "--url", gateway_base], env, private / "tunnel.log", ledger)
    browser = None
    try:
        server.start(api_base + "/health")
        gateway.start()
        (private / "tunnel.log").write_bytes(b"")
        tunnel.start()

        def tunnel_url():
            if tunnel.process.poll() is not None:
                raise RuntimeError("Tunnel exited")
            found = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", (private / "tunnel.log").read_text(errors="ignore"))
            return found[-1] if found else None

        public = wait_until(tunnel_url, 60)
        print("MB thật: đăng nhập e2e-live trong trình duyệt, nhập token trực tiếp ở Ví & NH.", flush=True)
        print("Tunnel gateway:", public, flush=True)
        print("Chọn đúng một MB, tạo ví tiền mặt và xác nhận mốc số dư ngân hàng hiện tại.", flush=True)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=False)
            context = browser.new_context(viewport={"width": 1360, "height": 900}, locale="vi-VN",
                                          timezone_id="Asia/Ho_Chi_Minh")
            page = context.new_page()
            page.goto(api_base)
            required_input("Đăng nhập, cấu hình MB/số dư, nhập tunnel và webhook HMAC tại SePay. Gõ ready khi xong (pause để dừng): ", {"ready"})
            # A separate hidden local login is used only for read-only verification.
            password = getpass.getpass("Mật khẩu e2e-live để đối soát cục bộ (không ghi log): ")
            with httpx.Client(base_url=api_base, timeout=20, trust_env=False) as client:
                reply = client.post("/auth/login", json={"user_id": "e2e-live", "password": password})
                del password
                if reply.status_code != 200:
                    raise ValueError("Local authentication failed")
                client.headers["Authorization"] = "Bearer " + reply.json()["access_token"]
                connection = client.get("/integrations/sepay").json()["connection"]
                selected = [a for a in connection["accounts"] if a["selected"]]
                if len(selected) != 1 or "mb" not in selected[0]["bank_code"].lower() or connection["environment"] != "live":
                    raise ValueError("Select exactly one live MB account")
                bank = selected[0]
                connection_id = connection["connection_id"]
                if connection["webhook_url"] != public + "/webhooks/sepay/" + connection_id:
                    raise ValueError("Application webhook URL does not match current tunnel")
                for route in ("/auth/login", "/transactions", "/openapi.json", "/"):
                    if httpx.get(public + route, timeout=20).status_code != 404:
                        raise AssertionError("Gateway exposes a private route")
                state["checks"] = ["live_mb_connected", "gateway_private_routes_blocked"]
                if state.get("account_id") not in (None, bank["id"]):
                    raise ValueError("Resume must use the original MB account")
                state["account_id"] = bank["id"]
                wallets = client.get("/wallets").json()["items"]
                wallet = next(w for w in wallets if w["wallet_id"] == bank["wallet_id"])
                if wallet["opening_balance_vnd"] is None:
                    raise ValueError("Confirm the real MB opening balance before transfers")
                # Persist planned references before asking for any real transfer.
                state.setdefault("incoming_marker", "E2EIN" + secrets.token_hex(4).upper())
                state.setdefault("outgoing_marker", "E2EOUT" + secrets.token_hex(4).upper())
                write_json(state_path, state)

                def rows():
                    with db.connect() as conn:
                        return [dict(r) for r in conn.execute("SELECT t.*,d.wallet_id,d.source,d.provider_content,"
                            "d.provider_transaction_id FROM transactions t JOIN transaction_details d USING(user_id,transaction_id) "
                            "WHERE t.user_id='e2e-live' AND d.source='sepay'")]

                def observe(direction):
                    key = "incoming" if direction == "income" else "outgoing"
                    if key + "_amount" not in state:
                        state[key + "_amount"] = int(required_input(f"Số tiền {key} dự kiến (VND, ví dụ 10000): "))
                        if state[key + "_amount"] <= 0:
                            raise ValueError("Amount must be positive")
                        write_json(state_path, state)
                    marker, amount = state[key + "_marker"], state[key + "_amount"]
                    existing = match_transactions(rows(), marker, amount, direction, bank["wallet_id"])
                    if not existing:
                        print(f"Anh tự chuyển {amount} VND {'VÀO MB' if direction == 'income' else 'RA khỏi MB'}, nội dung: {marker}", flush=True)
                        required_input("Gõ done sau khi app ngân hàng xác nhận thành công; không chuyển lại nếu giao dịch đã thực hiện: ", {"done"})
                    if direction == "expense":
                        server.start(api_base + "/health")
                    found = wait_until(lambda: match_transactions(rows(), marker, amount, direction, bank["wallet_id"]), 600)
                    if len(found) != 1:
                        raise AssertionError("Duplicate planned movement")
                    result = found[0]
                    required_input("Đối chiếu trên MB và SePay: đúng số tiền/chiều/nội dung/thời điểm? Gõ matched: ", {"matched"})
                    return result

                incoming = observe("income")
                server.stop()
                print("Backend đã dừng; gateway vẫn nhận webhook. Tiếp theo kiểm tra lấy bù tiền ra.", flush=True)
                outgoing = observe("expense")
                state["restart_catchup_observed"] = True
                write_json(state_path, state)
                wait_until(lambda: client.get("/balances").json()["complete"], 600)
                # Match real encrypted provider events, rather than merely checking a timestamp.
                key = Fernet(key_path.read_bytes())

                def real_webhooks_present():
                    with db.connect() as conn:
                        inbox = conn.execute("SELECT * FROM webhook_inbox WHERE connection_id=?", (connection_id,)).fetchall()
                    verified = [json.loads(key.decrypt(event["body_cipher"].encode())) for event in inbox]
                    return all(any(e["accountNumber"] == bank["account_number"] and e["transferType"] == kind
                                   and e["transferAmount"] == movement["amount_vnd"]
                                   and state[marker].casefold() in str(e.get("content", "")).casefold()
                                   for e in verified)
                               for movement, kind, marker in ((incoming, "in", "incoming_marker"),
                                                              (outgoing, "out", "outgoing_marker")))

                wait_until(real_webhooks_present, 600)
                before = {row["provider_transaction_id"] for row in rows()}
                client.post("/integrations/sepay/sync")
                wait_until(lambda: client.get("/balances").json()["complete"], 600)
                if len(before) != len(rows()) or before != {r["provider_transaction_id"] for r in rows()}:
                    raise AssertionError("Resync changed bank row identities")
                required_input("Trong UI mở giao dịch tiền ra, chọn Sửa, để nguyên hộp thoại. Gõ ready: ", {"ready"})
                amount_field = page.get_by_label('Số tiền (VND)', exact=True)
                amount_field.click(force=True)
                expect(amount_field).to_have_js_property('readOnly', True)
                amount_before = amount_field.input_value()
                page.keyboard.press('Control+A')
                page.keyboard.insert_text('1')
                expect(amount_field).to_have_value(amount_before)
                expect(page.get_by_role('button', name='Chọn ngày và giờ', exact=True)).to_be_disabled()
                page.get_by_role('button', name='Thời điểm nâng cao', exact=True).click(force=True)
                time_field = page.get_by_label('Thời điểm (ISO-8601)', exact=True)
                time_field.click(force=True)
                expect(time_field).to_have_js_property('readOnly', True)
                from scripts.ci.run_flutter_acceptance import fill
                fill(page, 'Ghi chú', 'E2E-live-note')
                with page.expect_response(lambda r: r.request.method == 'PATCH' and r.url == api_base+'/transactions/'+outgoing['transaction_id']) as saved:
                    page.get_by_role('button',name='Lưu',exact=True).click(force=True)
                if saved.value.status != 200:
                    raise AssertionError('Live UI note update failed')
                with db.connect() as conn:
                    if conn.execute("SELECT note FROM transactions WHERE user_id='e2e-live' AND transaction_id=?",
                                    (outgoing["transaction_id"],)).fetchone()[0] != "E2E-live-note":
                        raise AssertionError("Bank note UI edit was not saved")
                client.post("/integrations/sepay/sync")
                wait_until(lambda: client.get("/balances").json()["complete"], 600)
                current = next(r for r in rows() if r["transaction_id"] == outgoing["transaction_id"])
                if current["note"] != "E2E-live-note" or current["amount_vnd"] != outgoing["amount_vnd"]:
                    raise AssertionError("Bank facts or note changed after resync")
                actual = int(required_input("Số dư MB hiện tại trên app ngân hàng, gồm mọi phí (VND): "))
                calculated = next(w for w in client.get("/wallets").json()["items"] if w["wallet_id"] == bank["wallet_id"])["balance_vnd"]
                if actual != calculated:
                    raise AssertionError("Calculated balance does not match MB")
                same_owner = required_input("Tài khoản đối ứng cùng chủ với MB? Gõ yes hoặc no: ", {"yes", "no"}).lower() == "yes"
                if same_owner:
                    required_input("Trong UI đánh dấu hai giao dịch test là Chuyển nội bộ, chỉ phía MB. Gõ done: ", {"done"})
                    state["checks"].append("single_side_internal_transfer")
                    if not all(r["is_internal_transfer"] for r in rows() if r["transaction_id"] in (incoming["transaction_id"], outgoing["transaction_id"])):
                        raise AssertionError("One-sided internal transfer was not saved")
                state["checks"] += ["real_incoming", "real_outgoing", "signed_provider_webhooks", "bank_fact_locks_ui",
                                    "background_sync", "restart_catchup", "resync_no_duplicates",
                                    "bank_note_persisted", "real_mb_balance_matched"]
                state["finished_at"] = datetime.now(timezone.utc).isoformat()
                write_json(state_path, state)
                report["live"] = {"status": "passed", "checks": state["checks"],
                                  "provider": "live MB/SePay", "finished_at": state["finished_at"],
                                  "account_alias": hashlib.sha256(bank["id"].encode()).hexdigest()[:12],
                                  "two_bank_pairing": "automated_simulation_only"}
                write_json(directory / "live-summary.json", report["live"])
                client.post("/auth/logout")
            context.close()
            browser.close()
            browser = None
        return "passed"
    finally:
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        for process in (server, gateway, tunnel):
            process.stop()
        write_json(private / "processes.json", ledger)
