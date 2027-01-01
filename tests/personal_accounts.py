"""Two personal accounts over HTTP, shared by the tests of the personal features."""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.security import hash_password

OPENED = "2026-12-01T00:00:00+07:00"


class Clock:
    def __init__(self):
        self.on(date(2026, 12, 28))

    def on(self, day):
        self.value = datetime(day.year, day.month, day.day, 12, tzinfo=timezone(timedelta(hours=7)))

    def now(self):
        return self.value

    def monotonic(self):
        return 10.0


def add_wallet(db, uid, kind, opened, active=1):
    with db.connect() as conn, conn:
        conn.execute("""INSERT INTO wallets(wallet_id,user_id,name,kind,opening_balance_vnd,opening_at,active,created_at)
            VALUES (?,?,?,?,?,?,?,?)""", (f"{uid}-{kind}", uid, kind, kind, 0 if opened else None, opened, active, OPENED))


def spend(db, uid, day, amount, name="x"):
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO transactions VALUES (?,?,?,'expense',?,'food',0,NULL)",
                     (uid, f"{day}-{name}", f"{day}T12:00:00+07:00", amount))


@pytest.fixture
def env(tmp_path):
    db, clock = Database(tmp_path / "personal.sqlite3"), Clock()
    db.initialize()
    with db.connect() as conn, conn:
        for uid in ("alice", "bob"):
            conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                         (uid, hash_password("test-password"), OPENED))
    with TestClient(create_app(db.path, clock=clock, start_worker=False)) as client:
        def sign_in(uid="alice"):
            token = client.post("/auth/login", json={"user_id": uid, "password": "test-password"}).json()["access_token"]
            return {"Authorization": "Bearer " + token}
        yield db, clock, client, sign_in
