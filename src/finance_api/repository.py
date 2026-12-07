"""Server-created owner context and owner-scoped storage primitives for K2."""

from dataclasses import dataclass
from datetime import date
import sqlite3

from .db import Database
from .models import DemoContext, TrackingWindow, Transaction, TransactionCreate, TransactionFilters, TransactionPatch, User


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
    return record


class OwnedTransactions:
    """Every operation requires authenticated context, never a caller-selected owner."""

    def __init__(self, db: Database, owner: CurrentUser):
        self.db = db
        self.owner = owner

    def get(self, transaction_id: str) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM transactions WHERE user_id=? AND transaction_id=?",
                               (self.owner.user_id, transaction_id)).fetchone()
            return transaction_record(row) if row else None

    def create(self, payload: TransactionCreate) -> dict:
        record = {**payload.model_dump(), "user_id": self.owner.user_id}
        try:
            with self.db.connect() as conn, conn:
                conn.execute("""INSERT INTO transactions
                    (user_id,transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer,note)
                    VALUES (?,?,?,?,?,?,?,?)""", (
                    self.owner.user_id, payload.transaction_id, payload.timestamp, payload.type,
                    payload.amount_vnd, payload.category, int(payload.is_internal_transfer), payload.note,
                ))
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode in (sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY, sqlite3.SQLITE_CONSTRAINT_UNIQUE):
                raise DuplicateTransaction() from exc
            raise
        return record

    def list_page(self, filters: TransactionFilters) -> dict:
        where, values = ["user_id=?"], [self.owner.user_id]
        if filters.start_date is not None:
            where.append("timestamp>=?")
            values.append(f"{filters.start_date.isoformat()}T00:00:00.000000+07:00")
        if filters.end_date is not None:
            where.append("timestamp<=?")
            values.append(f"{filters.end_date.isoformat()}T23:59:59.999999+07:00")
        for field in ("type", "category"):
            value = getattr(filters, field)
            if value is not None:
                where.append(f"{field}=?")
                values.append(value)
        condition = " AND ".join(where)
        with self.db.connect() as conn, conn:
            # One read snapshot binds count and page even if a writer commits between SELECTs.
            conn.execute("BEGIN")
            total = conn.execute(f"SELECT count(*) FROM transactions WHERE {condition}", values).fetchone()[0]
            # Any offset beyond total has the same empty result; bound it before
            # passing arbitrary-size HTTP integers to SQLite's signed int64.
            sql_offset = min(filters.offset, total)
            rows = conn.execute(f"""SELECT * FROM transactions WHERE {condition}
                                    ORDER BY timestamp DESC, transaction_id ASC LIMIT ? OFFSET ?""",
                                [*values, filters.limit, sql_offset]).fetchall()
        return {"items": [transaction_record(row) for row in rows], "total": total,
                "limit": filters.limit, "offset": filters.offset}

    def patch(self, transaction_id: str, payload: TransactionPatch) -> dict | None:
        with self.db.connect() as conn, conn:
            # Lock before reading so concurrent patches merge against the latest committed row.
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM transactions WHERE user_id=? AND transaction_id=?",
                               (self.owner.user_id, transaction_id)).fetchone()
            if row is None:
                return None
            original = Transaction.model_validate(transaction_record(row))
            updated = Transaction.model_validate({**original.model_dump(), **payload.model_dump(exclude_unset=True)})
            conn.execute("""UPDATE transactions SET timestamp=?,type=?,amount_vnd=?,category=?,
                            is_internal_transfer=?,note=? WHERE user_id=? AND transaction_id=?""", (
                updated.timestamp, updated.type, updated.amount_vnd, updated.category,
                int(updated.is_internal_transfer), updated.note, self.owner.user_id, transaction_id,
            ))
            scoring_fields = ("timestamp", "type", "amount_vnd", "category", "is_internal_transfer")
            if any(getattr(original, field) != getattr(updated, field) for field in scoring_fields):
                conn.execute("DELETE FROM anomaly_feedback WHERE user_id=? AND transaction_id=?",
                             (self.owner.user_id, transaction_id))
        return updated.model_dump()

    def update_note(self, transaction_id: str, note: str | None) -> bool:
        if note is not None and (not isinstance(note, str) or len(note) > 2000):
            raise ValueError("Invalid note")
        with self.db.connect() as conn, conn:
            return conn.execute("UPDATE transactions SET note=? WHERE user_id=? AND transaction_id=?",
                                (note, self.owner.user_id, transaction_id)).rowcount == 1

    def delete(self, transaction_id: str) -> bool:
        with self.db.connect() as conn, conn:
            return conn.execute("DELETE FROM transactions WHERE user_id=? AND transaction_id=?",
                                (self.owner.user_id, transaction_id)).rowcount == 1
