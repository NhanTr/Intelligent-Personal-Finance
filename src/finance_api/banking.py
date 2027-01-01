"""Durable SePay connection/inbox/job lifecycle; v2 alone writes bank transactions."""

import asyncio
from datetime import datetime, timedelta
import hashlib
import hmac
import json
import secrets
import threading
import time
import re
from uuid import uuid4

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from finance_ml.schema import VN_TZ

from .banking_models import WebhookEvent
from .models import TransactionCreate
from .sepay_client import BankingError, SecretStore, provider_uuid
from .wallets import classify, instant, stamp


# How often to look for new bank transactions. Each look reads the whole tracked period again, so it
# waits ten times as long as the last one took: quick for a short history, never slower than a minute.
MIN_SYNC_SECONDS, MAX_SYNC_SECONDS = 15, 60


class Banking:
    def __init__(self, db, client, key, now=None, public_url=None):
        self.db, self.client, self.secrets = db, client, SecretStore(key)
        self.now, self.public_url = now or instant, public_url
        self.lock = threading.RLock()
        self.scan_seconds = {}

    def _interval(self, cid):
        return timedelta(seconds=min(MAX_SYNC_SECONDS, max(MIN_SYNC_SECONDS, 10 * self.scan_seconds.get(cid, 0))))

    def _connection(self, conn, user_id):
        return conn.execute("SELECT * FROM sepay_connections WHERE user_id=?", (user_id,)).fetchone()

    def status(self, owner):
        with self.db.connect() as conn:
            row = self._connection(conn, owner.user_id)
            if row is None:
                return {"connection": None}
            accounts = conn.execute("""SELECT a.*,w.opening_at FROM bank_accounts a
                LEFT JOIN wallets w ON w.wallet_id=a.wallet_id WHERE a.connection_id=? AND a.available=1
                ORDER BY a.bank_code,a.account_number""",(row["connection_id"],)).fetchall()
            job=conn.execute("SELECT * FROM sync_jobs WHERE connection_id=?",(row["connection_id"],)).fetchone()
            selected=[a for a in accounts if a["wallet_id"]]
            eligible=[a for a in selected if a["opening_at"]]
            setup="disconnected" if row["status"]!='active' else "select_accounts" if not selected else "opening_balance" if len(eligible)<len(selected) else "ready"
            sync="disconnected" if row["status"] != "active" else "setup_required" if not eligible else "error" if row["last_error"] else "running" if job and job["running"] else "queued" if job and job["requested"]>job["completed"] else "succeeded" if row["last_sync_at"] else "idle"
            base = row["public_url"] or self.public_url
            return {"connection": {k: row[k] for k in ("connection_id", "status", "environment", "webhook_verified_at", "last_sync_at", "last_error")} | {
                "setup_status":setup,"sync_status":sync,
                "requested":job["requested"] if job else 0,"completed":job["completed"] if job else 0,
                "webhook_url": f"{base.rstrip('/')}/webhooks/sepay/{row['connection_id']}" if base else None,
                "accounts": [{"id": a["provider_id"], "name": a["name"], "bank_code": a["bank_code"],
                              "account_number": a["account_number"], "selected": a["wallet_id"] is not None,
                              "wallet_id": a["wallet_id"],"needs_opening_balance":a["wallet_id"] is not None and a["opening_at"] is None,
                              "provider_metadata":json.loads(a["metadata_json"]),
                              "last_attempt_at":a["last_attempt_at"],"last_success_at":a["last_success_at"],
                              "last_transaction_at":a["last_transaction_at"],"sync_error":a["sync_error"]} for a in accounts]}}

    def save(self, owner, token):
        # Serialize provider validation with refresh, disconnect and synchronization.
        with self.lock:
            return self._save(owner, token)

    def refresh_accounts(self, owner):
        with self.lock:
            with self.db.connect() as conn:
                self._check_environment(conn)
                row = self._connection(conn, owner.user_id)
                if row is None or row['status'] != 'active':
                    raise BankingError(409, 'SEPAY_NOT_CONNECTED', 'Kết nối SePay chưa hoạt động.')
                token = self.secrets.decrypt(row['token_cipher'])
            # Reuse atomic validation/upsert; existing wallets and webhook secret survive.
            return self._save(owner, token)

    def _save(self, owner, token):
        if owner.user.demo_context is not None:
            raise BankingError(409, "DEMO_ACCOUNT", "Dùng tài khoản cá nhân và database riêng để kết nối ngân hàng.")
        with self.db.connect() as conn:
            self._check_environment(conn)
        token_cipher = self.secrets.encrypt(token)
        accounts = self.client.accounts(token)
        validated = []
        for a in accounts:
            identity = provider_uuid(a.get("id"))
            number = a.get("account_number")
            code = a.get("bank_code") or a.get("bank_brand_name")
            if not isinstance(number, str) or not 1 <= len(number) <= 100 or not isinstance(code, str) or len(code) > 100:
                raise BankingError(502, "SEPAY_DATA_INVALID", "SePay trả tài khoản không hợp lệ.")
            validated.append((identity, code, number, str(a.get("account_name") or a.get("account_holder_name") or a.get("label") or code)[:100]))
        if not validated:
            raise BankingError(409, "NO_BANK_ACCOUNTS", "Chưa có tài khoản ngân hàng trong SePay. Kết nối ngân hàng trên SePay trước.")
        new_secret = None
        with self.lock, self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            # Do not combine personal and seeded/demo data in the same runtime.
            if conn.execute("SELECT 1 FROM users WHERE demo_dataset_id IS NOT NULL LIMIT 1").fetchone():
                raise BankingError(409, "DEMO_DATABASE", "Cần database riêng cho dữ liệu ngân hàng thật.")
            row = self._connection(conn, owner.user_id)
            cid = row["connection_id"] if row else uuid4().hex
            if row and row["environment"] != self.client.environment:
                raise BankingError(409, "ENVIRONMENT_CONFLICT", "Dùng database riêng cho sandbox và dữ liệu thật.")
            for aid, *_ in validated:
                existing = conn.execute("SELECT connection_id FROM bank_accounts WHERE environment=? AND provider_id=?", (self.client.environment, aid)).fetchone()
                if existing and existing[0] != cid:
                    raise BankingError(409, "ACCOUNT_ALREADY_CONNECTED", "Tài khoản ngân hàng đã thuộc kết nối khác.")
            if row and row["secret_cipher"]:
                secret_cipher = row["secret_cipher"]
                self.secrets.decrypt(secret_cipher)
            else:
                new_secret = secrets.token_urlsafe(32)
                secret_cipher = self.secrets.encrypt(new_secret)
            conn.execute("""INSERT INTO sepay_connections(connection_id,user_id,environment,token_cipher,secret_cipher,status,created_at,updated_at)
                VALUES (?,?,?,?,?,'active',?,?) ON CONFLICT(user_id) DO UPDATE SET
                token_cipher=excluded.token_cipher,secret_cipher=excluded.secret_cipher,status='active',last_error=NULL,updated_at=excluded.updated_at""",
                (cid, owner.user_id, self.client.environment, token_cipher, secret_cipher, stamp(self.now()), stamp(self.now())))
            if new_secret:
                conn.execute("UPDATE sepay_connections SET webhook_verified_at=NULL WHERE connection_id=?", (cid,))
            conn.execute("UPDATE bank_accounts SET available=0 WHERE connection_id=?", (cid,))
            for aid, code, number, name in validated:
                conn.execute("""INSERT INTO bank_accounts(connection_id,provider_id,environment,bank_code,account_number,name)
                    VALUES (?,?,?,?,?,?) ON CONFLICT(connection_id,provider_id) DO UPDATE SET
                    bank_code=excluded.bank_code,account_number=excluded.account_number,name=excluded.name,available=1""",
                    (cid, aid, self.client.environment, code, number, name))
            for data in accounts:
                metadata={k:data[k] for k in ("active","connection_type","last_transaction","va_only") if k in data}
                conn.execute("UPDATE bank_accounts SET metadata_json=? WHERE connection_id=? AND provider_id=?",
                             (json.dumps(metadata,ensure_ascii=False),cid,provider_uuid(data.get("id"))))
            conn.execute("UPDATE wallets SET active=1 WHERE wallet_id IN (SELECT wallet_id FROM bank_accounts WHERE connection_id=? AND available=1)", (cid,))
            conn.execute("UPDATE wallets SET active=0 WHERE wallet_id IN (SELECT wallet_id FROM bank_accounts WHERE connection_id=? AND available=0)", (cid,))
            self._enqueue(conn, cid)
        result = self.status(owner)
        if new_secret:
            result["webhook_secret"] = new_secret
        return result

    @staticmethod
    def _enqueue(conn, cid):
        conn.execute("""INSERT INTO sync_jobs(connection_id) VALUES (?) ON CONFLICT(connection_id)
            DO UPDATE SET requested=requested+1""", (cid,))

    def _check_environment(self, conn):
        if conn.execute("SELECT 1 FROM sepay_connections WHERE environment!=? LIMIT 1", (self.client.environment,)).fetchone():
            raise BankingError(409, "ENVIRONMENT_CONFLICT", "Môi trường SePay không khớp database. Dùng đúng cấu hình live/sandbox.")

    def select(self, owner, ids):
        with self.lock, self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = self._connection(conn, owner.user_id)
            if row is None or row["status"] != "active":
                raise BankingError(409, "SEPAY_NOT_CONNECTED", "Cần kết nối SePay trước.")
            accounts = list(conn.execute("SELECT * FROM bank_accounts WHERE connection_id=? AND available=1", (row["connection_id"],)))
            if not set(ids).issubset({a["provider_id"] for a in accounts}):
                raise BankingError(422, "INVALID_BANK_ACCOUNT", "Tài khoản không thuộc kết nối này.")
            for a in accounts:
                if a['provider_id'] in ids and a['wallet_id'] is None:
                    metadata = json.loads(a['metadata_json'])
                    if metadata.get('active') in (False, 0) or metadata.get('va_only') in (True, 1):
                        raise BankingError(409, 'BANK_ACCOUNT_NOT_READY',
                            'Tài khoản này chưa hỗ trợ theo dõi đầy đủ thu–chi. Kiểm tra kết nối tài khoản chính trên SePay.')
            # v1 selection is additive: historical wallets are never silently discarded.
            for a in accounts:
                if a["provider_id"] not in ids:
                    continue
                if a["wallet_id"] is None:
                    wid = "bank-" + uuid4().hex
                    conn.execute("""INSERT INTO wallets(wallet_id,user_id,name,kind,bank_code,account_number,created_at)
                        VALUES (?,?,?,'bank',?,?,?)""", (wid, owner.user_id, a["name"], a["bank_code"], a["account_number"], stamp(self.now())))
                    conn.execute("UPDATE bank_accounts SET wallet_id=? WHERE connection_id=? AND provider_id=?", (wid, row["connection_id"], a["provider_id"]))
            self._enqueue(conn, row["connection_id"])
        return self.status(owner)

    def queue(self, owner):
        with self.db.connect() as conn, conn:
            row = self._connection(conn, owner.user_id)
            if row is None or row["status"] != "active":
                raise BankingError(409, "SEPAY_NOT_CONNECTED", "Kết nối SePay chưa hoạt động.")
            eligible=conn.execute("""SELECT 1 FROM bank_accounts a JOIN wallets w ON a.wallet_id=w.wallet_id
                WHERE a.connection_id=? AND a.available=1 AND w.active=1 AND w.opening_at IS NOT NULL""",(row["connection_id"],)).fetchone()
            if not eligible:
                raise BankingError(409,"SETUP_REQUIRED","Chọn ngân hàng và xác nhận số dư trước khi đồng bộ.")
            self._enqueue(conn, row["connection_id"])
            requested=conn.execute("SELECT requested FROM sync_jobs WHERE connection_id=?",(row["connection_id"],)).fetchone()[0]
        return {"queued": True,"request_id":requested}

    def disconnect(self, owner):
        with self.lock, self.db.connect() as conn, conn:
            row = self._connection(conn, owner.user_id)
            if row:
                conn.execute("UPDATE sepay_connections SET status='disconnected',token_cipher=NULL,secret_cipher=NULL,updated_at=? WHERE user_id=?", (stamp(self.now()), owner.user_id))
                conn.execute("DELETE FROM sync_jobs WHERE connection_id=?", (row["connection_id"],))
                conn.execute("DELETE FROM webhook_inbox WHERE connection_id=?", (row["connection_id"],))
                conn.execute("UPDATE wallets SET active=0 WHERE wallet_id IN (SELECT wallet_id FROM bank_accounts WHERE connection_id=?)", (row["connection_id"],))

    def rotate(self, owner):
        secret = secrets.token_urlsafe(32)
        with self.db.connect() as conn, conn:
            count = conn.execute("UPDATE sepay_connections SET secret_cipher=?,webhook_verified_at=NULL,updated_at=? WHERE user_id=? AND status='active'",
                                 (self.secrets.encrypt(secret), stamp(self.now()), owner.user_id)).rowcount
            if not count:
                raise BankingError(409, "SEPAY_NOT_CONNECTED", "Kết nối SePay chưa hoạt động.")
        return {"webhook_secret": secret, "webhook_url": self.status(owner)["connection"]["webhook_url"]}

    def url(self, owner, url):
        with self.db.connect() as conn, conn:
            count = conn.execute("UPDATE sepay_connections SET public_url=?,webhook_verified_at=NULL WHERE user_id=?", (url, owner.user_id)).rowcount
            if not count:
                raise BankingError(404, "NOT_FOUND", "Chưa có kết nối SePay.")
        return self.status(owner)

    def receive(self, cid, raw, signature, timestamp):
        if not isinstance(signature, str) or re.fullmatch(r"sha256=[0-9a-f]{64}", signature) is None:
            raise BankingError(401, "INVALID_WEBHOOK", "Webhook không hợp lệ.")
        try:
            seconds = int(timestamp)
        except (ValueError, TypeError):
            raise BankingError(401, "INVALID_WEBHOOK", "Webhook không hợp lệ.") from None
        if abs(self.now().timestamp() - seconds) > 300:
            raise BankingError(401, "WEBHOOK_EXPIRED", "Webhook đã quá hạn xác thực.")
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM sepay_connections WHERE connection_id=? AND status='active'", (cid,)).fetchone()
            if row is None:
                raise BankingError(401, "INVALID_WEBHOOK", "Webhook không hợp lệ.")
            secret = self.secrets.decrypt(row["secret_cipher"])
            expected = "sha256=" + hmac.new(secret.encode(), str(timestamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
            if not signature or not hmac.compare_digest(expected, signature):
                raise BankingError(401, "INVALID_WEBHOOK", "Webhook không hợp lệ.")
            try:
                event = WebhookEvent.model_validate_json(raw)
                datetime.strptime(event.transactionDate, "%Y-%m-%d %H:%M:%S")
            except (ValidationError, ValueError):
                raise BankingError(422, "INVALID_WEBHOOK_DATA", "Nội dung webhook không hợp lệ.") from None
            account = conn.execute("""SELECT 1 FROM bank_accounts a JOIN wallets w ON a.wallet_id=w.wallet_id
                WHERE a.connection_id=? AND a.account_number=? AND a.available=1 AND w.active=1""", (cid, event.accountNumber)).fetchone()
            if account is None:
                raise BankingError(422, "UNKNOWN_BANK_ACCOUNT", "Webhook không thuộc tài khoản đã chọn.")
            inserted = conn.execute("INSERT OR IGNORE INTO webhook_inbox VALUES (?,?,?,?)", (cid, event.id, stamp(self.now()), self.secrets.encrypt(raw.decode()))).rowcount
            if inserted:
                self._enqueue(conn, cid)
            conn.execute("UPDATE sepay_connections SET webhook_verified_at=? WHERE connection_id=?", (stamp(self.now()), cid))
        return {"success": True}

    def sync(self, cid):
        # Serializes reconnect/disconnect against one complete scan, not webhook receipt.
        with self.lock:
            with self.db.connect() as conn:
                self._check_environment(conn)
                connection = conn.execute("SELECT * FROM sepay_connections WHERE connection_id=? AND status='active'", (cid,)).fetchone()
                job = conn.execute("SELECT * FROM sync_jobs WHERE connection_id=?", (cid,)).fetchone()
                accounts = conn.execute("""SELECT a.*,w.opening_at FROM bank_accounts a JOIN wallets w ON w.wallet_id=a.wallet_id
                    WHERE a.connection_id=? AND a.available=1 AND w.active=1 AND w.opening_at IS NOT NULL""", (cid,)).fetchall()
            if not connection or not job:
                return
            if not accounts:
                with self.db.connect() as conn,conn:
                    conn.execute("UPDATE sync_jobs SET completed=?,running=0 WHERE connection_id=?",(job["requested"],cid))
                return
            with self.db.connect() as conn,conn:
                conn.execute("UPDATE sync_jobs SET running=1 WHERE connection_id=?",(cid,))
                for account in accounts:
                    conn.execute("UPDATE bank_accounts SET last_attempt_at=? WHERE connection_id=? AND provider_id=?",(stamp(self.now()),cid,account["provider_id"]))
            token = self.secrets.decrypt(connection["token_cipher"])
            end = stamp(self.now())
            # All accounts complete before publishing writes/status, so no partial balances.
            records = []
            observed = {}
            for account in accounts:
                observed[account["wallet_id"]] = set()
                for data in self.client.transactions(token, account["provider_id"], account["opening_at"], end):
                    pid = provider_uuid(data.get("id"))
                    if provider_uuid(data.get("bank_account_id")) != account["provider_id"]:
                        raise BankingError(502, "SEPAY_DATA_INVALID", "Giao dịch SePay không đúng tài khoản.")
                    try:
                        direction = data["transfer_type"]
                        if direction not in ("in", "out"):
                            raise ValueError()
                        incoming, outgoing = data["amount_in"], data["amount_out"]
                        if type(incoming) is not int or type(outgoing) is not int or (direction == "in" and outgoing != 0) or (direction == "out" and incoming != 0):
                            raise ValueError()
                        amount = incoming if direction == "in" else outgoing
                        tx = TransactionCreate(transaction_id="sepay-" + pid, timestamp=data["transaction_date"],
                                               type="income" if direction == "in" else "expense", amount_vnd=amount,
                                               category="other", is_internal_transfer=False, note=None)
                        content = data.get("transaction_content", data.get("content", "")) or ""
                        if not isinstance(content, str):
                            raise ValueError()
                    except (KeyError, ValueError, TypeError):
                        raise BankingError(502, "SEPAY_DATA_INVALID", "SePay trả giao dịch không hợp lệ; chưa hoàn tất đồng bộ.") from None
                    # Remember every provider ID before applying local start boundaries.
                    observed[account["wallet_id"]].add(pid)
                    if account["opening_at"] < tx.timestamp <= end:
                        records.append((account, pid, tx, content[:2000], data.get("reference_number"), data.get("accumulated")))
                    else:
                        # A previously imported row moving out of the tracking interval
                        # must not retain its old balance effect without a warning.
                        with self.db.connect() as conn:
                            prior = conn.execute("SELECT 1 FROM transaction_details WHERE wallet_id=? AND provider_transaction_id=?", (account["wallet_id"], pid)).fetchone()
                        if prior:
                            raise BankingError(409, "SEPAY_TRANSACTION_CHANGED", "Giao dịch gốc SePay đã đổi mốc thời gian; cần đối soát.")
            # Batch the text inference before taking the SQLite write lock.
            from .classification import decide, owner_names, save_prediction, understand
            model_results = {}
            if self.db.classifier:
                with self.db.connect() as conn:
                    names = owner_names(conn,connection['user_id'])
                for kind in ('income','expense'):
                    batch = [(i, understand(item[3],kind,names).model_text) for i,item in enumerate(records) if item[2].type == kind]
                    try:
                        predicted = self.db.classifier.predict_many([text for _,text in batch],kind)
                        model_results.update({i:r for (i,_),r in zip(batch,predicted)})
                    except Exception:
                        pass  # Existing keyword rules remain available.
            with self.db.connect() as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                for account in accounts:
                    stored = conn.execute("""SELECT d.provider_transaction_id FROM transaction_details d JOIN transactions t
                        USING(user_id,transaction_id) WHERE d.wallet_id=? AND d.source='sepay' AND t.timestamp<=?""",
                        (account["wallet_id"], end))
                    if any(r[0] not in observed[account["wallet_id"]] for r in stored):
                        raise BankingError(409, "SEPAY_RECONCILIATION_REQUIRED", "Thiếu giao dịch đã đồng bộ trong kết quả SePay. Giữ dữ liệu cũ và cần đối soát.")
                for record_index, (account, pid, tx, content, reference, accumulated) in enumerate(records):
                    existing = conn.execute("""SELECT t.* FROM transactions t JOIN transaction_details d USING(user_id,transaction_id)
                        WHERE d.wallet_id=? AND d.provider_transaction_id=?""", (account["wallet_id"], pid)).fetchone()
                    if existing:
                        if any(existing[k] != getattr(tx, k) for k in ("timestamp", "type", "amount_vnd")):
                            raise BankingError(409, "SEPAY_TRANSACTION_CHANGED", "Giao dịch gốc SePay đã thay đổi; cần đối soát trước khi cập nhật.")
                        continue
                    decision = decide(conn,connection['user_id'],content,tx.type,model_results.get(record_index),
                                      names=owner_names(conn,connection['user_id']))
                    category, source, review, custom_id = (decision[k] for k in ('category','source','needs_review','custom_category_id'))
                    conn.execute("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", (connection["user_id"], tx.transaction_id, tx.timestamp, tx.type, tx.amount_vnd, category, int(category == "transfer"), None))
                    conn.execute("""INSERT INTO transaction_details(user_id,transaction_id,source,wallet_id,provider_transaction_id,
                        provider_content,provider_reference,provider_accumulated,classification_source,needs_review)
                        VALUES (?,?,'sepay',?,?,?,?,?,?,?)""", (connection["user_id"], tx.transaction_id, account["wallet_id"], pid,
                        content, reference if isinstance(reference, str) else None, accumulated if type(accumulated) is int else None, source, int(review)))
                    save_prediction(conn,connection['user_id'],tx.transaction_id,content,tx.type,decision)
                    if custom_id:
                        conn.execute('INSERT INTO transaction_categories VALUES (?,?,?)',
                                     (connection['user_id'], tx.transaction_id, custom_id))
                for account in accounts:
                    latest=conn.execute("""SELECT MAX(t.timestamp) FROM transactions t JOIN transaction_details d
                        USING(user_id,transaction_id) WHERE d.wallet_id=? AND d.source='sepay'""",(account["wallet_id"],)).fetchone()[0]
                    conn.execute("UPDATE bank_accounts SET last_success_at=?,last_transaction_at=?,sync_error=NULL WHERE connection_id=? AND provider_id=?",(end,latest,cid,account["provider_id"]))
                conn.execute("UPDATE sync_jobs SET completed=?,attempts=0,next_attempt=0,running=0 WHERE connection_id=?", (job["requested"], cid))
                conn.execute("UPDATE sepay_connections SET last_sync_at=?,last_error=NULL WHERE connection_id=?", (end, cid))

    def tick(self, startup=False):
        now = self.now()
        with self.db.connect() as conn, conn:
            if startup:
                conn.execute("UPDATE sync_jobs SET running=0")
            active = conn.execute("SELECT * FROM sepay_connections WHERE status='active'").fetchall()
            for c in active:
                if startup or not c["last_sync_at"] or datetime.fromisoformat(c["last_sync_at"]) < now - self._interval(c["connection_id"]):
                    pending = conn.execute("SELECT * FROM sync_jobs WHERE connection_id=?", (c["connection_id"],)).fetchone()
                    if not pending or pending["requested"] == pending["completed"]:
                        self._enqueue(conn, c["connection_id"])
            jobs = conn.execute("""SELECT j.* FROM sync_jobs j JOIN sepay_connections c USING(connection_id)
                WHERE j.requested>j.completed AND j.next_attempt<=? AND c.status='active'""", (now.timestamp(),)).fetchall()
        if startup:
            # Lines left waiting by an older version may be certain now.
            from .classification import settle_pending
            for c in active:
                settle_pending(self.db, c["user_id"])
        for job in jobs:
            started = time.monotonic()
            try:
                self.sync(job["connection_id"])
                self.scan_seconds[job["connection_id"]] = time.monotonic() - started
            except Exception as exc:
                error = exc if isinstance(exc, BankingError) else BankingError(503, "SEPAY_SYNC_FAILED", "Đồng bộ chưa hoàn tất; hệ thống sẽ thử lại.")
                delay = error.retry_after or min(300, 2 ** min(job["attempts"] + 1, 8))
                with self.db.connect() as conn, conn:
                    conn.execute("UPDATE sync_jobs SET attempts=attempts+1,next_attempt=?,running=0 WHERE connection_id=?", (self.now().timestamp() + delay, job["connection_id"]))
                    conn.execute("UPDATE bank_accounts SET sync_error=? WHERE connection_id=? AND wallet_id IS NOT NULL",(error.message,job["connection_id"]))
                    conn.execute("UPDATE sepay_connections SET last_error=? WHERE connection_id=?", (error.message, job["connection_id"]))

    async def run(self, stop):
        first = True
        while not stop.is_set():
            await run_in_threadpool(self.tick, first)
            first = False
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
