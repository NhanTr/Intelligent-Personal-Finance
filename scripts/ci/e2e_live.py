"""Interactive MB acceptance; private banking evidence stays under live-private."""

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
import subprocess
import sys
import time

from cryptography.fernet import Fernet
import httpx

from finance_api.db import Database
from finance_api.security import hash_password
from scripts.ci.run_e2e import ROOT, clean_environment, write_json


def now():
    return datetime.now(timezone.utc).isoformat()


def clear_live_result(directory, report):
    report.pop("live", None)
    report.pop("message", None)
    (directory / "live-summary.json").unlink(missing_ok=True)


class LiveState:
    """Persist instructions before displaying them; never infer an offline test from a row."""

    def __init__(self, private):
        self.path = private / "state.json"
        self.key_path = private / "key.secret"
        self.db_path = private / "personal.sqlite3"
        existing = self.path.exists() or self.db_path.exists()
        if existing and not self.key_path.exists():
            raise ValueError("Existing live database/state is missing its original key")
        if not self.key_path.exists():
            self.key_path.write_bytes(Fernet.generate_key())
        self.key = self.key_path.read_bytes().strip()
        cipher = Fernet(self.key)
        fingerprint = hashlib.sha256(self.key).hexdigest()
        self.data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {
            "schema_version": 2, "key_sha256": fingerprint, "movements": {}, "checks": [],
        }
        if self.data.get("schema_version") != 2:
            raise ValueError("Legacy live state cannot prove transfer recovery; retain it and use a new run")
        if self.data.get("key_sha256") != fingerprint:
            raise ValueError("Live encryption key does not match the saved state")
        if self.db_path.exists():
            with Database(self.db_path).connect() as conn:
                for row in conn.execute("SELECT token_cipher,secret_cipher FROM sepay_connections"):
                    for encrypted in row:
                        if encrypted:
                            cipher.decrypt(encrypted.encode())

    def save(self):
        temporary = self.path.with_suffix(".tmp")
        write_json(temporary, self.data)
        temporary.replace(self.path)

    def movement(self, name):
        return self.data["movements"][name]

    def plan(self, name, amount):
        if not 1 <= amount <= 9_007_199_254_740_991:
            raise ValueError("Invalid transfer amount")
        movements = self.data["movements"]
        if name in movements and movements[name]["amount"] != amount:
            raise ValueError("Resume cannot change the planned amount")
        if name not in movements:
            marker = ("E2EIN" if name == "incoming" else "E2EOUT") + secrets.token_hex(4).upper()
            movements[name] = {"marker": marker, "amount": amount, "phase": "planned",
                               "content": marker if name == "incoming" else "CAFE " + marker}
            self.save()
        return movements[name]

    def instruct(self, name):
        movement = self.movement(name)
        if movement["phase"] != "planned":
            raise ValueError("Transfer instructions have already been issued")
        movement.update(phase="instructed", instructed_at=now())
        self.save()

    def confirm(self, name):
        self.movement(name).update(phase="confirmed", confirmed_at=now())
        self.save()

    def freeze_baseline(self, snapshot):
        if "baseline" in self.data and self.data["baseline"] != snapshot:
            raise AssertionError("Wallet/checkpoint baseline changed during live acceptance")
        self.data["baseline"] = snapshot
        self.save()

    def observe(self, name, row):
        movement = self.movement(name)
        if name == "outgoing" and self.data.get("restart", {}).get("transaction_id") not in (None, row["transaction_id"]):
            raise AssertionError("Restart proof refers to a different transaction")
        if "snapshot" in movement:
            assert_preserved([movement["snapshot"]], [row])
        else:
            assert_classification(row, "other" if name == "incoming" else "food")
            movement["initial_classification"] = row["category"]
            movement["snapshot"] = row
        movement.update(phase="observed", transaction_id=row["transaction_id"])
        self.save()

    def preserve_bank_rows(self, rows):
        if "bank_rows" in self.data:
            assert_preserved(self.data["bank_rows"], rows)
        self.data["bank_rows"] = rows
        self.save()

    def complete_edit(self, row, rows):
        expected = self.data["edit_intent"]
        assert_preserved([expected], [row])
        originals = [r for r in self.data["bank_rows"] if r["transaction_id"] != row["transaction_id"]]
        assert_preserved([*originals, expected], rows)
        self.movement("outgoing")["snapshot"] = row
        self.data.update(edit_completed=True, bank_rows=rows)
        self.data.pop("edit_intent")
        self.save()

    def begin_outage(self, at):
        self.data["restart"] = {"stopped_at": at, "row_absent_when_stopped": True}
        self.save()

    def record_offline_event(self, event_id, received_at, *, row_exists):
        proof = self.data["restart"]
        if row_exists or datetime.fromisoformat(received_at) <= datetime.fromisoformat(proof["stopped_at"]):
            raise AssertionError("Offline webhook does not prove restart catchup")
        proof.update(event_id=event_id, received_at=received_at, row_absent_before_restart=True)
        self.save()

    def begin_restart(self, at):
        proof = self.data["restart"]
        if "event_id" not in proof or datetime.fromisoformat(at) <= datetime.fromisoformat(proof["received_at"]):
            raise AssertionError("Missing offline webhook before restart")
        proof["restarted_at"] = at
        self.save()

    def complete_restart(self, transaction_id):
        proof = self.data.get("restart", {})
        if not all(proof.get(k) for k in ("row_absent_when_stopped", "row_absent_before_restart",
                                         "received_at", "restarted_at")):
            raise AssertionError("Missing restart observation; an existing transaction is insufficient")
        proof.update(transaction_id=transaction_id, observed_at=now())
        self.save()


