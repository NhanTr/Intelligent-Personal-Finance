"""Server-created owner context and owner-scoped storage primitives for K2."""

from dataclasses import dataclass
from datetime import date
import base64
import json
import sqlite3

from .db import Database
from .models import DemoContext, TrackingWindow, Transaction, TransactionCreate, TransactionFilters, TransactionPatch, User
from .sepay_client import BankingError
from .wallets import audit, cash_wallet, normalize
from .categories import resolve_custom


@dataclass(frozen=True)
class CurrentUser:
    user: User
    session_hash: str

    @property
    def user_id(self) -> str:
        return self.user.user_id


def public_user(row: sqlite3.Row) -> User:
    window = None
    demo = None
    if row["tracking_start_date"] is not None:
        window = TrackingWindow(start_date=date.fromisoformat(row["tracking_start_date"]),
                                end_date=date.fromisoformat(row["tracking_end_date"]))
    if row["demo_dataset_id"] is not None:
        demo = DemoContext(dataset_id=row["demo_dataset_id"], dataset_version=row["demo_dataset_version"],
                           forecast_as_of_date=date.fromisoformat(row["demo_forecast_as_of_date"]))
    return User(user_id=row["user_id"], tracking_window=window, demo_context=demo)


class DuplicateTransaction(Exception):
    """A transaction key already exists for this owner."""


def transaction_record(row: sqlite3.Row) -> dict:
    record = dict(row)
    record["is_internal_transfer"] = bool(record["is_internal_transfer"])
    if "needs_review" in record:
        record["needs_review"] = bool(record["needs_review"])
    return record


TX_SELECT = """SELECT t.*,d.wallet_id,COALESCE(d.source,'legacy') AS source,
    json_extract(cp.result_json,'$.model_version') AS classification_model_version,
    d.provider_transaction_id,d.provider_content,COALESCE(d.classification_source,'manual') AS classification_source,
    COALESCE(d.needs_review,0) AS needs_review,d.transfer_id,
    tc.custom_category_id,cc.name AS custom_category_name,cc.icon AS custom_category_icon,
    cc.color AS custom_category_color FROM transactions t
    LEFT JOIN transaction_details d USING(user_id,transaction_id)
    LEFT JOIN transaction_categories tc ON tc.user_id=t.user_id AND tc.transaction_id=t.transaction_id
    LEFT JOIN classification_predictions cp ON cp.user_id=t.user_id AND cp.transaction_id=t.transaction_id
    LEFT JOIN custom_categories cc ON cc.user_id=t.user_id AND cc.category_id=tc.custom_category_id"""


