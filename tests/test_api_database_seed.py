"""Migration, trusted snapshot validation, atomicity and CLI behavior."""

import csv
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from finance_api.db import Database, SCHEMA_VERSION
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


@pytest.mark.parametrize("version", [0, 7, 8, 9, 10, 11])
def test_schema_12_preserves_retired_tables_only_when_present(tmp_path, version):
    retired = {6: ("forecast_log",), 8: ("month_outlook_log",),
               9: ("assistant_examples", "assistant_questions"),
               10: ("transaction_risk_jobs", "transaction_risk_feedback",
                    "transaction_risk_alerts", "transaction_risk_assessments")}
    triggers = {"risk_job_bank_expense", "risk_job_transfer_changed", "risk_job_category_changed"}
    from finance_api import db as schema

    path = tmp_path / "upgrade.sqlite3"
    if version:
        with closing(sqlite3.connect(path)) as conn, conn:
            for step in range(1, version + 1):
                if step in retired:
                    for table in retired[step]:
                        conn.execute(f"CREATE TABLE {table} (legacy TEXT)")
                        conn.execute(f"INSERT INTO {table} VALUES ('keep')")
                elif step != 11:
                    for sql in getattr(schema, f"MIGRATION_{step}"):
                        conn.execute(sql)
            if version >= 10:
                for trigger in triggers:
                    conn.execute(f"""CREATE TRIGGER {trigger} AFTER INSERT ON transactions
                                     BEGIN INSERT INTO transaction_risk_jobs VALUES ('unexpected'); END""")
            conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('old','x','2026-01-01')")
            conn.execute(f"PRAGMA user_version={version}")
    db = Database(path)
    db.initialize()
    db.initialize()
    db.validate()
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 12
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert triggers.isdisjoint(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'"))
        for step, names in retired.items():
            for table in names:
                assert (table in tables) == (version >= step)
                if version >= step:
                    assert conn.execute(f"SELECT legacy FROM {table}").fetchone()[0] == "keep"
        if version:
            assert conn.execute("SELECT user_id FROM users").fetchone()[0] == "old"
            backups = list(tmp_path.glob(f"upgrade.sqlite3.v{version}-*.bak"))
            assert len(backups) == 1
            with closing(sqlite3.connect(backups[0])) as backup:
                assert backup.execute("PRAGMA user_version").fetchone()[0] == version
            backups[0].rename(tmp_path / "restorable.bak")  # Windows requires a closed handle.


def test_seed_exact_snapshot_metadata_and_non_destructive_reinit(empty_db):
    assert seed_demo(empty_db, ORIGINAL) == 1191
    empty_db.initialize()
    with empty_db.connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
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


# Required columns come from the K1 ERD, including nullable tracking/demo metadata.
SCHEMA_V1_COLUMNS = {
    "users": ("user_id", "password_hash", "created_at", "tracking_start_date",
              "tracking_end_date", "demo_dataset_id", "demo_dataset_version",
              "demo_forecast_as_of_date"),
    "sessions": ("token_hash", "user_id", "expires_at"),
    "transactions": ("user_id", "transaction_id", "timestamp", "type", "amount_vnd",
                     "category", "is_internal_transfer", "note"),
    "budgets": ("user_id", "monthly_income_vnd", "essential_expense_vnd",
                "discretionary_expense_vnd", "target_vnd", "current_savings_vnd", "updated_at"),
    "anomaly_feedback": ("user_id", "transaction_id", "model_version",
                         "is_confirmed_anomaly", "created_at"),
}


def incomplete_database(path, table, column=None):
    """A v1 file with all table names, but one missing column (or whole table)."""
    with closing(sqlite3.connect(path)) as conn, conn:
        for name, columns in SCHEMA_V1_COLUMNS.items():
            if name == table and column is None:
                continue
            fields = [f'"{field}" TEXT' for field in columns if (name, field) != (table, column)]
            conn.execute(f'CREATE TABLE "{name}" ({", ".join(fields)})')
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    return Database(path)


def run_db_cli(db_path, *args):
    return subprocess.run(
        [sys.executable, "-m", "finance_api", "--db-path", str(db_path), *args],
        cwd=db_path.parent, capture_output=True, text=True, timeout=20,
    )


@pytest.mark.parametrize("table,column", [
    (table, column) for table, columns in SCHEMA_V1_COLUMNS.items() for column in columns
])
def test_review_schema_rejects_every_missing_column(tmp_path, table, column):
    db = incomplete_database(tmp_path / "incomplete.sqlite3", table, column)
    before = db.path.read_bytes()
    with pytest.raises(ValueError, match=rf"{table}.*{column}"):
        db.validate()
    assert db.path.read_bytes() == before


@pytest.mark.parametrize("table", SCHEMA_V1_COLUMNS)
def test_review_schema_rejects_missing_table(tmp_path, table):
    db = incomplete_database(tmp_path / "incomplete.sqlite3", table)
    with pytest.raises(ValueError, match=rf"missing table.*{table}"):
        db.validate()


@pytest.mark.parametrize("table,column", [
    ("users", "password_hash"), ("users", "demo_dataset_id"),
    ("users", "demo_dataset_version"), ("users", "demo_forecast_as_of_date"),
    ("sessions", "expires_at"), ("transactions", "amount_vnd"),
    ("budgets", "target_vnd"), ("anomaly_feedback", "model_version"),
    ("transactions", None),
])
def test_review_schema_blocks_cli_and_startup(tmp_path, table, column):
    from fastapi.testclient import TestClient
    from finance_api.app import create_app

    db = incomplete_database(tmp_path / "incomplete.sqlite3", table, column)
    before = db.path.read_bytes()
    reply = run_db_cli(db.path, "init-db")
    assert reply.returncode == 1
    assert "Command failed:" in reply.stderr and table in reply.stderr
    assert column is None or column in reply.stderr
    assert "DB schema ready" not in reply.stdout and "Traceback" not in reply.stderr
    with pytest.raises(ValueError, match=table):
        with TestClient(create_app(db.path)):
            pytest.fail("An invalid database must not finish application startup")
    assert db.path.read_bytes() == before


@pytest.mark.parametrize("case,line", [("header", 1), ("data", 2), ("after_multiline", 4)])
def test_review_seed_csv_syntax_is_a_clean_atomic_cli_failure(empty_db, snapshot, case, line):
    doc = json.loads(snapshot.read_text(encoding="utf-8"))
    csv_path = snapshot.with_name(doc["csv"]["path"])
    source = csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8")))
    fields, first_row = source.fieldnames, next(source)
    output = io.StringIO(newline="")
    if case != "header":
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        if case == "after_multiline":
            first_row["note"] = "line one\nline two"
            writer.writerow(first_row)
    raw = (output.getvalue() + '"unterminated\n').encode("utf-8")
    csv_path.write_bytes(raw)
    rewrite_manifest(snapshot, lambda d: d["csv"].update(sha256=hashlib.sha256(raw).hexdigest()))

    expected = f"Demo seed CSV syntax error at physical line {line}"
    with pytest.raises(ValueError, match=expected):
        load_snapshot(snapshot)
    reply = run_db_cli(empty_db.path, "seed-demo", "--manifest", str(snapshot))
    assert reply.returncode == 1
    assert "Command failed:" in reply.stderr and expected in reply.stderr
    assert "Traceback" not in reply.stderr
    assert all(value == 0 for value in counts(empty_db).values())


def test_review_seed_accepts_valid_multiline_csv(empty_db, snapshot):
    rewrite_csv(snapshot, lambda rows: rows[0].update(note="line one\nline two"))
    _, rows = load_snapshot(snapshot)
    assert len(rows) == 1191 and rows[0].note == "line one\nline two"
    assert seed_demo(empty_db, snapshot) == 1191


@pytest.mark.parametrize("existing", [False, True])
def test_review_cli_distinguishes_missing_and_invalid_database(tmp_path, existing):
    path = tmp_path / "demo.sqlite3"
    original = b"This existing file is not a SQLite database."
    if existing:
        path.write_bytes(original)
    reply = run_db_cli(path, "serve")
    assert reply.returncode == 1 and "Command failed:" in reply.stderr
    assert "Traceback" not in reply.stderr
    if existing:
        assert "SQLITE_NOTADB" in reply.stderr
        assert "init-db" not in reply.stderr
        assert path.read_bytes() == original
    else:
        assert "init-db" in reply.stderr
        assert not path.exists()


def test_review_locked_database_reports_sqlite_cause(empty_db, monkeypatch):
    original_connect = sqlite3.connect
    with closing(original_connect(empty_db.path)) as locker:
        locker.execute("BEGIN EXCLUSIVE")
        def fast_connect(*args, **kwargs):
            return original_connect(*args, **{**kwargs, "timeout": 0.02})
        monkeypatch.setattr(sqlite3, "connect", fast_connect)
        with pytest.raises(ValueError, match="SQLITE_BUSY.*locked") as caught:
            empty_db.validate()
        assert "init-db" not in str(caught.value)
        locker.rollback()
    empty_db.validate()


def test_review_database_access_denied_is_not_missing(empty_db, monkeypatch):
    original_stat = Path.stat
    def denied_stat(path, *args, **kwargs):
        if path == empty_db.path:
            raise PermissionError("permission denied")
        return original_stat(path, *args, **kwargs)
    monkeypatch.setattr(Path, "stat", denied_stat)
    with pytest.raises(ValueError, match="PermissionError.*permission denied") as caught:
        empty_db.validate()
    assert "init-db" not in str(caught.value)
