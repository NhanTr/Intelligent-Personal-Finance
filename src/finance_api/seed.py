"""Explicit trusted demo seed; validate everything before one atomic DB write."""

import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import re

from pydantic import Field, model_validator

from .db import Database
from .models import SeedTransaction, StrictModel
from .security import hash_password, verify_password


DEMO_USERS = {"user_001", "user_002", "user_003"}
QA_USERS = ("qa_a", "qa_b")
QA_PASSWORD = "123456789123"
COLUMNS = ["transaction_id", "user_id", "timestamp", "type", "amount_vnd", "category", "is_internal_transfer", "note"]


class Source(StrictModel):
    generator: str
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    generator_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    config_path: str
    config_hash: str = Field(pattern=r"^[a-f0-9]{16}$")
    seed: int


class CsvMetadata(StrictModel):
    path: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    encoding: str
    line_ending: str
    transaction_count: int = Field(gt=0)


class Profile(StrictModel):
    user_id: str
    tracking_start_date: date
    tracking_end_date: date
    transaction_count: int = Field(gt=0)


class Manifest(StrictModel):
    manifest_version: str
    dataset_id: str = Field(min_length=1)
    dataset_version: str = Field(min_length=1)
    source_type: str
    source: Source
    timezone: str
    currency_unit: str
    csv: CsvMetadata
    profiles: list[Profile]
    forecast_as_of_date: date
    forecast_start_date: date
    forecast_end_date: date
    final_test_start_date: date
    usage: str

    @model_validator(mode="after")
    def verify_metadata(self) -> "Manifest":
        if (self.manifest_version, self.source_type, self.timezone, self.currency_unit) != (
            "1.0.0", "synthetic", "Asia/Ho_Chi_Minh", "VND"
        ):
            raise ValueError("Unsupported demo metadata")
        if self.source.generator != "finance_ml.data.synthetic.generate_synthetic_dataset":
            raise ValueError("Unsupported demo source")
        if self.csv.encoding != "UTF-8" or self.csv.line_ending != "LF":
            raise ValueError("CSV must use UTF-8/LF")
        # A manifest may name a sibling CSV, never an arbitrary filesystem path.
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.csv", self.csv.path):
            raise ValueError("CSV path must be a sibling filename")
        if len(self.profiles) != 3 or {p.user_id for p in self.profiles} != DEMO_USERS:
            raise ValueError("Exactly the three demo users are required")
        if sum(p.transaction_count for p in self.profiles) != self.csv.transaction_count:
            raise ValueError("Profile counts disagree with total")
        if not (self.forecast_start_date == self.forecast_as_of_date + timedelta(days=1)
                and self.forecast_end_date == self.forecast_as_of_date + timedelta(days=7)
                and self.forecast_end_date < self.final_test_start_date):
            raise ValueError("Forecast horizon must end before the final test")
        for profile in self.profiles:
            if not profile.tracking_start_date <= profile.tracking_end_date == self.forecast_as_of_date:
                raise ValueError("Tracking window does not certify the demo origin")
        return self


def load_snapshot(manifest_path: Path) -> tuple[Manifest, list[SeedTransaction]]:
    manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    raw = manifest_path.with_name(manifest.csv.path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest.csv.sha256:
        raise ValueError("Demo CSV SHA-256 mismatch")
    if b"\r" in raw:
        raise ValueError("CSV must use LF line endings")
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
    profiles = {p.user_id: p for p in manifest.profiles}
    counts = dict.fromkeys(profiles, 0)
    keys = set()
    rows = []
    try:
        if reader.fieldnames != COLUMNS:
            raise ValueError("Unexpected demo CSV columns")
        for line, row in enumerate(reader, start=2):
            if set(row) != set(COLUMNS) or any(v is None for v in row.values()):
                raise ValueError(f"Invalid CSV structure at row {line}")
            if not re.fullmatch(r"[0-9]+", row["amount_vnd"]) or row["is_internal_transfer"] not in ("true", "false"):
                raise ValueError(f"Invalid amount/boolean at row {line}")
            item = SeedTransaction.model_validate({**row, "amount_vnd": int(row["amount_vnd"]),
                "is_internal_transfer": row["is_internal_transfer"] == "true", "note": row["note"] or None})
            key = (item.user_id, item.transaction_id)
            if key in keys or item.user_id not in profiles:
                raise ValueError(f"Duplicate key or unexpected owner at row {line}")
            local_date = datetime.fromisoformat(item.timestamp).date()
            profile = profiles[item.user_id]
            if not profile.tracking_start_date <= local_date <= profile.tracking_end_date:
                raise ValueError(f"Transaction outside confirmed history at row {line}")
            keys.add(key)
            counts[item.user_id] += 1
            rows.append(item)
    except csv.Error as exc:
        # DictReader.line_num is stale when parsing fails, including in headers.
        raise ValueError(f"Demo seed CSV syntax error at physical line {reader.reader.line_num}: {exc}") from exc
    if len(rows) != manifest.csv.transaction_count or any(counts[p.user_id] != p.transaction_count for p in manifest.profiles):
        raise ValueError("CSV counts disagree with manifest")
    return manifest, rows


def seed_demo(db: Database, manifest_path: Path) -> int:
    db.validate()
    manifest, rows = load_snapshot(Path(manifest_path))
    hashes = {p.user_id: hash_password("demo") for p in manifest.profiles}
    created_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    with db.connect() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            for table in ("users", "sessions", "transactions", "budgets", "anomaly_feedback"):
                if conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                    raise ValueError("Demo seed requires an initialized, empty DB; existing data was kept")
            for p in manifest.profiles:
                conn.execute("INSERT INTO users VALUES (?,?,?,?,?,?,?,?)", (
                    p.user_id, hashes[p.user_id], created_at, p.tracking_start_date.isoformat(),
                    p.tracking_end_date.isoformat(), manifest.dataset_id, manifest.dataset_version,
                    manifest.forecast_as_of_date.isoformat(),
                ))
            conn.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?,?,?)", [
                (r.user_id, r.transaction_id, r.timestamp, r.type, r.amount_vnd,
                 r.category, int(r.is_internal_transfer), r.note) for r in rows
            ])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return len(rows)


def seed_qa_accounts(db: Database) -> dict[str, list[str]]:
    """Explicit local demo setup; preserve ledger data and unrelated users."""
    db.validate()
    result: dict[str, list[str]] = {"created": [], "reset": [], "unchanged": []}
    created_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    with db.connect() as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM users WHERE demo_dataset_id IS NOT NULL LIMIT 1").fetchone():
            raise ValueError("Use a separate database for personal QA accounts, not the sample dataset")
        for user_id in QA_USERS:
            existing = conn.execute("SELECT password_hash FROM users WHERE user_id=?", (user_id,)).fetchone()
            if existing is None:
                conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                             (user_id, hash_password(QA_PASSWORD), created_at))
                result["created"].append(user_id)
            else:
                try:
                    matches = verify_password(QA_PASSWORD, existing["password_hash"])
                except (ValueError, TypeError):
                    matches = False
                if matches:
                    result["unchanged"].append(user_id)
                    continue
                conn.execute("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(QA_PASSWORD), user_id))
                conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
                result["reset"].append(user_id)
    return result
