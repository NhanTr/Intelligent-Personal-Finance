"""The six risk endpoints. The owner always comes from the session, never from the request."""

from __future__ import annotations

from datetime import datetime
import json
from typing import Annotated

from fastapi import Depends, Query, Response

from ..models import ErrorResponse, TransactionId
from ..sepay_client import BankingError
from . import repository as store
from .models import (AlertId, RiskAlert, RiskAlertDetail, RiskAlertPage, RiskAssessment, RiskFeedbackInput, RiskFilters, RiskRule,
                     RiskSummary, TransactionRisk)
from .policy import ASK_LEVELS

ACTIONS = {
    "MEDIUM": ["Kiểm tra lại xem bạn có nhận ra giao dịch này không."],
    "HIGH": ["Xác nhận bạn có thực hiện giao dịch này không.",
             "Nếu không phải bạn, mở ứng dụng ngân hàng chính thức để kiểm tra và bảo vệ tài khoản."],
    "CRITICAL": ["Xác nhận ngay bạn có thực hiện giao dịch này không.",
                 "Nếu không phải bạn, khóa dịch vụ ngân hàng điện tử hoặc thẻ liên quan qua kênh chính thức của ngân hàng.",
                 "Liên hệ ngân hàng ngay để báo giao dịch."],
}


def masked(number: str | None) -> str | None:
    return None if not number else "••••" + number[-4:] if len(number) > 4 else "••••"


def read_assessment(row) -> RiskAssessment:
    return RiskAssessment(
        risk_score=row["risk_score"], raw_risk_score=row["raw_risk_score"], adjusted_risk_score=row["risk_score"],
        risk_level=row["risk_level"], personalization_applied=bool(row["personalization_applied"]),
        personalization_reason=row["personalization_reason"], detection_mode=row["detection_mode"],
        anomaly_score=row["anomaly_score"], anomaly_threshold=row["anomaly_threshold"],
        is_ml_anomaly=None if row["is_ml_anomaly"] is None else bool(row["is_ml_anomaly"]),
        model_version=row["model_version"], risk_policy_version=row["risk_policy_version"],
        rules=[RiskRule(**rule) for rule in json.loads(row["triggered_rules_json"])], reasons=json.loads(row["reasons_json"]),
        assessed_at=datetime.fromisoformat(row["assessed_at"]), updated_at=datetime.fromisoformat(row["updated_at"]))


def alert_values(row) -> dict:
    return dict(
        alert_id=row["alert_id"], transaction_id=row["transaction_id"], amount_vnd=row["amount_vnd"],
        timestamp=datetime.fromisoformat(row["timestamp"]), category=row["category"], bank_name=row["bank_code"],
        wallet_name=row["wallet_name"], account_masked=masked(row["account_number"]), risk_score=row["risk_score"],
        risk_level=row["risk_level"], status=row["status"],
        needs_confirmation=row["status"] in ("UNREAD", "READ") and row["risk_level"] in ASK_LEVELS and not row["excluded"],
        monthly_bill=json.loads(row["evidence_json"])["monthly_bill"], reasons=json.loads(row["reasons_json"]),
        created_at=datetime.fromisoformat(row["created_at"]))


def read_detail(row) -> RiskAlertDetail:
    def moment(value: str | None) -> datetime | None:
        return datetime.fromisoformat(value) if value else None

    return RiskAlertDetail(**alert_values(row), assessment=read_assessment(row), actions=ACTIONS.get(row["risk_level"], []),
                           read_at=moment(row["read_at"]), resolved_at=moment(row["resolved_at"]))