def assert_preserved(before, after):
    fields = ("transaction_id", "provider_transaction_id", "wallet_id", "source", "timestamp", "type",
              "amount_vnd", "provider_content", "category", "is_internal_transfer", "note",
              "classification_source", "needs_review")
    for original in before:
        matches = [row for row in after if row["provider_transaction_id"] == original["provider_transaction_id"]]
        if len(matches) != 1 or any(matches[0][field] != original[field] for field in fields):
            raise AssertionError("Resync changed or duplicated an existing bank transaction")


def assert_classification(row, expected):
    source = "default" if expected == "other" else "rule"
    if (row["category"] != expected or row["classification_source"] != source
            or bool(row["needs_review"]) != (expected == "other") or row["is_internal_transfer"]):
        raise AssertionError("Live classification does not match the planned content")


def is_mb(code):
    return re.sub(r"[^a-z0-9]", "", code.casefold()) in {"mb", "mbbank", "mbb", "mbbankvn"}


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LocalProcess:
    def __init__(self, argv, env, log, ledger):
        self.argv, self.env, self.log, self.ledger = argv, env, log, ledger
        self.process = None

    def start(self, health=None):
        if self.process is not None and self.process.poll() is None:
            raise RuntimeError("Local process is already running")
        self.stream = self.log.open("ab")
        self.process = subprocess.Popen(self.argv, cwd=ROOT, env=self.env, stdout=self.stream,
                                        stderr=subprocess.STDOUT,
                                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.ledger.append({"pid": self.process.pid, "command": self.argv, "state": "started", "at": now()})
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
        self.ledger.append({"pid": process.pid, "state": "stopped", "exit_code": process.returncode, "at": now()})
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
    clear_live_result(directory, report)
    if not interactive or not sys.stdin.isatty():
        report["message"] = "Tự động đã đạt. MB thật chờ anh chạy --mode full --resume trong terminal tương tác."
        return "pending"
    tunnel_exe = shutil.which("cloudflared")
    if not tunnel_exe:
        report["message"] = "Cần cài cloudflared để nghiệm thu webhook MB thật."
        return "pending"
    from playwright.sync_api import expect, sync_playwright
    private = directory / "live-private"
    private.mkdir(exist_ok=True)
    live = LiveState(private)
    live.save()
    state, db = live.data, Database(live.db_path)
    if not live.db_path.exists():
        db.initialize()
    db.validate()
    with db.connect() as connection:
        user_exists = connection.execute("SELECT 1 FROM users WHERE user_id='e2e-live'").fetchone()
    if not user_exists:
        password = getpass.getpass("Tạo mật khẩu user E2E live (12–256 ký tự): ")
        if not 12 <= len(password) <= 256 or password != getpass.getpass("Nhập lại mật khẩu: "):
            raise ValueError("Password validation failed")
        with db.connect() as connection, connection:
            connection.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                               ("e2e-live", hash_password(password), now()))
        del password
    api_port, gateway_port = available_port(), available_port()
    api_base, gateway_base = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{gateway_port}"
    env = clean_environment()
    # This live acceptance scenario asserts the deterministic keyword fallback.
    # SVM decisions and review are covered by test_svm_classification separately.
    env.update(FINANCE_SEPAY_KEY=live.key.decode(), FINANCE_SEPAY_ENV="live", FINANCE_APP_ORIGIN=api_base,
               FINANCE_CLASSIFIER_ENABLED="0")
    ledger_path = private / "processes.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else []
    server = LocalProcess([sys.executable, "-m", "finance_api", "--db-path", str(live.db_path),
                           "serve", "--port", str(api_port), "--web-dir", str(web)], env, private / "api.log", ledger)
    gateway = LocalProcess([sys.executable, "-m", "finance_api", "--db-path", str(live.db_path),
                            "serve-webhooks", "--port", str(gateway_port)], env, private / "gateway.log", ledger)
    tunnel = LocalProcess([tunnel_exe, "tunnel", "--url", gateway_base], env, private / "tunnel.log", ledger)
    browser = None
    cipher = Fernet(live.key)

    def rows():
        with db.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT t.*,d.wallet_id,d.source,d.provider_content,"
                "d.provider_transaction_id,d.classification_source,d.needs_review FROM transactions t "
                "JOIN transaction_details d USING(user_id,transaction_id) "
                "WHERE t.user_id='e2e-live' AND d.source='sepay'")]

    def matches(name):
        movement = live.movement(name)
        return match_transactions(rows(), movement["marker"], movement["amount"],
                                  "income" if name == "incoming" else "expense", state["wallet_id"])

    def event(name):
        movement = live.movement(name)
        with db.connect() as conn:
            inbox = conn.execute("SELECT * FROM webhook_inbox WHERE connection_id=?", (state["connection_id"],)).fetchall()
        found = []
        for item in inbox:
            body = json.loads(cipher.decrypt(item["body_cipher"].encode()))
            if (body.get("accountNumber") == state["account_number"]
                    and body.get("transferType") == ("in" if name == "incoming" else "out")
                    and body.get("transferAmount") == movement["amount"]
                    and movement["marker"].casefold() in str(body.get("content", "")).casefold()):
                found.append(dict(item))
        return found[-1] if found else None

    def pending(message):
        report["message"] = message
        return "pending"

    try:
        gateway.start()
        def gateway_ready():
            if gateway.process.poll() is not None:
                raise RuntimeError("Gateway exited")
            try:
                return httpx.get(gateway_base + "/", timeout=2, trust_env=False).status_code == 404
            except httpx.HTTPError:
                return False
        wait_until(gateway_ready, 40)
        (private / "tunnel.log").write_bytes(b"")
        tunnel.start()

        def tunnel_url():
            if tunnel.process.poll() is not None:
                raise RuntimeError("Tunnel exited")
            found = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", (private / "tunnel.log").read_text(errors="ignore"))
            return found[-1] if found else None

        public = wait_until(tunnel_url, 60)
        print("Tunnel gateway:", public, flush=True)
        # Recover an interrupted outage before starting the worker, which could consume its evidence.
        outgoing = state["movements"].get("outgoing")
        proof = state.get("restart", {})
        if outgoing and outgoing["phase"] != "planned" and "observed_at" not in proof:
            if "restarted_at" in proof:
                if not proof.get("event_id"):
                    return pending("Thiếu bằng chứng webhook khi backend dừng. Không chuyển lại khoản tiền ra.")
            elif matches("outgoing"):
                return pending("Khoản tiền ra đã có trước khi quan sát restart; chưa đủ bằng chứng lấy bù. Không chuyển lại.")
            else:
                print("Đang phục hồi khoản tiền ra đã được hướng dẫn; không chuyển lại.", flush=True)
                print("Cập nhật callback webhook tại SePay (giữ nguyên khóa):", public + "/webhooks/sepay/" + state["connection_id"], flush=True)
                if outgoing["phase"] == "instructed":
                    answer = required_input("Kiểm tra app MB: gõ done nếu đã chuyển; not-sent nếu chắc chắn chưa chuyển; pause để dừng: ", {"done", "not-sent"})
                    if answer.lower() == "not-sent":
                        outgoing.update(phase="planned", recovery_not_sent_at=now())
                        state.pop("restart", None)
                        live.save()
                    else:
                        live.confirm("outgoing")
                if outgoing["phase"] != "planned":
                    received = wait_until(lambda: event("outgoing"))
                    live.record_offline_event(received["event_id"], received["received_at"], row_exists=bool(matches("outgoing")))
                    live.begin_restart(now())
        server.start(api_base + "/health")
        if state.get("restart", {}).get("restarted_at") and not state["restart"].get("observed_at"):
            found = wait_until(lambda: matches("outgoing"))
            if len(found) != 1:
                raise AssertionError("Duplicate planned movement")
            live.complete_restart(found[0]["transaction_id"])
        print("MB thật: đăng nhập e2e-live, nhập token trực tiếp ở Ví.", flush=True)
        print("Chọn một MB; tạo ví tiền mặt, xác nhận số dư cả hai ví. Giữ nguyên mốc khi resume.", flush=True)
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch(headless=False)
            context = browser.new_context(viewport={"width": 1360, "height": 900}, locale="vi-VN",
                                          timezone_id="Asia/Ho_Chi_Minh")
            page = context.new_page()
            page.goto(api_base)
            required_input("Đăng nhập, cấu hình MB/số dư, nhập tunnel và webhook HMAC tại SePay. Gõ ready khi xong (pause để dừng): ", {"ready"})
            password = getpass.getpass("Mật khẩu e2e-live để đối soát cục bộ (không ghi log): ")
            with httpx.Client(base_url=api_base, timeout=20, trust_env=False) as client:
                reply = client.post("/auth/login", json={"user_id": "e2e-live", "password": password})
                del password
                reply.raise_for_status()
                client.headers["Authorization"] = "Bearer " + reply.json()["access_token"]

                def get(path):
                    reply = client.get(path)
                    reply.raise_for_status()
                    return reply.json()

                def synchronized():
                    value = get("/balances")
                    return value if value["complete"] else None

                connection = get("/integrations/sepay")["connection"]
                selected = [a for a in connection["accounts"] if a["selected"]]
                if len(selected) != 1 or not is_mb(selected[0]["bank_code"]) or connection["environment"] != "live":
                    raise ValueError("Select exactly one live MB account")
                bank = selected[0]
                connection_id = connection["connection_id"]
                if connection["webhook_url"] != public + "/webhooks/sepay/" + connection_id:
                    raise ValueError("Application webhook URL does not match current tunnel")
                for route in ("/auth/login", "/transactions", "/openapi.json", "/"):
                    if httpx.get(public + route, timeout=20, trust_env=False).status_code != 404:
                        raise AssertionError("Gateway exposes a private route")
                state["checks"] = ["live_mb_connected", "gateway_private_routes_blocked"]
                if state.get("account_id") not in (None, bank["id"]) or state.get("connection_id") not in (None, connection_id):
                    raise ValueError("Resume must use the original MB connection/account")
                state.update(account_id=bank["id"], wallet_id=bank["wallet_id"], account_number=bank["account_number"], connection_id=connection_id)

                def baseline():
                    wallets = get("/wallets")["items"]
                    if len(wallets) != 2 or sum(w["kind"] == "cash" for w in wallets) != 1:
                        raise ValueError("Use exactly one cash wallet and one MB wallet")
                    if any(w["opening_balance_vnd"] is None for w in wallets):
                        raise ValueError("Confirm both opening balances before transfers")
                    return {"wallets": [{k: w[k] for k in ("wallet_id", "kind", "opening_at", "opening_balance_vnd")}
                                        for w in sorted(wallets, key=lambda w: w["wallet_id"])],
                            "checkpoints": {w["wallet_id"]: get("/wallets/" + w["wallet_id"] + "/checkpoints")["items"] for w in wallets}}

                live.freeze_baseline(baseline())
                wait_until(synchronized)
                with db.connect() as conn:
                    cash_rows = [dict(r) for r in conn.execute("SELECT t.* FROM transactions t JOIN transaction_details d USING(user_id,transaction_id) WHERE t.user_id='e2e-live' AND d.source='cash' ORDER BY t.transaction_id")]
                state.setdefault("cash_rows", cash_rows)
                if state["cash_rows"] != cash_rows:
                    raise AssertionError("Cash transactions changed during bank acceptance")
                if state.get('edit_intent') and not state.get('edit_completed'):
                    planned_edit = state['edit_intent']
                    current = next((r for r in rows() if r['transaction_id'] == planned_edit['transaction_id']), None)
                    if current is not None and all(current[k] == planned_edit[k] for k in planned_edit):
                        live.complete_edit(current, rows())
                live.preserve_bank_rows(rows())

                def observe(name):
                    if name not in state["movements"]:
                        amount = int(required_input(f"Số tiền {name} dự kiến (VND, đề xuất 10000): "))
                        live.plan(name, amount)
                    movement = live.movement(name)
                    existing = matches(name)
                    if movement["phase"] == "instructed" and not existing:
                        answer = required_input(f"Khoản {name} đã được hướng dẫn trước đó. Kiểm tra ngân hàng: done nếu đã chuyển, not-sent nếu chưa chuyển: ", {"done", "not-sent"})
                        if answer.lower() == "done":
                            live.confirm(name)
                        else:
                            movement.update(phase="planned", recovery_not_sent_at=now())
                            live.save()
                    if not existing and movement["phase"] == "planned":
                        required_input(f"Xác nhận tài khoản đối ứng khoản {name} khác chủ MB. Gõ different-owner: ", {"different-owner"})
                        movement["counterparty"] = "different_owner"
                        live.instruct(name)
                        print(f"Anh tự chuyển {movement['amount']} VND {'VÀO MB' if name == 'incoming' else 'RA khỏi MB'}, nội dung: {movement['content']}", flush=True)
                        required_input("Gõ done sau khi ngân hàng xác nhận thành công; không chuyển lại khi chờ đồng bộ: ", {"done"})
                        live.confirm(name)
                    if name == "outgoing" and not state.get("restart", {}).get("observed_at"):
                        if server.process is not None:
                            return None
                        received = wait_until(lambda: event(name))
                        live.record_offline_event(received["event_id"], received["received_at"], row_exists=bool(matches(name)))
                        live.begin_restart(now())
                        server.start(api_base + "/health")
                    found = wait_until(lambda: matches(name))
                    if len(found) != 1:
                        raise AssertionError("Duplicate planned movement")
                    result = found[0]
                    if name == "outgoing" and not state.get("restart", {}).get("observed_at"):
                        live.complete_restart(result["transaction_id"])
                    live.observe(name, result)
                    received = wait_until(lambda: event(name))
                    movement["webhook_event_id"] = received["event_id"]
                    live.save()
                    required_input("Đối chiếu MB và SePay: đúng số tiền/chiều/nội dung/thời điểm? Gõ matched: ", {"matched"})
                    return result

                incoming = observe("incoming")
                outgoing_plan = state["movements"].get("outgoing")
                if not state.get("restart", {}).get("observed_at"):
                    if outgoing_plan and matches("outgoing"):
                        return pending("Khoản tiền ra đã tồn tại nhưng thiếu bằng chứng restart; không chuyển lại.")
                    server.stop()
                    live.begin_outage(now())
                    print("Backend đã dừng; gateway vẫn nhận webhook. Tiếp theo kiểm tra lấy bù tiền ra.", flush=True)
                outgoing = observe("outgoing")
                if outgoing is None:
                    return pending("Chưa quan sát đủ lượt lấy bù tiền ra.")
                wait_until(synchronized)
                live.preserve_bank_rows(rows())
                before = rows()

                def resync():
                    with db.connect() as conn:
                        previous = conn.execute("SELECT requested FROM sync_jobs WHERE connection_id=?", (connection_id,)).fetchone()[0]
                    response = client.post("/integrations/sepay/sync")
                    response.raise_for_status()
                    with db.connect() as conn:
                        requested = conn.execute("SELECT requested FROM sync_jobs WHERE connection_id=?", (connection_id,)).fetchone()[0]
                    if requested <= previous:
                        raise AssertionError("Resync was not queued")
                    def completed():
                        with db.connect() as conn:
                            job = conn.execute("SELECT completed FROM sync_jobs WHERE connection_id=?", (connection_id,)).fetchone()
                        return job[0] >= requested
                    wait_until(completed)
                    wait_until(synchronized)

                resync()
                assert_preserved(before, rows())
                live.preserve_bank_rows(rows())
                if not state.get('edit_completed'):
                    required_input("Trong UI mở đúng giao dịch tiền ra vừa test, chọn Sửa, để nguyên hộp thoại. Gõ ready: ", {"ready"})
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
                    time_before = time_field.input_value()
                    page.keyboard.press('Control+A')
                    page.keyboard.insert_text('2000-01-01T00:00:00+07:00')
                    expect(time_field).to_have_value(time_before)
                    from scripts.ci.run_flutter_acceptance import fill
                    page.get_by_role('button', name=re.compile('^Danh mục')).last.click(force=True)
                    page.get_by_role('menuitem', name='Mua sắm', exact=True).click(force=True)
                    fill(page, 'Ghi chú', 'E2E-live-note')
                    expected_edit = {**outgoing, 'category': 'shopping', 'note': 'E2E-live-note',
                                     'classification_source': 'manual', 'needs_review': 0}
                    state['edit_intent'] = expected_edit
                    live.save()
                    with page.expect_response(lambda r: r.request.method == 'PATCH' and r.url == api_base+'/transactions/'+outgoing['transaction_id']) as saved:
                        page.get_by_role('button', name='Lưu', exact=True).click(force=True)
                    if saved.value.status != 200:
                        raise AssertionError('Live UI note update failed')
                    edited = next(r for r in rows() if r['transaction_id'] == outgoing['transaction_id'])
                    if edited['note'] != 'E2E-live-note' or edited['category'] != 'shopping' or edited['is_internal_transfer']:
                        raise AssertionError('Live UI classification/note was not saved')
                    live.complete_edit(edited, rows())
                before_edit_resync = rows()
                resync()
                assert_preserved(before_edit_resync, rows())
                live.preserve_bank_rows(rows())
                live.freeze_baseline(baseline())
                with db.connect() as conn:
                    current_cash = [dict(r) for r in conn.execute("SELECT t.* FROM transactions t JOIN transaction_details d USING(user_id,transaction_id) WHERE t.user_id='e2e-live' AND d.source='cash' ORDER BY t.transaction_id")]
                if current_cash != state['cash_rows']:
                    raise AssertionError('Bank movements created or changed cash transactions')
                actual = int(required_input("Số dư MB hiện tại trên app ngân hàng, gồm mọi phí (VND): "))
                value = wait_until(synchronized)
                calculated = next(w for w in value['items'] if w['wallet_id'] == bank['wallet_id'])['balance_vnd']
                if actual != calculated or value['total_vnd'] != value['cash_vnd'] + value['bank_vnd']:
                    raise AssertionError('Calculated balance does not match MB or total')
                for viewport in ({'width': 1360, 'height': 900}, {'width': 390, 'height': 844}):
                    page.set_viewport_size(viewport)
                    if viewport['width'] < 600:
                        page.get_by_role('tab', name='Ví', exact=True).click(force=True)
                    else:
                        page.get_by_text('Ví', exact=True).first.click(force=True)
                    expect(page.get_by_role('button', name='Tải lại số dư', exact=True)).to_be_attached()
                    if not page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'):
                        raise AssertionError('Horizontal overflow in live banking UI')
                    required_input(f"Đối chiếu UI {viewport['width']}px: số dư tiền mặt/MB/tổng đúng, hiển thị đủ? Gõ matched: ", {'matched'})
                if not all(live.movement(name).get('counterparty') == 'different_owner' for name in ('incoming', 'outgoing')):
                    raise AssertionError('Counterparty ownership has not been confirmed for both movements')
                if any(r['is_internal_transfer'] for r in (matches('incoming')[0], matches('outgoing')[0])):
                    raise AssertionError('Different-owner test movements must remain ordinary income/expense')
                state['checks'] += ['real_incoming', 'real_outgoing', 'signed_provider_webhooks', 'bank_fact_locks_ui',
                                    'background_sync', 'restart_catchup', 'resync_no_duplicates',
                                    'automatic_classification', 'manual_classification_persisted', 'bank_note_persisted',
                                    'real_mb_balance_matched', 'checkpoint_unchanged', 'cash_unchanged',
                                    'desktop_mobile_ui', 'ordinary_income_expense']
                state['finished_at'] = now()
                live.save()
                report['live'] = {'status': 'passed', 'checks': state['checks'], 'provider': 'live MB/SePay',
                                  'finished_at': state['finished_at'], 'counterparty': 'different_owner',
                                  'account_alias': hashlib.sha256(bank['id'].encode()).hexdigest()[:12],
                                  'viewports': [1360, 390], 'horizontal_overflow': False,
                                  'two_bank_pairing': 'automated_simulation_only'}
                write_json(directory / 'live-summary.json', report['live'])
                client.post('/auth/logout').raise_for_status()
            context.close()
            browser.close()
            browser = None
        return 'passed'
    except TimeoutError:
        return pending('Chờ MB/SePay quá 10 phút. Giữ nguyên khoản đã chuyển; resume để tiếp tục đối soát.')
    finally:
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        for process in (server, gateway, tunnel):
            process.stop()
        write_json(ledger_path, ledger)
