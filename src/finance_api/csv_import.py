"""Canonical CSV validation and atomic, owner-scoped SQLite imports (K2-03)."""

import csv
from dataclasses import dataclass
import io
import re
import sqlite3
from typing import Annotated

from pydantic import ConfigDict, Field, TypeAdapter, ValidationError

from finance_ml.schema import CANONICAL_CATEGORIES
from .db import Database
from .models import SeedTransaction, StrictModel
from .repository import CurrentUser


MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 10_000
# _csv exposes only a process-wide cell limit; every upload is bounded first.
csv.field_size_limit(max(csv.field_size_limit(), MAX_CSV_BYTES))
REQUIRED_COLUMNS = {"transaction_id", "timestamp", "type", "amount_vnd", "category", "is_internal_transfer"}
OPTIONAL_COLUMNS = {"user_id", "note"}
MONEY_PATTERN = re.compile(r"[0-9]+(?:\.0+)?")
FIELD_ADAPTERS = {
    name: TypeAdapter(Annotated[field.annotation, *field.metadata] if field.metadata else field.annotation,
                      config=ConfigDict(strict=True))
    for name, field in SeedTransaction.model_fields.items()
}


class CsvIssue(StrictModel):
    line: int = Field(ge=1)
    field: str
    code: str
    message: str


class CsvImportResult(StrictModel):
    accepted: int = Field(ge=0, le=MAX_CSV_ROWS)
    errors: list[CsvIssue]
    warnings: list[CsvIssue]


def issue(line: int, field: str, message: str, code: str = "VALIDATION_ERROR") -> dict:
    return {"line": line, "field": field, "code": code, "message": message}


class CsvRejected(Exception):
    def __init__(self, errors: list[dict], warnings: list[dict] | None = None, status: int = 422):
        self.status = status
        self.result = {"accepted": 0, "errors": sorted(errors, key=lambda e: (e["line"], e["field"], e["code"])),
                       "warnings": warnings or []}


class CsvTooLarge(Exception):
    """The file exceeds the byte or data-row limit."""


@dataclass(frozen=True)
class ImportRow:
    line: int
    transaction: SeedTransaction


def csv_money(value: str) -> int:
    if MONEY_PATTERN.fullmatch(value) is None:
        raise ValueError("Tiền phải là số nguyên VND dương, không phân cách hoặc số mũ.")
    digits = value.partition(".")[0].lstrip("0")
    # Bound the significant digits before int(), even for hostile long cells.
    if not digits or len(digits) > 16 or (len(digits) == 16 and digits > "9007199254740991"):
        raise ValueError("Tiền phải từ 1 đến 9007199254740991 VND.")
    return int(digits)


def validate_row(raw: dict, owner: str, line: int) -> tuple[SeedTransaction | None, list[dict]]:
    errors, values = [], {"user_id": owner}
    for field in ("transaction_id", "timestamp", "type", "amount_vnd", "category", "is_internal_transfer", "note"):
        value = raw.get(field)
        try:
            if field == "amount_vnd":
                value = csv_money(value)
            elif field == "is_internal_transfer":
                if value not in ("true", "false", "True", "False"):
                    raise ValueError("Chỉ nhận true/false/True/False.")
                value = value.lower() == "true"
            elif field == "timestamp":
                # This shared validator checks original precision before datetime parses it.
                value = SeedTransaction.normalize_timestamp(value)
            elif field == "category" and value not in CANONICAL_CATEGORIES:
                raise ValueError("Danh mục không thuộc danh sách canonical.")
            elif field == "note":
                value = value or None
            values[field] = FIELD_ADAPTERS[field].validate_python(value)
        except (ValueError, OverflowError) as exc:
            message = str(exc) if not isinstance(exc, ValidationError) else "Trường không hợp lệ theo contract."
            errors.append(issue(line, field, message))
    if "category" in values and "is_internal_transfer" in values:
        if values["is_internal_transfer"] != (values["category"] == "transfer"):
            errors.append(issue(line, "is_internal_transfer", "Cờ chuyển nội bộ phải khớp danh mục transfer."))
    if errors:
        return None, errors
    return SeedTransaction.model_validate(values), []


