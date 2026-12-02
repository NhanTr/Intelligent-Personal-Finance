"""Migration, trusted snapshot validation, atomicity and CLI behavior."""

import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from finance_api.db import Database
from finance_api.seed import load_snapshot, seed_demo


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT / "data/demo/k1_demo_manifest.json"


@pytest.fixture
def empty_db(tmp_path):
    db = Database(tmp_path / "db.sqlite3")
    db.initialize()
    return db


@pytest.fixture
def snapshot(tmp_path):
    manifest = json.loads(ORIGINAL.read_text(encoding="utf-8"))
    raw = ORIGINAL.with_name(manifest["csv"]["path"]).read_bytes()
    target = tmp_path / "manifest.json"
    target.write_text(json.dumps(manifest), encoding="utf-8")
    target.with_name(manifest["csv"]["path"]).write_bytes(raw)
    return target


def rewrite_manifest(path, change):
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")


def rewrite_csv(path, change):
    doc = json.loads(path.read_text(encoding="utf-8"))
    csv_path = path.with_name(doc["csv"]["path"])
    reader = csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8")))
    fields, rows = reader.fieldnames, list(reader)
    change(rows)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    raw = output.getvalue().encode("utf-8")
    csv_path.write_bytes(raw)
    rewrite_manifest(path, lambda d: d["csv"].update(sha256=hashlib.sha256(raw).hexdigest()))


def counts(db):
    with db.connect() as conn:
        return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                for t in ("users", "sessions", "transactions", "budgets", "anomaly_feedback")}


def test_seed_exact_snapshot_metadata_and_non_destructive_reinit(empty_db):
    assert seed_demo(empty_db, ORIGINAL) == 1191
    empty_db.initialize()
    with empty_db.connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert dict(conn.execute("SELECT user_id,count(*) FROM transactions GROUP BY user_id")) == {
            "user_001": 388, "user_002": 389, "user_003": 414,
        }
        assert [tuple(row) for row in conn.execute("SELECT DISTINCT tracking_start_date,tracking_end_date,demo_forecast_as_of_date FROM users")] == [
            ("2026-01-01", "2026-08-21", "2026-08-21")]
        assert conn.execute("SELECT max(substr(timestamp,1,10)) FROM transactions").fetchone()[0] == "2026-08-21"
        before = conn.iterdump()
        before = list(before)
    with pytest.raises(ValueError, match="empty DB"):
        seed_demo(empty_db, ORIGINAL)
    with empty_db.connect() as conn:
        assert list(conn.iterdump()) == before


@pytest.mark.parametrize("change", [
    lambda d: d["csv"].update(sha256="0" * 64),
    lambda d: d["csv"].update(transaction_count=1192),
    lambda d: d["csv"].update(path="../outside.csv"),
    lambda d: d.update(timezone="UTC"),
    lambda d: d["profiles"][0].update(user_id="outsider"),
    lambda d: d["profiles"][0].update(tracking_end_date="2026-08-20"),
    lambda d: d.update(final_test_start_date="2026-08-28"),
    lambda d: d.update(forecast_start_date="2026-08-23"),
    lambda d: d["source"].update(generator="unknown"),
    lambda d: d["profiles"][0].update(transaction_count=True),
])
def test_bad_manifest_rejected_without_writes(empty_db, snapshot, change):
    rewrite_manifest(snapshot, change)
    with pytest.raises(ValueError):
        seed_demo(empty_db, snapshot)
    assert all(value == 0 for value in counts(empty_db).values())


@pytest.mark.parametrize("change", [
    lambda rows: rows[1].update(rows[0]),
    lambda rows: rows[0].update(user_id="user_999"),
    lambda rows: rows[0].update(timestamp="2026-08-29T12:00:00+07:00"),
    lambda rows: rows[0].update(timestamp="2026-01-01T12:00:00.1234560+07:00"),
    lambda rows: rows[0].update(timestamp="2026-01-01T12:00:00"),
    lambda rows: rows[0].update(timestamp="2026-02-30T12:00:00+07:00"),
    lambda rows: rows[0].update(amount_vnd="2.5"),
    lambda rows: rows[0].update(amount_vnd="0"),
    lambda rows: rows[0].update(amount_vnd="9007199254740992"),
    lambda rows: rows[0].update(category="unknown"),
    lambda rows: rows[0].update(is_internal_transfer="1"),
    lambda rows: rows[0].update(transaction_id="bad id"),
    lambda rows: rows.pop(),
])
def test_bad_rows_rejected_even_with_matching_hash(empty_db, snapshot, change):
    rewrite_csv(snapshot, change)
    with pytest.raises(ValueError):
        seed_demo(empty_db, snapshot)
    assert all(value == 0 for value in counts(empty_db).values())


def test_line_endings_and_csv_header_checked(snapshot):
    doc = json.loads(snapshot.read_text())
    csv_path = snapshot.with_name(doc["csv"]["path"])
    raw = csv_path.read_bytes().replace(b"\n", b"\r\n")
    csv_path.write_bytes(raw)
    rewrite_manifest(snapshot, lambda d: d["csv"].update(sha256=hashlib.sha256(raw).hexdigest()))
    with pytest.raises(ValueError, match="LF"):
        load_snapshot(snapshot)
    raw = raw.replace(b"\r\n", b"\n").replace(b"transaction_id,user_id", b"wrong_id,user_id", 1)
    csv_path.write_bytes(raw)
    rewrite_manifest(snapshot, lambda d: d["csv"].update(sha256=hashlib.sha256(raw).hexdigest()))
    with pytest.raises(ValueError, match="columns"):
        load_snapshot(snapshot)


def test_seed_rolls_back_accounts_and_earlier_rows_on_db_failure(empty_db):
    with empty_db.connect() as conn:
        conn.execute("""CREATE TRIGGER reject_late_user BEFORE INSERT ON transactions
                        WHEN NEW.user_id='user_003' BEGIN SELECT RAISE(ABORT, 'injected write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="injected"):
        seed_demo(empty_db, ORIGINAL)
    assert all(value == 0 for value in counts(empty_db).values())


def test_failed_migration_rolls_back_schema_and_version(tmp_path):
    path = tmp_path / "existing.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE sessions(existing TEXT)")
        conn.execute("INSERT INTO sessions VALUES ('keep')")
    with pytest.raises(sqlite3.OperationalError):
        Database(path).initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert conn.execute("SELECT existing FROM sessions").fetchone()[0] == "keep"
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [("sessions",)]


def test_db_constraints_reject_cross_user_feedback_and_partial_metadata(empty_db):
    seed_demo(empty_db, ORIGINAL)
    with empty_db.connect() as conn:
        tx_id = conn.execute("SELECT transaction_id FROM transactions WHERE user_id='user_001' LIMIT 1").fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO anomaly_feedback VALUES ('user_002', ?, 'v1', 1, 'now')", (tx_id,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE users SET demo_dataset_version=NULL WHERE user_id='user_001'")


def test_cli_commands_work_from_external_directory(tmp_path):
    db_path = tmp_path / "runtime" / "demo.sqlite3"
    command = [sys.executable, "-m", "finance_api", "--db-path", str(db_path)]
    def run(*args):
        return subprocess.run([*command, *args], cwd=tmp_path, capture_output=True, text=True)
    assert run("init-db").returncode == 0
    seeded = run("seed-demo", "--manifest", str(ORIGINAL))
    assert seeded.returncode == 0 and "1191" in seeded.stdout
    assert run("init-db").returncode == 0
    assert run("seed-demo", "--manifest", str(ORIGINAL)).returncode == 1
    assert counts(Database(db_path))["transactions"] == 1191
