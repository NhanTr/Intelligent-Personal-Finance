"""Owner-isolated ML snapshots and atomic feedback, using existing schema v1."""

import csv
from datetime import date, datetime, timedelta
from io import StringIO
import sqlite3

import pandas as pd

from finance_ml.data.cleaning import CANONICAL_TX_COLUMNS, clean_transactions
from finance_ml.inference.loader import LoadedBundle
from finance_ml.inference.predictor import detect_anomalies, predict_next_7d
from finance_ml.schema import AnomalyBatchResult, FeedbackRecord, ForecastResult, VN_TZ

from .db import Database
from .ml_models import FeedbackInput, transaction_fingerprint
from .ml_runtime import validate_anomalies, validate_forecast
from .models import Transaction
from .repository import CurrentUser, public_user, transaction_record


class MlError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class InvalidForecastDate(ValueError):
    """The seven-day horizon cannot be represented."""


def history_frame(conn: sqlite3.Connection, user_id: str,
                  period: tuple[date, date] | None = None) -> pd.DataFrame:
    rows = conn.execute("SELECT " + ",".join(CANONICAL_TX_COLUMNS) + " FROM transactions WHERE user_id=? ORDER BY timestamp,transaction_id",
                        (user_id,)).fetchall()
    records = [Transaction.model_validate(transaction_record(row)).model_dump() for row in rows]
    if period is not None:
        start, end = (value.isoformat() for value in period)
        records = [record for record in records if start <= record["timestamp"][:10] <= end]
    frame = pd.DataFrame(records, columns=list(CANONICAL_TX_COLUMNS))
    _, report = clean_transactions(frame)
    if report.dropped_invalid_rows or report.deduplicated_rows:
        raise ValueError("Stored transactions cannot be mapped losslessly to ML input")
    return frame


def owned_record(conn: sqlite3.Connection, user_id: str, transaction_id: str) -> dict:
    row = conn.execute("SELECT * FROM transactions WHERE user_id=? AND transaction_id=?",
                       (user_id, transaction_id)).fetchone()
    if row is None:
        raise MlError(404, "NOT_FOUND", "Không tìm thấy.")
    return Transaction.model_validate(transaction_record(row)).model_dump()


class OwnedMl:
    def __init__(self, db: Database, owner: CurrentUser, bundle: LoadedBundle):
        self.db, self.owner, self.bundle = db, owner, bundle

    def forecast(self, as_of: date) -> ForecastResult:
        try:
            start, end = as_of + timedelta(days=1), as_of + timedelta(days=7)
        except OverflowError as exc:
            raise InvalidForecastDate("Khoảng dự báo vượt miền ngày hỗ trợ.") from exc
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN")
            row = conn.execute("SELECT * FROM users WHERE user_id=?", (self.owner.user_id,)).fetchone()
            if row is None:
                raise MlError(404, "NOT_FOUND", "Không tìm thấy.")
            window = public_user(row).tracking_window
            if window is None or not window.start_date <= as_of <= window.end_date:
                return ForecastResult(status="insufficient_data", user_id=self.owner.user_id, as_of_date=as_of,
                    forecast_start_date=start, forecast_end_date=end, predicted_total_vnd=None,
                    model_name="none", model_version=self.bundle.version, days_available=0,
                    limitations_note="Chưa có lịch sử đầy đủ được xác nhận cho ngày dự báo đã chọn.")
            frame = history_frame(conn, self.owner.user_id, (window.start_date, as_of))
        return validate_forecast(predict_next_7d(frame, self.owner.user_id, as_of, self.bundle, window.start_date))

    def anomalies(self, targets: list[str] | None) -> tuple[AnomalyBatchResult, str | None]:
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN")
            records = [owned_record(conn, self.owner.user_id, tid) for tid in targets] if targets else []
            frame = history_frame(conn, self.owner.user_id)
        result = validate_anomalies(detect_anomalies(frame, self.owner.user_id, self.bundle, targets))
        fingerprint = None
        if targets is not None and len(targets) == 1 and result.status == "ok" and len(result.items) == 1:
            fingerprint = transaction_fingerprint(records[0])
        return result, fingerprint

    def save_feedback(self, transaction_id: str, payload: FeedbackInput, now: datetime) -> FeedbackRecord:
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            record = owned_record(conn, self.owner.user_id, transaction_id)
            if self.bundle.fallback_only or self.bundle.bundle is None:
                raise MlError(503, "MODEL_UNAVAILABLE", "Mô hình chưa sẵn sàng để xác nhận cảnh báo.")
            if payload.model_version != self.bundle.version:
                raise MlError(409, "MODEL_VERSION_CONFLICT", "Phiên bản mô hình đã thay đổi. Vui lòng tải lại cảnh báo.")
            if transaction_fingerprint(record) != payload.transaction_fingerprint:
                raise MlError(409, "STALE_TRANSACTION", "Giao dịch đã thay đổi. Vui lòng tải lại và xác nhận cảnh báo.")
            frame = history_frame(conn, self.owner.user_id)
            scored = validate_anomalies(detect_anomalies(frame, self.owner.user_id, self.bundle, [transaction_id]))
            if not scored.items or not scored.items[0].is_anomaly:
                raise MlError(409, "NOT_AN_ALERT", "Giao dịch hiện không phải cảnh báo của mô hình.")
            key = (self.owner.user_id, transaction_id, self.bundle.version)
            existing = conn.execute("""SELECT * FROM anomaly_feedback
                WHERE user_id=? AND transaction_id=? AND model_version=?""", key).fetchone()
            if existing is not None and bool(existing["is_confirmed_anomaly"]) == payload.is_confirmed_anomaly:
                return self._feedback_record(existing)
            created = now.astimezone(VN_TZ).isoformat()
            conn.execute("""INSERT INTO anomaly_feedback
                (user_id,transaction_id,model_version,is_confirmed_anomaly,created_at) VALUES (?,?,?,?,?)
                ON CONFLICT(user_id,transaction_id,model_version) DO UPDATE SET
                is_confirmed_anomaly=excluded.is_confirmed_anomaly,created_at=excluded.created_at""",
                (*key, int(payload.is_confirmed_anomaly), created))
            return FeedbackRecord(transaction_id=transaction_id, user_id=self.owner.user_id,
                is_confirmed_anomaly=payload.is_confirmed_anomaly, model_version=self.bundle.version,
                created_at=datetime.fromisoformat(created))

    @staticmethod
    def _feedback_record(row: sqlite3.Row) -> FeedbackRecord:
        return FeedbackRecord(transaction_id=row["transaction_id"], user_id=row["user_id"],
            is_confirmed_anomaly=bool(row["is_confirmed_anomaly"]), model_version=row["model_version"],
            created_at=datetime.fromisoformat(row["created_at"]))

    def export_feedback(self) -> str:
        with self.db.connect() as conn:
            rows = conn.execute("""SELECT * FROM anomaly_feedback WHERE user_id=?
                ORDER BY transaction_id,model_version""", (self.owner.user_id,)).fetchall()
        output = StringIO(newline="")
        columns = ["transaction_id", "user_id", "is_confirmed_anomaly", "model_version", "created_at"]
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            record = self._feedback_record(row).model_dump(mode="json")
            record["is_confirmed_anomaly"] = "true" if record["is_confirmed_anomaly"] else "false"
            writer.writerow(record)
        return output.getvalue()