def parse_csv(raw: bytes, owner: str) -> tuple[list[ImportRow], list[dict], list[dict], dict[str, list[int]]]:
    if len(raw) > MAX_CSV_BYTES:
        raise CsvTooLarge()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvRejected([issue(1, "file", "File phải dùng UTF-8.")]) from None
    stream = io.StringIO(text, newline="")
    header_line = stream.readline()
    try:
        header = next(csv.reader([header_line], strict=True))
    except (csv.Error, StopIteration):
        raise CsvRejected([issue(1, "file", "Header CSV không hợp lệ.")]) from None
    if (not header or len(header) != len(set(header)) or not REQUIRED_COLUMNS <= set(header)
            or set(header) - REQUIRED_COLUMNS - OPTIONAL_COLUMNS):
        raise CsvRejected([issue(1, "file", "Thiếu, thừa hoặc lặp cột CSV canonical.")])

    rows, errors, warnings, ids = [], [], [], {}
    count = 0
    for line, physical_line in enumerate(stream, start=2):
        count += 1
        if count > MAX_CSV_ROWS:
            raise CsvTooLarge()
        try:
            cells = next(csv.reader([physical_line], strict=True))
        except csv.Error:
            errors.append(issue(line, "file", "CSV sai cú pháp hoặc có newline trong ô."))
            continue
        if len(cells) != len(header):
            errors.append(issue(line, "file", "Số ô không khớp header hoặc dòng rỗng."))
            continue
        row = dict(zip(header, cells))
        if "user_id" in row and row["user_id"] != owner:
            warnings.append(issue(line, "user_id", "Bỏ qua user_id trong file; chủ sở hữu lấy từ phiên.", "USER_ID_IGNORED"))
        try:
            ident = FIELD_ADAPTERS["transaction_id"].validate_python(row["transaction_id"])
            ids.setdefault(ident, []).append(line)
        except ValidationError:
            pass  # validate_row reports the field error alongside the other fields.
        transaction, row_errors = validate_row(row, owner, line)
        errors.extend(row_errors)
        if transaction is not None:
            rows.append(ImportRow(line, transaction))
    if count == 0:
        errors.append(issue(1, "file", "File không có dòng dữ liệu."))
    return rows, errors, warnings, ids


class CsvImporter:
    def __init__(self, db: Database, owner: CurrentUser):
        self.db, self.owner = db, owner

    def existing_ids(self, ids: list[str]) -> set[str]:
        existing = set()
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN")
            for offset in range(0, len(ids), 500):
                batch = ids[offset:offset + 500]
                placeholders = ",".join("?" for _ in batch)
                existing.update(row[0] for row in conn.execute(
                    f"SELECT transaction_id FROM transactions WHERE user_id=? AND transaction_id IN ({placeholders})",
                    [self.owner.user_id, *batch]))
        return existing

    def import_bytes(self, raw: bytes) -> dict:
        rows, errors, warnings, ids = parse_csv(raw, self.owner.user_id)
        existing = self.existing_ids(list(ids))
        for ident, lines in ids.items():
            if len(lines) > 1 or ident in existing:
                errors.extend(issue(line, "transaction_id", "Mã giao dịch bị trùng trong file hoặc dữ liệu đã lưu.",
                                    "DUPLICATE_TRANSACTION") for line in lines)
        if errors:
            raise CsvRejected(errors, warnings)
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for row in rows:
                tx = row.transaction
                try:
                    conn.execute("""INSERT INTO transactions
                        (user_id,transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer,note)
                        VALUES (?,?,?,?,?,?,?,?)""", (self.owner.user_id, tx.transaction_id, tx.timestamp,
                        tx.type, tx.amount_vnd, tx.category, int(tx.is_internal_transfer), tx.note))
                except sqlite3.IntegrityError as exc:
                    if exc.sqlite_errorcode in (sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY, sqlite3.SQLITE_CONSTRAINT_UNIQUE):
                        raise CsvRejected([issue(row.line, "transaction_id", "Mã giao dịch vừa được lưu bởi yêu cầu khác.",
                                                "DUPLICATE_TRANSACTION")], warnings, status=409) from None
                    raise
        return {"accepted": len(rows), "errors": [], "warnings": warnings}