class OwnedTransactions:
    """Every operation requires authenticated context, never a caller-selected owner."""

    def __init__(self, db: Database, owner: CurrentUser):
        self.db = db
        self.owner = owner

    def get(self, transaction_id: str) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute(TX_SELECT + " WHERE t.user_id=? AND t.transaction_id=?",
                               (self.owner.user_id, transaction_id)).fetchone()
            return transaction_record(row) if row else None

    def create(self, payload: TransactionCreate) -> dict:
        from .classification import predict, decide, save_prediction, save_confirmation
        automatic = payload.classification_mode == 'auto'
        content = payload.note or ''
        # Also classify when the person chose the category: comparing the two shows how good the suggestions are.
        judged = automatic or bool(content.strip()) and not payload.is_internal_transfer
        model_result = predict(self.db, content, payload.type) if judged else None
        result = None
        if payload.transaction_id.startswith("sepay-"):
            raise BankingError(422, "RESERVED_TRANSACTION_ID", "Tiền tố sepay- dành cho giao dịch ngân hàng.")
        try:
            with self.db.connect() as conn, conn:
                conn.execute("BEGIN IMMEDIATE")
                suggestion = decide(conn,self.owner.user_id,content,payload.type,model_result) if judged else None
                if automatic:
                    result = suggestion
                    payload = payload.model_copy(update={'category':result['category'], 'custom_category_id':result['custom_category_id'], 'classification_mode':'manual'})
                profile = conn.execute("SELECT tracking_mode FROM user_profiles WHERE user_id=?", (self.owner.user_id,)).fetchone()
                if profile and profile[0]=='bank' and not conn.execute("SELECT 1 FROM wallets WHERE user_id=? AND kind='cash'",(self.owner.user_id,)).fetchone():
                    raise BankingError(409,"CASH_SETUP_REQUIRED","Vào Ví & ngân hàng để bật ví tiền mặt trước khi nhập giao dịch.")
                if payload.custom_category_id:
                    canonical = resolve_custom(conn, self.owner.user_id, payload.custom_category_id, payload.type)
                    if payload.category != canonical or payload.is_internal_transfer:
                        raise BankingError(422, 'INVALID_CUSTOM_CATEGORY', 'Danh mục và nhóm giao dịch không khớp.')
                wallet = payload.wallet_id or cash_wallet(conn, self.owner.user_id)
                if conn.execute("SELECT 1 FROM wallets WHERE wallet_id=? AND user_id=? AND kind='cash'", (wallet, self.owner.user_id)).fetchone() is None:
                    raise BankingError(422, "INVALID_CASH_WALLET", "Giao dịch nhập tay phải thuộc ví tiền mặt của bạn.")
                conn.execute("""INSERT INTO transactions
                    (user_id,transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer,note)
                    VALUES (?,?,?,?,?,?,?,?)""", (
                    self.owner.user_id, payload.transaction_id, payload.timestamp, payload.type,
                    payload.amount_vnd, payload.category, int(payload.is_internal_transfer), payload.note,
                ))
                conn.execute("INSERT INTO transaction_details(user_id,transaction_id,source,wallet_id) VALUES (?,?,'cash',?)",
                             (self.owner.user_id, payload.transaction_id, wallet))
                if payload.custom_category_id:
                    conn.execute('INSERT INTO transaction_categories VALUES (?,?,?)',
                                 (self.owner.user_id, payload.transaction_id, payload.custom_category_id))
                if result:
                    conn.execute("UPDATE transaction_details SET classification_source=?,needs_review=? WHERE user_id=? AND transaction_id=?",
                                 (result['source'],int(result['needs_review']),self.owner.user_id,payload.transaction_id))
                if suggestion:
                    save_prediction(conn,self.owner.user_id,payload.transaction_id,content,payload.type,suggestion)
                if not automatic:
                    save_confirmation(conn,self.owner.user_id,payload.transaction_id,payload.model_dump() | {'source':'cash'})
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode in (sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY, sqlite3.SQLITE_CONSTRAINT_UNIQUE):
                raise DuplicateTransaction() from exc
            raise
        return self.get(payload.transaction_id)

    def list_page(self, filters: TransactionFilters) -> dict:
        where, values = ["t.user_id=?"], [self.owner.user_id]
        if filters.start_date is not None:
            where.append("t.timestamp>=?")
            values.append(f"{filters.start_date.isoformat()}T00:00:00.000000+07:00")
        if filters.end_date is not None:
            where.append("t.timestamp<=?")
            values.append(f"{filters.end_date.isoformat()}T23:59:59.999999+07:00")
        for field in ("type", "category"):
            value = getattr(filters, field)
            if value is not None:
                where.append(f"t.{field}=?")
                values.append(value)
        for field, column in (('wallet_id','d.wallet_id'), ('source',"COALESCE(d.source,'legacy')")):
            value = getattr(filters, field)
            if value is not None:
                where.append(column+'=?'); values.append(value)
        if filters.kind:
            if filters.kind == 'transfer':
                where.append('t.is_internal_transfer=1')
            else:
                where.append('t.is_internal_transfer=0 AND t.type=?'); values.append(filters.kind)
        if filters.q and normalize(filters.q):
            where.append("instr(normalize_text(COALESCE(t.note,'') || ' ' || COALESCE(d.provider_content,'') || ' ' || t.transaction_id || ' ' || COALESCE(d.provider_transaction_id,'')),?)>0")
            values.append(normalize(filters.q))
        category_conditions = []
        for selected, column in ((filters.category_codes,'t.category'), (filters.custom_category_ids,'tc.custom_category_id')):
            if selected:
                category_conditions.append(column+' IN ('+','.join('?' for _ in selected)+')')
                values.extend(selected)
        if category_conditions:
            where.append('('+' OR '.join(category_conditions)+')')
        if filters.review_state:
            where.append({'needs_review':'COALESCE(d.needs_review,0)=1',
                'automatic':"COALESCE(d.needs_review,0)=0 AND d.classification_source IN ('rule','memory','svm')",
                'manual':"COALESCE(d.needs_review,0)=0 AND COALESCE(d.classification_source,'manual')='manual'"}[filters.review_state])
        for value, operator in ((filters.min_amount,'>='),(filters.max_amount,'<=')):
            if value is not None:
                where.append('t.amount_vnd'+operator+'?'); values.append(value)
        condition = " AND ".join(where)
        with self.db.connect() as conn, conn:
            # One read snapshot binds count and page even if a writer commits between SELECTs.
            conn.execute("BEGIN")
            revision_row = conn.execute("SELECT revision FROM ledger_revisions WHERE user_id=?", (self.owner.user_id,)).fetchone()
            revision = str(revision_row[0] if revision_row else 0)
            if filters.revision is not None and revision != filters.revision:
                raise BankingError(409, "DATA_CHANGED", "Danh sách đã thay đổi. Vui lòng tải lại.")
            # Python integer sums avoid SQLite int64 overflow on large monetary totals.
            matched = conn.execute('SELECT t.amount_vnd,t.type,t.is_internal_transfer ' + TX_SELECT[TX_SELECT.index('FROM transactions t'):] + f' WHERE {condition}', values)
            total, income, expense = 0, 0, 0
            for item in matched:
                total += 1
                if not item['is_internal_transfer']:
                    if item['type'] == 'income': income += item['amount_vnd']
                    else: expense += item['amount_vnd']
            if filters.cursor:
                if filters.revision is None:
                    raise BankingError(422, "INVALID_CURSOR", "Cursor cần phiên bản dữ liệu.")
                try:
                    cursor_time, cursor_id = json.loads(base64.urlsafe_b64decode(filters.cursor.encode()).decode())
                    if not isinstance(cursor_time, str) or not isinstance(cursor_id, str):
                        raise ValueError()
                except Exception:
                    raise BankingError(422, "INVALID_CURSOR", "Cursor không hợp lệ.") from None
                condition += " AND (t.timestamp<? OR (t.timestamp=? AND t.transaction_id>?))"
                values += [cursor_time, cursor_time, cursor_id]
            # Any offset beyond total has the same empty result; bound it before
            # passing arbitrary-size HTTP integers to SQLite's signed int64.
            sql_offset = min(filters.offset, total)
            rows = conn.execute(TX_SELECT + f" WHERE {condition} ORDER BY t.timestamp DESC,t.transaction_id ASC LIMIT ? OFFSET ?",
                                [*values, filters.limit + 1, 0 if filters.cursor else sql_offset]).fetchall()
            more = len(rows) > filters.limit
            rows = rows[:filters.limit]
            next_cursor = base64.urlsafe_b64encode(json.dumps([rows[-1]["timestamp"], rows[-1]["transaction_id"]]).encode()).decode() if more else None
        return {"items": [transaction_record(row) for row in rows], "total": total,
                "limit": filters.limit, "offset": filters.offset, "revision": revision, "next_cursor": next_cursor,
                "summary": {"income_vnd": str(income), "expense_vnd": str(expense), "net_vnd": str(income-expense)}}

    def patch(self, transaction_id: str, payload: TransactionPatch) -> dict | None:
        with self.db.connect() as conn, conn:
            # Lock before reading so concurrent patches merge against the latest committed row.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(TX_SELECT + " WHERE t.user_id=? AND t.transaction_id=?",
                               (self.owner.user_id, transaction_id)).fetchone()
            if row is None:
                return None
            from .classification import fingerprint, save_confirmation, settle_pending
            if payload.classification_fingerprint and fingerprint(transaction_record(row)) != payload.classification_fingerprint:
                raise BankingError(409,'STALE_CLASSIFICATION','Giao dịch đã thay đổi. Vui lòng xem lại gợi ý.')
            original = Transaction.model_validate(transaction_record(row))
            if original.source == "sepay" and payload.model_fields_set.intersection({"timestamp", "type", "amount_vnd"}):
                raise BankingError(409, "BANK_TRANSACTION_IMMUTABLE", "Số tiền, thời gian và chiều giao dịch ngân hàng không được sửa.")
            if original.transfer_id and payload.model_fields_set.intersection({"category", "is_internal_transfer", "custom_category_id"}):
                raise BankingError(409, "LINKED_TRANSFER", "Hủy liên kết chuyển nội bộ trước khi sửa phân loại.")
            changes = payload.model_dump(exclude_unset=True)
            custom_id = changes.get('custom_category_id', original.custom_category_id)
            if 'category' in changes and 'custom_category_id' not in changes:
                custom_id = None
            if changes.get('is_internal_transfer'):
                custom_id = None
            if custom_id:
                kind = changes.get('type', original.type)
                canonical = resolve_custom(conn, self.owner.user_id, custom_id, kind,
                    allow_archived=custom_id == original.custom_category_id)
                if 'category' in changes and changes['category'] != canonical:
                    raise BankingError(422, 'INVALID_CUSTOM_CATEGORY', 'Danh mục và nhóm giao dịch không khớp.')
                changes.update(category=canonical, is_internal_transfer=False)
            changes['custom_category_id'] = custom_id
            updated = Transaction.model_validate({**original.model_dump(), **changes})
            conn.execute("""UPDATE transactions SET timestamp=?,type=?,amount_vnd=?,category=?,
                            is_internal_transfer=?,note=? WHERE user_id=? AND transaction_id=?""", (
                updated.timestamp, updated.type, updated.amount_vnd, updated.category,
                int(updated.is_internal_transfer), updated.note, self.owner.user_id, transaction_id,
            ))
            conn.execute('DELETE FROM transaction_categories WHERE user_id=? AND transaction_id=?', (self.owner.user_id, transaction_id))
            if custom_id:
                conn.execute('INSERT INTO transaction_categories VALUES (?,?,?)', (self.owner.user_id, transaction_id, custom_id))
            if payload.model_fields_set.intersection({"category", "is_internal_transfer", "custom_category_id"}):
                conn.execute("UPDATE transaction_details SET classification_source='manual',needs_review=0 WHERE user_id=? AND transaction_id=?", (self.owner.user_id, transaction_id))
                updated.classification_source, updated.needs_review = "manual", False
                save_confirmation(conn,self.owner.user_id,transaction_id,updated.model_dump())
            elif payload.model_fields_set.intersection({'note','type'}):
                conn.execute('DELETE FROM classification_feedback WHERE user_id=? AND transaction_id=?',(self.owner.user_id,transaction_id))
            audit(conn, self.owner.user_id, transaction_id, original.model_dump(), updated.model_dump())
            scoring_fields = ("timestamp", "type", "amount_vnd", "category", "is_internal_transfer")
            if any(getattr(original, field) != getattr(updated, field) for field in scoring_fields):
                conn.execute("DELETE FROM anomaly_feedback WHERE user_id=? AND transaction_id=?",
                             (self.owner.user_id, transaction_id))
        if payload.model_fields_set.intersection({"category", "is_internal_transfer", "custom_category_id"}):
            settle_pending(self.db, self.owner.user_id)
        return self.get(transaction_id)

    def update_note(self, transaction_id: str, note: str | None) -> bool:
        if note is not None and (not isinstance(note, str) or len(note) > 2000):
            raise ValueError("Invalid note")
        with self.db.connect() as conn, conn:
            return conn.execute("UPDATE transactions SET note=? WHERE user_id=? AND transaction_id=?",
                                (note, self.owner.user_id, transaction_id)).rowcount == 1

    def delete(self, transaction_id: str) -> bool:
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            detail = conn.execute("SELECT source FROM transaction_details WHERE user_id=? AND transaction_id=?", (self.owner.user_id, transaction_id)).fetchone()
            if detail and detail[0] == "sepay":
                raise BankingError(409, "BANK_TRANSACTION_IMMUTABLE", "Không xóa giao dịch gốc từ ngân hàng.")
            return conn.execute("DELETE FROM transactions WHERE user_id=? AND transaction_id=?",
                                (self.owner.user_id, transaction_id)).rowcount == 1
