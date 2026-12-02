"""Server-created owner context and owner-scoped storage primitives for K2."""

from dataclasses import dataclass
from datetime import date
import sqlite3

from .db import Database
from .models import DemoContext, TrackingWindow, User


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


class OwnedTransactions:
    """Every operation requires authenticated context, never a caller-selected owner.

    These small storage primitives are ready for #8; HTTP CRUD isn't exposed yet.
    """

    def __init__(self, db: Database, owner: CurrentUser):
        self.db = db
        self.owner = owner

    def get(self, transaction_id: str) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM transactions WHERE user_id=? AND transaction_id=?",
                               (self.owner.user_id, transaction_id)).fetchone()
            return dict(row) if row else None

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
