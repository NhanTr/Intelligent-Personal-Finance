"""SQLite migration and connections; schema changes never discard existing data."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from collections.abc import Iterator


SCHEMA_VERSION = 10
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
REQUIRED_COLUMNS.update({
    "wallets": {"wallet_id", "user_id", "kind", "opening_balance_vnd", "opening_at"},
    "sepay_connections": {"connection_id", "user_id", "token_cipher", "secret_cipher", "status"},
    "bank_accounts": {"provider_id", "connection_id", "wallet_id"},
    "transaction_details": {"user_id", "transaction_id", "source", "wallet_id", "provider_transaction_id"},
    "webhook_inbox": {"connection_id", "event_id", "received_at"},
    "sync_jobs": {"connection_id", "requested", "completed", "next_attempt"},
    "balance_checkpoints": {"checkpoint_id", "wallet_id", "amount_vnd", "as_of", "reason"},
    "category_rules": {"rule_id", "user_id", "keyword", "category"},
    "ledger_revisions": {"user_id", "revision"},
    "transaction_audit": {"audit_id", "user_id", "transaction_id", "before_json", "after_json"},
})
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

MIGRATION_2 = (
    """CREATE TABLE wallets (
        wallet_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id),
        name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('cash','bank')),
        bank_code TEXT, account_number TEXT, opening_balance_vnd INTEGER, opening_at TEXT,
        active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)), created_at TEXT NOT NULL,
        UNIQUE(user_id,wallet_id),
        CHECK((opening_balance_vnd IS NULL) = (opening_at IS NULL)),
        CHECK(opening_balance_vnd IS NULL OR (typeof(opening_balance_vnd)='integer'
            AND opening_balance_vnd BETWEEN 0 AND 9007199254740991)))""",
    "CREATE UNIQUE INDEX one_cash_wallet ON wallets(user_id) WHERE kind='cash'",
    """CREATE TABLE sepay_connections (
        connection_id TEXT PRIMARY KEY, user_id TEXT NOT NULL UNIQUE REFERENCES users(user_id),
        environment TEXT NOT NULL CHECK(environment IN ('live','sandbox')),
        token_cipher TEXT, secret_cipher TEXT, status TEXT NOT NULL,
        public_url TEXT, webhook_verified_at TEXT, last_sync_at TEXT, last_error TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE bank_accounts (
        connection_id TEXT NOT NULL REFERENCES sepay_connections(connection_id),
        provider_id TEXT NOT NULL, environment TEXT NOT NULL,
        bank_code TEXT NOT NULL, account_number TEXT NOT NULL, name TEXT NOT NULL,
        wallet_id TEXT REFERENCES wallets(wallet_id), available INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY(connection_id,provider_id), UNIQUE(environment,provider_id))""",
    """CREATE TABLE transaction_details (
        user_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
        source TEXT NOT NULL CHECK(source IN ('cash','sepay','legacy')),
        wallet_id TEXT, provider_transaction_id TEXT, provider_content TEXT,
        provider_reference TEXT, provider_accumulated INTEGER,
        classification_source TEXT NOT NULL DEFAULT 'manual',
        needs_review INTEGER NOT NULL DEFAULT 0 CHECK(needs_review IN (0,1)),
        transfer_id TEXT, PRIMARY KEY(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE,
        FOREIGN KEY(user_id,wallet_id) REFERENCES wallets(user_id,wallet_id),
        UNIQUE(wallet_id,provider_transaction_id))""",
    """CREATE TABLE webhook_inbox (
        connection_id TEXT NOT NULL REFERENCES sepay_connections(connection_id),
        event_id INTEGER NOT NULL, received_at TEXT NOT NULL, body_cipher TEXT NOT NULL,
        PRIMARY KEY(connection_id,event_id))""",
    """CREATE TABLE sync_jobs (
        connection_id TEXT PRIMARY KEY REFERENCES sepay_connections(connection_id),
        requested INTEGER NOT NULL DEFAULT 1, completed INTEGER NOT NULL DEFAULT 0,
        attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0)""",
    """CREATE TABLE balance_checkpoints (
        checkpoint_id TEXT PRIMARY KEY, wallet_id TEXT NOT NULL REFERENCES wallets(wallet_id),
        amount_vnd INTEGER NOT NULL, as_of TEXT NOT NULL, reason TEXT NOT NULL,
        created_at TEXT NOT NULL)""",
    """CREATE TABLE category_rules (
        rule_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(user_id),
        keyword TEXT NOT NULL, category TEXT NOT NULL, type TEXT,
        UNIQUE(user_id,keyword,type))""",
    """CREATE TABLE transaction_audit (
        audit_id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
        before_json TEXT NOT NULL, after_json TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE ledger_revisions (
        user_id TEXT PRIMARY KEY REFERENCES users(user_id), revision INTEGER NOT NULL DEFAULT 0)""",
    *(f"""CREATE TRIGGER revision_{table}_{event.lower()} AFTER {event} ON {table}
        BEGIN INSERT INTO ledger_revisions(user_id,revision) VALUES ({ref}.user_id,1)
        ON CONFLICT(user_id) DO UPDATE SET revision=revision+1; END"""
      for table in ('transactions','transaction_details')
      for event, ref in (('INSERT','NEW'),('UPDATE','NEW'),('DELETE','OLD'))),
)


MIGRATION_3 = (
    """CREATE TABLE user_profiles (
        user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
        display_name TEXT, email TEXT, password_enabled INTEGER NOT NULL DEFAULT 1,
        tracking_mode TEXT CHECK(tracking_mode IN ('cash','bank','both')),
        dismissed INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE oauth_identities (
        provider TEXT NOT NULL, subject TEXT NOT NULL,
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        PRIMARY KEY(provider,subject), UNIQUE(provider,user_id))""",
    """CREATE TABLE oauth_flows (
        state_hash TEXT PRIMARY KEY, browser_hash TEXT NOT NULL, nonce TEXT NOT NULL,
        verifier TEXT NOT NULL, expires_at TEXT NOT NULL,
        user_id TEXT REFERENCES users(user_id), session_hash TEXT)""",
    """CREATE TABLE web_sessions (
        token_hash TEXT PRIMARY KEY REFERENCES sessions(token_hash) ON DELETE CASCADE,
        csrf_token TEXT NOT NULL)""",
    "ALTER TABLE bank_accounts ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'",
    "ALTER TABLE bank_accounts ADD COLUMN last_attempt_at TEXT",
    "ALTER TABLE bank_accounts ADD COLUMN last_success_at TEXT",
    "ALTER TABLE bank_accounts ADD COLUMN last_transaction_at TEXT",
    "ALTER TABLE bank_accounts ADD COLUMN sync_error TEXT",
    "ALTER TABLE sync_jobs ADD COLUMN running INTEGER NOT NULL DEFAULT 0",
)
REQUIRED_COLUMNS.update({
    "user_profiles": {"user_id", "password_enabled", "tracking_mode", "dismissed"},
    "oauth_identities": {"provider", "subject", "user_id"},
    "oauth_flows": {"state_hash", "browser_hash", "nonce", "verifier", "expires_at"},
    "web_sessions": {"token_hash", "csrf_token"},
})
REQUIRED_COLUMNS["bank_accounts"].update({"metadata_json", "last_attempt_at", "last_success_at", "last_transaction_at", "sync_error"})
REQUIRED_COLUMNS["sync_jobs"].add("running")


MIGRATION_4 = (
    """CREATE TABLE custom_categories (
        user_id TEXT NOT NULL REFERENCES users(user_id), category_id TEXT NOT NULL,
        name TEXT NOT NULL, normalized_name TEXT NOT NULL, category TEXT NOT NULL,
        type TEXT NOT NULL CHECK(type IN ('income','expense')), icon TEXT NOT NULL, color TEXT NOT NULL,
        archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
        PRIMARY KEY(user_id,category_id), UNIQUE(user_id,type,normalized_name))""",
    """CREATE TABLE transaction_categories (
        user_id TEXT NOT NULL, transaction_id TEXT NOT NULL, custom_category_id TEXT NOT NULL,
        PRIMARY KEY(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE,
        FOREIGN KEY(user_id,custom_category_id) REFERENCES custom_categories(user_id,category_id))""",
    "ALTER TABLE category_rules ADD COLUMN custom_category_id TEXT",
    *(f"""CREATE TRIGGER revision_{table}_{event.lower()} AFTER {event} ON {table}
        BEGIN INSERT INTO ledger_revisions(user_id,revision) VALUES ({ref}.user_id,1)
        ON CONFLICT(user_id) DO UPDATE SET revision=revision+1; END"""
      for table in ('custom_categories','transaction_categories')
      for event, ref in (('INSERT','NEW'),('UPDATE','NEW'),('DELETE','OLD'))),
)
REQUIRED_COLUMNS['custom_categories'] = {'user_id','category_id','name','category','type','archived'}
REQUIRED_COLUMNS['transaction_categories'] = {'user_id','transaction_id','custom_category_id'}
REQUIRED_COLUMNS['category_rules'].add('custom_category_id')


MIGRATION_5 = (
    """CREATE TABLE classification_predictions (
        user_id TEXT NOT NULL, transaction_id TEXT NOT NULL, input_text TEXT NOT NULL,
        type TEXT NOT NULL, result_json TEXT NOT NULL, PRIMARY KEY(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE)""",
    """CREATE TABLE classification_feedback (
        user_id TEXT NOT NULL, transaction_id TEXT NOT NULL, content TEXT NOT NULL,
        type TEXT NOT NULL, category TEXT NOT NULL, model_version TEXT, confirmed_at TEXT NOT NULL,
        PRIMARY KEY(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE)""",
)
REQUIRED_COLUMNS['classification_predictions'] = {'user_id','transaction_id','input_text','type','result_json'}
REQUIRED_COLUMNS['classification_feedback'] = {'user_id','transaction_id','content','type','category','model_version','confirmed_at'}


MIGRATION_6 = (
    # Forecasts issued to a person, later matched with what was really spent.
    """CREATE TABLE forecast_log (
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        as_of_date TEXT NOT NULL, model_version TEXT NOT NULL,
        stage TEXT NOT NULL CHECK(stage IN ('early','full')), history_days INTEGER NOT NULL,
        history_source TEXT NOT NULL CHECK(history_source IN ('confirmed','estimated')),
        usual_week_vnd REAL NOT NULL, model_vnd REAL NOT NULL, predicted_vnd REAL NOT NULL,
        low_vnd REAL NOT NULL, high_vnd REAL NOT NULL, method TEXT NOT NULL, correction_factor REAL NOT NULL,
        actual_vnd REAL, rating TEXT CHECK(rating IN ('reasonable','too_high','too_low')), reason TEXT,
        feedback_at TEXT, created_at TEXT NOT NULL,
        PRIMARY KEY(user_id,as_of_date,model_version))""",
)
REQUIRED_COLUMNS['forecast_log'] = {'user_id','as_of_date','model_version','stage','history_days','history_source',
    'usual_week_vnd','model_vnd','predicted_vnd','low_vnd','high_vnd','method','correction_factor','actual_vnd',
    'rating','reason','feedback_at','created_at'}


MIGRATION_7 = (
    # The owner's answer to "is this a monthly bill?", kept by wording and rough amount.
    """CREATE TABLE recurring_decisions (
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        bill_key TEXT NOT NULL, amount_vnd INTEGER NOT NULL CHECK(amount_vnd>0),
        confirmed INTEGER NOT NULL CHECK(confirmed IN (0,1)), decided_at TEXT NOT NULL,
        PRIMARY KEY(user_id,bill_key,amount_vnd))""",
)
REQUIRED_COLUMNS['recurring_decisions'] = {'user_id','bill_key','amount_vnd','confirmed','decided_at'}


MIGRATION_8 = (
    # What the app expected for the month on each day, later compared with the finished month.
    """CREATE TABLE month_outlook_log (
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        as_of_date TEXT NOT NULL, model_version TEXT NOT NULL,
        budget_vnd INTEGER NOT NULL CHECK(budget_vnd>0), spent_vnd INTEGER NOT NULL,
        predicted_vnd INTEGER NOT NULL, low_vnd INTEGER NOT NULL, high_vnd INTEGER NOT NULL,
        chance_over REAL, level TEXT NOT NULL CHECK(level IN ('over','likely','watch','unsure','unlikely')),
        created_at TEXT NOT NULL, PRIMARY KEY(user_id,as_of_date))""",
)
REQUIRED_COLUMNS['month_outlook_log'] = {'user_id','as_of_date','model_version','budget_vnd','spent_vnd','predicted_vnd',
    'low_vnd','high_vnd','chance_over','level','created_at'}
MIGRATION_9 = (
    # What the owner said a sentence means, without accents, amounts and dates. Used for this account only.
    '''CREATE TABLE assistant_examples (
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        sentence TEXT NOT NULL, meaning TEXT NOT NULL, taught_at TEXT NOT NULL, PRIMARY KEY(user_id,sentence))''',
    # How often a question was understood at once. The sentence itself is not kept.
    '''CREATE TABLE assistant_questions (
        question_id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE, asked_at TEXT NOT NULL, meaning TEXT,
        source TEXT NOT NULL CHECK(source IN ('shared','personal','memory')),
        outcome TEXT NOT NULL CHECK(outcome IN ('direct','asked','corrected')))''',
    "CREATE INDEX assistant_questions_owner ON assistant_questions(user_id,asked_at)",
)
REQUIRED_COLUMNS['assistant_examples'] = {'user_id','sentence','meaning','taught_at'}
REQUIRED_COLUMNS['assistant_questions'] = {'question_id','user_id','asked_at','meaning','source','outcome'}


# F4.1. A bank expense asks for a risk check in the same commit that stores it, so a crash cannot lose one.
ASK_RISK_CHECK = """INSERT INTO transaction_risk_jobs(user_id,transaction_id) VALUES (NEW.user_id,NEW.transaction_id)
    ON CONFLICT(user_id,transaction_id) DO UPDATE SET requested=requested+1,attempts=0,next_attempt=0,state='pending'"""
MIGRATION_10 = (
    '''CREATE TABLE transaction_risk_assessments (
        assessment_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
        risk_score INTEGER NOT NULL CHECK(risk_score BETWEEN 0 AND 100),
        raw_risk_score INTEGER NOT NULL CHECK(raw_risk_score BETWEEN 0 AND 100),
        risk_level TEXT NOT NULL CHECK(risk_level IN ('LOW','MEDIUM','HIGH','CRITICAL')),
        personalization_applied INTEGER NOT NULL CHECK(personalization_applied IN (0,1)), personalization_reason TEXT,
        detection_mode TEXT NOT NULL CHECK(detection_mode IN ('hybrid','rules_only')),
        anomaly_score REAL, anomaly_threshold REAL, is_ml_anomaly INTEGER CHECK(is_ml_anomaly IN (0,1)),
        triggered_rules_json TEXT NOT NULL, evidence_json TEXT NOT NULL, reasons_json TEXT NOT NULL,
        model_version TEXT, risk_policy_version TEXT NOT NULL,
        excluded INTEGER NOT NULL CHECK(excluded IN (0,1)), is_history INTEGER NOT NULL CHECK(is_history IN (0,1)),
        assessed_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE)''',
    '''CREATE TABLE transaction_risk_alerts (
        alert_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, transaction_id TEXT NOT NULL,
        assessment_id TEXT NOT NULL REFERENCES transaction_risk_assessments(assessment_id) ON DELETE CASCADE,
        status TEXT NOT NULL CHECK(status IN ('UNREAD','READ','CONFIRMED_LEGITIMATE','REPORTED_UNAUTHORIZED')),
        created_at TEXT NOT NULL, read_at TEXT, resolved_at TEXT, UNIQUE(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE)''',
    "CREATE INDEX risk_alerts_owner ON transaction_risk_alerts(user_id,status,created_at)",
    '''CREATE TABLE transaction_risk_feedback (
        feedback_id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
        alert_id TEXT NOT NULL UNIQUE REFERENCES transaction_risk_alerts(alert_id) ON DELETE CASCADE,
        transaction_id TEXT NOT NULL,
        feedback_type TEXT NOT NULL CHECK(feedback_type IN ('CONFIRMED_LEGITIMATE','REPORTED_UNAUTHORIZED')),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE)''',
    "CREATE INDEX risk_feedback_owner ON transaction_risk_feedback(user_id,transaction_id)",
    '''CREATE TABLE transaction_risk_jobs (
        user_id TEXT NOT NULL, transaction_id TEXT NOT NULL, requested INTEGER NOT NULL DEFAULT 1,
        is_history INTEGER NOT NULL DEFAULT 0 CHECK(is_history IN (0,1)),
        state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','failed')),
        attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0, last_error TEXT,
        PRIMARY KEY(user_id,transaction_id),
        FOREIGN KEY(user_id,transaction_id) REFERENCES transactions(user_id,transaction_id) ON DELETE CASCADE)''',
    "CREATE INDEX risk_jobs_due ON transaction_risk_jobs(state,next_attempt)",
    f'''CREATE TRIGGER risk_job_bank_expense AFTER INSERT ON transaction_details
        WHEN NEW.source='sepay' AND EXISTS(SELECT 1 FROM transactions t WHERE t.user_id=NEW.user_id
            AND t.transaction_id=NEW.transaction_id AND t.type='expense')
        BEGIN {ASK_RISK_CHECK}; END''',
    f'''CREATE TRIGGER risk_job_transfer_changed AFTER UPDATE OF transfer_id,classification_source ON transaction_details
        WHEN NEW.source='sepay' AND (OLD.transfer_id IS NOT NEW.transfer_id OR OLD.classification_source<>NEW.classification_source)
            AND EXISTS(SELECT 1 FROM transactions t WHERE t.user_id=NEW.user_id
            AND t.transaction_id=NEW.transaction_id AND t.type='expense')
        BEGIN {ASK_RISK_CHECK}; END''',
    f'''CREATE TRIGGER risk_job_category_changed AFTER UPDATE OF category,is_internal_transfer ON transactions
        WHEN NEW.type='expense' AND (OLD.category<>NEW.category OR OLD.is_internal_transfer<>NEW.is_internal_transfer)
            AND EXISTS(SELECT 1 FROM transaction_details d WHERE d.user_id=NEW.user_id
            AND d.transaction_id=NEW.transaction_id AND d.source='sepay')
        BEGIN {ASK_RISK_CHECK}; END''',
    # Payments stored before this version are checked quietly and never raise an alert.
    '''INSERT INTO transaction_risk_jobs(user_id,transaction_id,is_history)
        SELECT t.user_id,t.transaction_id,1 FROM transactions t JOIN transaction_details d USING(user_id,transaction_id)
        WHERE d.source='sepay' AND t.type='expense' ''',
)
REQUIRED_COLUMNS['transaction_risk_assessments'] = {'assessment_id','user_id','transaction_id','risk_score','raw_risk_score',
    'risk_level','personalization_applied','personalization_reason','detection_mode','anomaly_score','anomaly_threshold',
    'is_ml_anomaly','triggered_rules_json','evidence_json','reasons_json','model_version','risk_policy_version','excluded',
    'is_history','assessed_at','updated_at'}
REQUIRED_COLUMNS['transaction_risk_alerts'] = {'alert_id','user_id','transaction_id','assessment_id','status','created_at','read_at','resolved_at'}
REQUIRED_COLUMNS['transaction_risk_feedback'] = {'feedback_id','user_id','alert_id','transaction_id','feedback_type','created_at','updated_at'}
REQUIRED_COLUMNS['transaction_risk_jobs'] = {'user_id','transaction_id','requested','is_history','state','attempts','next_attempt','last_error'}


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.classifier = None
        # Set by the app when F4.1 is on, so other screens know a payment is already asked about there.
        self.risk_enabled = False

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        # mode=rw prevents an accidental empty DB when init-db has not been run.
        conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=rw", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        from .wallets import normalize
        conn.create_function("normalize_text", 1, lambda v: normalize(v or ""), deterministic=True)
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
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == SCHEMA_VERSION:
                self.validate()
                return
            if 0 < version < SCHEMA_VERSION:
                # SQLite backup includes committed WAL data; never overwrite an earlier backup.
                from datetime import datetime, timezone
                stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
                backup_path = self.path.with_name(self.path.name + f'.v{version}-{stamp}.bak')
                with sqlite3.connect(backup_path) as backup:
                    conn.backup(backup)
            conn.execute("BEGIN IMMEDIATE")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError("DB schema is newer than this application")
            if version == 0:
                for statement in MIGRATION_1:
                    conn.execute(statement)
            if version < 2:
                for statement in MIGRATION_2:
                    conn.execute(statement)
            if version < 3:
                for statement in MIGRATION_3:
                    conn.execute(statement)
            if version < 4:
                for statement in MIGRATION_4:
                    conn.execute(statement)
            if version < 5:
                for statement in MIGRATION_5:
                    conn.execute(statement)
            if version < 6:
                for statement in MIGRATION_6:
                    conn.execute(statement)
            if version < 7:
                for statement in MIGRATION_7:
                    conn.execute(statement)
            if version < 8:
                for statement in MIGRATION_8:
                    conn.execute(statement)
            if version < 9:
                for statement in MIGRATION_9:
                    conn.execute(statement)
            if version < 10:
                for statement in MIGRATION_10:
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