def register_risk(app, current_user, bearer):
    db = app.state.db

    def errors(*statuses: int) -> dict:
        return {status: {"model": ErrorResponse} for status in (401, 403, *statuses)}

    def owned(conn, owner, alert_id: str):
        row = store.get_alert(conn, owner.user_id, alert_id)
        if row is None:
            raise BankingError(404, "NOT_FOUND", "Không tìm thấy cảnh báo.")
        return row

    @app.get("/risk-alerts", response_model=RiskAlertPage, operation_id="listRiskAlerts", tags=["Risk"],
             responses=errors(422), dependencies=[Depends(bearer)])
    def list_alerts(filters: Annotated[RiskFilters, Query()], response: Response, owner=Depends(current_user)) -> RiskAlertPage:
        response.headers["Cache-Control"] = "no-store"
        with db.connect() as conn, conn:
            conn.execute("BEGIN")
            rows, total = store.list_alerts(conn, owner.user_id, filters)
        return RiskAlertPage(items=[RiskAlert(**alert_values(row)) for row in rows], total=total,
                             limit=filters.limit, offset=filters.offset)

    # Before /{alert_id}, which would otherwise answer for it.
    @app.get("/risk-alerts/summary", response_model=RiskSummary, operation_id="getRiskSummary", tags=["Risk"],
             responses=errors(), dependencies=[Depends(bearer)])
    def summary(response: Response, owner=Depends(current_user)) -> RiskSummary:
        response.headers["Cache-Control"] = "no-store"
        with db.connect() as conn, conn:
            conn.execute("BEGIN")
            counts = store.count_alerts(conn, owner.user_id)
            pending = store.pending_alerts(conn, owner.user_id, 3)

        def count(*levels: str, status: str | None = None) -> int:
            return sum(row["n"] for row in counts if row["risk_level"] in levels and status in (None, row["status"]))

        return RiskSummary(
            unread_count=count("MEDIUM", "HIGH", "CRITICAL", status="UNREAD"), medium_count=count("MEDIUM"),
            high_count=count("HIGH"), critical_count=count("CRITICAL"), pending_confirmation_count=count(*ASK_LEVELS),
            pending=[RiskAlert(**alert_values(row)) for row in pending])

    @app.get("/risk-alerts/{alert_id}", response_model=RiskAlertDetail, operation_id="getRiskAlert", tags=["Risk"],
             responses=errors(404, 422), dependencies=[Depends(bearer)])
    def detail(alert_id: AlertId, response: Response, owner=Depends(current_user)) -> RiskAlertDetail:
        response.headers["Cache-Control"] = "no-store"
        with db.connect() as conn:
            return read_detail(owned(conn, owner, alert_id))

    @app.post("/risk-alerts/{alert_id}/read", response_model=RiskAlertDetail, operation_id="readRiskAlert", tags=["Risk"],
              responses=errors(404, 422), dependencies=[Depends(bearer)])
    def read(alert_id: AlertId, response: Response, owner=Depends(current_user)) -> RiskAlertDetail:
        """Mark as seen. Repeating it, or reading an answered alert, changes nothing."""
        response.headers["Cache-Control"] = "no-store"
        with db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            owned(conn, owner, alert_id)
            store.mark_read(conn, owner.user_id, alert_id, app.state.clock.now())
            return read_detail(owned(conn, owner, alert_id))

    @app.post("/risk-alerts/{alert_id}/feedback", response_model=RiskAlertDetail, operation_id="answerRiskAlert", tags=["Risk"],
              responses=errors(404, 409, 422), dependencies=[Depends(bearer)])
    def feedback(alert_id: AlertId, payload: RiskFeedbackInput, response: Response, owner=Depends(current_user)) -> RiskAlertDetail:
        """Store the owner's answer. The same answer twice is fine; a different one needs `change`."""
        response.headers["Cache-Control"] = "no-store"
        with db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            store.answer(conn, owner.user_id, owned(conn, owner, alert_id), payload.feedback_type, payload.change, app.state.clock.now())
            return read_detail(owned(conn, owner, alert_id))

    @app.get("/transactions/{transaction_id}/risk", response_model=TransactionRisk, operation_id="getTransactionRisk", tags=["Risk"],
             responses=errors(404, 422), dependencies=[Depends(bearer)])
    def transaction_risk(transaction_id: TransactionId, response: Response, owner=Depends(current_user)) -> TransactionRisk:
        response.headers["Cache-Control"] = "no-store"
        key = (owner.user_id, transaction_id)
        with db.connect() as conn, conn:
            conn.execute("BEGIN")
            if conn.execute("SELECT 1 FROM transactions WHERE user_id=? AND transaction_id=?", key).fetchone() is None:
                raise BankingError(404, "NOT_FOUND", "Không tìm thấy giao dịch.")
            row = conn.execute("SELECT * FROM transaction_risk_assessments WHERE user_id=? AND transaction_id=?", key).fetchone()
            job = conn.execute("SELECT state FROM transaction_risk_jobs WHERE user_id=? AND transaction_id=?", key).fetchone()
            alert = store.alert_ids(conn, owner.user_id).get(transaction_id)
        if row is None:
            return TransactionRisk(transaction_id=transaction_id, status=(
                "not_applicable" if job is None else "failed" if job["state"] == "failed" else "pending"))
        if row["excluded"]:
            return TransactionRisk(transaction_id=transaction_id, status="not_applicable", alert_id=alert)
        return TransactionRisk(transaction_id=transaction_id, status="assessed", alert_id=alert, assessment=read_assessment(row))
