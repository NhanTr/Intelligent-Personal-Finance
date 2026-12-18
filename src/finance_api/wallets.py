"""Wallet balances, explicit checkpoints, categorization and internal transfers."""

from datetime import datetime, timedelta, timezone
import json
import unicodedata
from uuid import uuid4

from finance_ml.schema import VN_TZ

from .models import canonical_timestamp
from .sepay_client import BankingError


def instant():
    return datetime.now(timezone.utc)


def stamp(value=None):
    return (value or instant()).astimezone(VN_TZ).isoformat(timespec="microseconds")


def normalize(value):
    return " ".join("".join(c for c in unicodedata.normalize("NFD", value.lower().replace("đ", "d"))
                            if unicodedata.category(c) != "Mn").split())


def cash_wallet(conn, user_id):
    row = conn.execute("SELECT * FROM wallets WHERE user_id=? AND kind='cash'", (user_id,)).fetchone()
    if row is None:
        identity = "cash-" + uuid4().hex
        conn.execute("INSERT INTO wallets(wallet_id,user_id,name,kind,created_at) VALUES (?,?,?,'cash',?)",
                     (identity, user_id, "Tiền mặt", stamp()))
        return identity
    return row["wallet_id"]


def audit(conn, user_id, transaction_id, before, after):
    conn.execute("INSERT INTO transaction_audit(user_id,transaction_id,before_json,after_json,created_at) VALUES (?,?,?,?,?)",
                 (user_id, transaction_id, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False), stamp()))


DEFAULT_RULES = {
    "food": ("an uong", "cafe", "coffee", "tra sua", "nha hang", "quan an"),
    "transport": ("grab", "be bike", "xang", "gui xe", "taxi"),
    "housing": ("tien nha", "thue nha"), "utilities": ("tien dien", "tien nuoc", "internet"),
    "health": ("benh vien", "nha thuoc", "kham benh"), "education": ("hoc phi", "khoa hoc"),
    "shopping": ("shopee", "lazada", "mua sam"), "entertainment": ("netflix", "xem phim"),
    "salary": ("luong", "salary"), "bonus": ("tien thuong", "bonus"),
}


def classify_with_custom(conn, user_id, content, kind):
    text = normalize(content)
    rules = conn.execute("""SELECT r.* FROM category_rules r LEFT JOIN custom_categories c
        ON c.user_id=r.user_id AND c.category_id=r.custom_category_id
        WHERE r.user_id=? AND (r.type IS NULL OR r.type=?)
        AND (r.custom_category_id IS NULL OR (c.archived=0 AND c.type=?))""", (user_id, kind, kind))
    categories = {(r['category'], r['custom_category_id']) for r in rules if r['keyword'] in text}
    if categories:
        if len(categories) == 1:
            category, custom_id = next(iter(categories))
            return category, 'rule', False, custom_id
        return 'other', 'default', True, None
    categories = {category for category, words in DEFAULT_RULES.items()
                  if (kind == "income") == (category in ("salary", "bonus")) and any(word in text for word in words)}
    return (next(iter(categories)), "rule", False, None) if len(categories) == 1 else ("other", "default", True, None)


def classify(conn, user_id, content, kind):
    return classify_with_custom(conn, user_id, content, kind)[:3]


