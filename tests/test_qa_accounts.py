"""Fixed local QA credentials must not reset the financial demo."""

from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.security import hash_password, verify_password
from finance_api.seed import seed_demo, seed_qa_accounts


PASSWORD = "123456789123"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def db(tmp_path):
    value = Database(tmp_path / "personal.sqlite3")
    value.initialize()
    return value


def dump(db):
    with db.connect() as conn:
        return list(conn.iterdump())


def test_seed_creates_both_personal_accounts_and_rerun_changes_nothing(db):
    assert seed_qa_accounts(db) == {"created": ["qa_a", "qa_b"], "reset": [], "unchanged": []}
    with TestClient(create_app(db.path, start_worker=False)) as client:
        for user in ("qa_a", "qa_b"):
            reply = client.post("/auth/login", json={"user_id": user, "password": PASSWORD})
            assert reply.status_code == 200
            assert reply.json()["user"]["demo_context"] is None
            assert reply.json()["user"]["user_id"] == user
        previous = dump(db)
        assert seed_qa_accounts(db) == {"created": [], "reset": [], "unchanged": ["qa_a", "qa_b"]}
        assert dump(db) == previous
    with db.connect() as conn:
        hashes = conn.execute("SELECT password_hash FROM users").fetchall()
        assert all(r[0] != PASSWORD and verify_password(PASSWORD, r[0]) for r in hashes)
        assert hashes[0][0] != hashes[1][0]


def test_password_reset_preserves_other_users_and_financial_state(db):
    stamp = datetime.now(timezone.utc).isoformat()
    with db.connect() as conn, conn:
        for user in ("qa_a", "unrelated"):
            conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                         (user, hash_password("previous-demo-password"), stamp))
        for token, user in (("a"*64, "qa_a"), ("b"*64, "unrelated")):
            conn.execute("INSERT INTO sessions VALUES (?,?,?)", (token, user, "2099-01-01T00:00:00+00:00"))
        conn.execute("INSERT INTO wallets(wallet_id,user_id,name,kind,created_at) VALUES ('cash','qa_a','Cash','cash',?)", (stamp,))
        conn.execute("INSERT INTO transactions VALUES ('qa_a','existing',?,'expense',50000,'food',0,'keep note')", (stamp,))
        conn.execute("INSERT INTO sepay_connections(connection_id,user_id,environment,token_cipher,secret_cipher,status,created_at,updated_at) VALUES ('connection','qa_a','live','encrypted-token','encrypted-secret','active',?,?)", (stamp, stamp))
        preserved = {table: [tuple(r) for r in conn.execute(f"SELECT * FROM {table}")]
                     for table in ("wallets", "transactions", "sepay_connections")}
        unrelated = tuple(conn.execute("SELECT * FROM users WHERE user_id='unrelated'").fetchone())
    assert seed_qa_accounts(db) == {"created": ["qa_b"], "reset": ["qa_a"], "unchanged": []}
    with db.connect() as conn:
        assert conn.execute("SELECT user_id FROM sessions").fetchall()[0][0] == "unrelated"
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
        assert tuple(conn.execute("SELECT * FROM users WHERE user_id='unrelated'").fetchone()) == unrelated
        for table, before in preserved.items():
            assert [tuple(r) for r in conn.execute(f"SELECT * FROM {table}")] == before
    with TestClient(create_app(db.path, start_worker=False)) as client:
        assert client.post("/auth/login", json={"user_id": "qa_a", "password": "previous-demo-password"}).status_code == 401
        assert client.post("/auth/login", json={"user_id": "qa_a", "password": PASSWORD}).status_code == 200


def test_sample_database_is_rejected_without_writes(db):
    seed_demo(db, ROOT / "data/demo/k1_demo_manifest.json")
    before = dump(db)
    with pytest.raises(ValueError, match="separate database"):
        seed_qa_accounts(db)
    assert dump(db) == before


def test_failed_second_account_rolls_back_first_account(db):
    with db.connect() as conn, conn:
        conn.execute("CREATE TRIGGER reject_qa_b BEFORE INSERT ON users WHEN NEW.user_id='qa_b' BEGIN SELECT RAISE(ABORT,'probe'); END")
    before = dump(db)
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError, match="probe"):
        seed_qa_accounts(db)
    assert dump(db) == before


def test_cli_seeds_selected_database_from_another_directory(db, tmp_path):
    result = subprocess.run([sys.executable, "-m", "finance_api", "--db-path", str(db.path), "seed-qa-accounts"],
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert str(db.path.resolve()) in result.stdout
    assert "qa_a" in result.stdout and "qa_b" in result.stdout
    assert PASSWORD not in result.stdout
