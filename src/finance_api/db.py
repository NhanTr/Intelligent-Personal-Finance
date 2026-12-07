"""SQLite migration and connections; schema changes never discard existing data."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from collections.abc import Iterator


SCHEMA_VERSION = 1
# Presence is required even for nullable columns used by auth/seed/storage.
REQUIRED_COLUMNS = {
    "users": {"user_id", "password_hash", "created_at", "tracking_start_date",
              "tracking_end_date", "demo_dataset_id", "demo_dataset_version",
              "demo_forecast_as_of_date"},
    "sessions": {"token_hash", "user_id", "expires_at"},
    "transactions": {"user_id", "transaction_id", "timestamp", "type", "amount_vnd",
                     "category", "is_internal_transfer", "note"},
    "budgets": {"user_id", "monthly_income_vnd", "essential_expense_vnd",
                "discretionary_expense_vnd", "target_vnd", "current_savings_vnd", "updated_at"},
    "anomaly_feedback": {"user_id", "transaction_id", "model_version",
                         "is_confirmed_anomaly", "created_at"},
}
MIGRATION_1 = (
    """CREATE TABLE users (
        user_id TEXT PRIMARY KEY NOT NULL,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        tracking_start_date TEXT,
        tracking_end_date TEXT,
        demo_dataset_id TEXT,
        demo_dataset_version TEXT,
        demo_forecast_as_of_date TEXT,
        CHECK ((tracking_start_date IS NULL AND tracking_end_date IS NULL) OR
               (tracking_start_date IS NOT NULL AND tracking_end_date IS NOT NULL
                AND tracking_start_date <= tracking_end_date)),
        CHECK ((demo_dataset_id IS NULL AND demo_dataset_version IS NULL AND demo_forecast_as_of_date IS NULL) OR
               (demo_dataset_id IS NOT NULL AND demo_dataset_version IS NOT NULL AND demo_forecast_as_of_date IS NOT NULL
                AND tracking_start_date IS NOT NULL AND tracking_end_date IS NOT NULL
                AND demo_forecast_as_of_date BETWEEN tracking_start_date AND tracking_end_date))
    )""",
    """CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY NOT NULL CHECK(length(token_hash) = 64),
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        expires_at TEXT NOT NULL
    )""",
    """CREATE TABLE transactions (
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        transaction_id TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        type TEXT NOT NULL CHECK(type IN ('income', 'expense')),
        amount_vnd INTEGER NOT NULL CHECK(typeof(amount_vnd) = 'integer' AND amount_vnd BETWEEN 1 AND 9007199254740991),
        category TEXT NOT NULL CHECK(category IN ('food','transport','housing','utilities','shopping','entertainment',
            'health','education','salary','bonus','transfer','other')),
        is_internal_transfer INTEGER NOT NULL CHECK(is_internal_transfer IN (0,1)),
        note TEXT CHECK(note IS NULL OR length(note) <= 2000),
        PRIMARY KEY(user_id, transaction_id),
        CHECK((category = 'transfer') = is_internal_transfer)
    )""",
    """CREATE TABLE budgets (
        user_id TEXT PRIMARY KEY NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        monthly_income_vnd INTEGER NOT NULL CHECK(typeof(monthly_income_vnd) = 'integer' AND monthly_income_vnd BETWEEN 0 AND 9007199254740991),
        essential_expense_vnd INTEGER NOT NULL CHECK(typeof(essential_expense_vnd) = 'integer' AND essential_expense_vnd BETWEEN 0 AND 9007199254740991),
        discretionary_expense_vnd INTEGER NOT NULL CHECK(typeof(discretionary_expense_vnd) = 'integer' AND discretionary_expense_vnd BETWEEN 0 AND 9007199254740991),
        target_vnd INTEGER NOT NULL CHECK(typeof(target_vnd) = 'integer' AND target_vnd BETWEEN 0 AND 9007199254740991),
        current_savings_vnd INTEGER NOT NULL CHECK(typeof(current_savings_vnd) = 'integer' AND current_savings_vnd BETWEEN 0 AND 9007199254740991),
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE anomaly_feedback (
        user_id TEXT NOT NULL,
        transaction_id TEXT NOT NULL,
        model_version TEXT NOT NULL,
        is_confirmed_anomaly INTEGER NOT NULL CHECK(is_confirmed_anomaly IN (0,1)),
        created_at TEXT NOT NULL,
        PRIMARY KEY(user_id, transaction_id, model_version),
        FOREIGN KEY(user_id, transaction_id) REFERENCES transactions(user_id, transaction_id) ON DELETE CASCADE
    )""",
    "CREATE INDEX transactions_owner_time ON transactions(user_id, timestamp DESC, transaction_id)",
    "CREATE INDEX sessions_expiry ON sessions(expires_at)",
)


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        # mode=rw prevents an accidental empty DB when init-db has not been run.
        conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Only the explicit initialization command may create a file.
        conn = sqlite3.connect(self.path, timeout=5)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError("DB schema is newer than this application")
            if version == 0:
                for statement in MIGRATION_1:
                    conn.execute(statement)
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def validate(self) -> None:
        try:
            self.path.stat()
        except FileNotFoundError as exc:
            raise ValueError("DB file does not exist; run python -m finance_api init-db first") from exc
        except OSError as exc:
            raise ValueError(f"DB cannot be accessed ({type(exc).__name__}): {exc}") from exc
        try:
            with self.connect() as conn:
                if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                    raise ValueError("Unsupported DB schema; use the matching application version")
                tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                for table, required in REQUIRED_COLUMNS.items():
                    if table not in tables:
                        raise ValueError(f"DB schema v{SCHEMA_VERSION} is missing table: {table}")
                    columns = {row["name"] for row in conn.execute(f'PRAGMA table_info("{table}")')}
                    missing = required - columns
                    if missing:
                        raise ValueError(f"DB schema v{SCHEMA_VERSION} table {table} is missing columns: "
                                         + ", ".join(sorted(missing)))
        except sqlite3.Error as exc:
            name = getattr(exc, "sqlite_errorname", type(exc).__name__)
            raise ValueError(f"DB cannot be read ({name}): {exc}") from exc