class OwnedWallets:
    def __init__(self, db, owner, now=None):
        self.db, self.owner, self.now = db, owner, now or instant

    def create_cash(self, name):
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            wid = cash_wallet(conn, self.owner.user_id)
            conn.execute("UPDATE wallets SET name=? WHERE wallet_id=?", (name, wid))
        return next(w for w in self.list() if w["wallet_id"] == wid)

    def list(self):
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN")
            rows = conn.execute("SELECT * FROM wallets WHERE user_id=? ORDER BY kind,created_at", (self.owner.user_id,)).fetchall()
            result = []
            for row in rows:
                wallet = dict(row)
                wallet["active"] = bool(wallet["active"])
                balance, as_of, status = None, None, "unknown"
                checkpoint = conn.execute("SELECT * FROM balance_checkpoints WHERE wallet_id=? ORDER BY as_of DESC,created_at DESC LIMIT 1",
                                          (row["wallet_id"],)).fetchone()
                if checkpoint:
                    movement = conn.execute("""SELECT t.type,t.amount_vnd FROM transactions t JOIN transaction_details d
                        USING(user_id,transaction_id) WHERE t.user_id=? AND d.wallet_id=? AND t.timestamp>? AND t.timestamp<=?""",
                        (self.owner.user_id, row["wallet_id"], checkpoint["as_of"], stamp(self.now())))
                    balance = checkpoint["amount_vnd"] + sum(r["amount_vnd"] * (1 if r["type"] == "income" else -1) for r in movement)
                    as_of, status = stamp(self.now()), "calculated"
                    if row["kind"] == "bank":
                        connection = conn.execute("""SELECT c.* FROM bank_accounts a JOIN sepay_connections c USING(connection_id)
                            WHERE a.wallet_id=?""", (row["wallet_id"],)).fetchone()
                        as_of = connection["last_sync_at"] if connection else None
                        job = conn.execute("SELECT j.* FROM sync_jobs j JOIN bank_accounts a USING(connection_id) WHERE a.wallet_id=?",
                                           (row["wallet_id"],)).fetchone()
                        if not connection or not as_of or connection["status"] != "active" or connection["last_error"] or not row["active"] or (
                            self.now() - datetime.fromisoformat(as_of) > timedelta(seconds=120)) or (job and job["requested"] > job["completed"]):
                            status = "stale"
                wallet.update(balance_vnd=balance, balance_status=status, as_of=as_of)
                result.append(wallet)
            return result

    def balances(self):
        items = self.list()
        cash = [w for w in items if w["kind"] == "cash"]
        banks = [w for w in items if w["kind"] == "bank"]
        def total(wallets):
            return sum(w["balance_vnd"] for w in wallets) if all(w["balance_vnd"] is not None for w in wallets) else None
        complete = bool(items) and all(w["balance_status"] == "calculated" for w in items)
        cash_total = total(cash) if cash else None
        bank_total = total(banks)
        return {"items": items, "cash_vnd": cash_total, "bank_vnd": bank_total,
                "total_vnd": total(items) if items and all(w["balance_vnd"] is not None for w in items) else None,
                "complete": complete}

    def opening(self, wallet_id, payload):
        if datetime.fromisoformat(payload.as_of) > self.now():
            raise BankingError(422, "INVALID_BALANCE_DATE", "Mốc số dư không được ở tương lai.")
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM wallets WHERE user_id=? AND wallet_id=?", (self.owner.user_id, wallet_id)).fetchone()
            if row is None:
                raise BankingError(404, "NOT_FOUND", "Không tìm thấy ví.")
            if row["opening_at"] is not None and payload.as_of < row["opening_at"]:
                raise BankingError(422, "INVALID_BALANCE_DATE", "Mốc điều chỉnh không được trước mốc bắt đầu theo dõi.")
            if row["opening_at"] is None:
                conn.execute("UPDATE wallets SET opening_balance_vnd=?,opening_at=? WHERE wallet_id=?", (payload.amount_vnd, payload.as_of, wallet_id))
            conn.execute("INSERT INTO balance_checkpoints VALUES (?,?,?,?,?,?)",
                         (uuid4().hex, wallet_id, payload.amount_vnd, payload.as_of, payload.reason, stamp(self.now())))
            conn.execute("""UPDATE sync_jobs SET requested=requested+1 WHERE connection_id IN
                (SELECT connection_id FROM bank_accounts WHERE wallet_id=?)""", (wallet_id,))
        return next(w for w in self.list() if w["wallet_id"] == wallet_id)

    def suggestions(self):
        with self.db.connect() as conn:
            rows = conn.execute("""SELECT t.*,d.wallet_id,d.transfer_id,w.name FROM transactions t
                JOIN transaction_details d USING(user_id,transaction_id) JOIN wallets w ON w.wallet_id=d.wallet_id
                WHERE t.user_id=? AND d.source='sepay' AND d.transfer_id IS NULL AND t.category!='transfer'
                ORDER BY t.timestamp DESC LIMIT 1000""", (self.owner.user_id,)).fetchall()
        result = []
        for out in rows:
            if out["type"] != "expense":
                continue
            for inc in rows:
                if inc["type"] == "income" and inc["wallet_id"] != out["wallet_id"] and inc["amount_vnd"] == out["amount_vnd"] and abs(
                    datetime.fromisoformat(inc["timestamp"]) - datetime.fromisoformat(out["timestamp"])) <= timedelta(days=1):
                    result.append({"outgoing_id": out["transaction_id"], "incoming_id": inc["transaction_id"],
                                   "amount_vnd": out["amount_vnd"], "outgoing_wallet": out["name"], "incoming_wallet": inc["name"]})
                    if len(result) >= 100:
                        return result
        return result

    def link(self, payload):
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            records = [conn.execute("""SELECT t.*,d.source,d.wallet_id,d.transfer_id FROM transactions t
                JOIN transaction_details d USING(user_id,transaction_id) WHERE user_id=? AND transaction_id=?""",
                (self.owner.user_id, tid)).fetchone() for tid in (payload.outgoing_id, payload.incoming_id)]
            if any(r is None for r in records):
                raise BankingError(404, "NOT_FOUND", "Không tìm thấy giao dịch.")
            out, inc = records
            if out["transfer_id"] and out["transfer_id"] == inc["transfer_id"]:
                return {"transfer_id": out["transfer_id"]}
            if out["type"] != "expense" or inc["type"] != "income" or out["amount_vnd"] != inc["amount_vnd"] or (
                out["wallet_id"] == inc["wallet_id"]) or any(r["source"] != "sepay" or r["transfer_id"] for r in records):
                raise BankingError(409, "INVALID_TRANSFER", "Chỉ ghép hai giao dịch ngân hàng khác ví, cùng số tiền, ngược chiều và chưa được ghép.")
            identity = uuid4().hex
            for r in records:
                conn.execute('DELETE FROM transaction_categories WHERE user_id=? AND transaction_id=?', (self.owner.user_id,r['transaction_id']))
                conn.execute("UPDATE transactions SET category='transfer',is_internal_transfer=1 WHERE user_id=? AND transaction_id=?",
                             (self.owner.user_id, r["transaction_id"]))
                conn.execute("UPDATE transaction_details SET transfer_id=?,classification_source='manual',needs_review=0 WHERE user_id=? AND transaction_id=?",
                             (identity, self.owner.user_id, r["transaction_id"]))
                conn.execute("DELETE FROM anomaly_feedback WHERE user_id=? AND transaction_id=?", (self.owner.user_id, r["transaction_id"]))
                audit(conn, self.owner.user_id, r["transaction_id"], dict(r), {"category": "transfer", "transfer_id": identity})
        return {"transfer_id": identity}

    def unlink(self, identity):
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT transaction_id FROM transaction_details WHERE user_id=? AND transfer_id=?", (self.owner.user_id, identity)).fetchall()
            if not rows:
                raise BankingError(404, "NOT_FOUND", "Không tìm thấy liên kết.")
            for r in rows:
                conn.execute("UPDATE transactions SET category='other',is_internal_transfer=0 WHERE user_id=? AND transaction_id=?", (self.owner.user_id, r[0]))
                conn.execute("UPDATE transaction_details SET transfer_id=NULL,needs_review=1 WHERE user_id=? AND transaction_id=?", (self.owner.user_id, r[0]))
                conn.execute("DELETE FROM anomaly_feedback WHERE user_id=? AND transaction_id=?", (self.owner.user_id, r[0]))
                audit(conn, self.owner.user_id, r[0], {"transfer_id": identity}, {"transfer_id": None, "category": "other"})
