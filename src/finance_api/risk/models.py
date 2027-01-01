"""What the risk API accepts and returns."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from ..models import CategoryCode, MoneyVND, StrictModel, TransactionId
from .policy import RiskLevel
from .rules import RuleStatus

AlertId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
AlertStatus = Literal["UNREAD", "READ", "CONFIRMED_LEGITIMATE", "REPORTED_UNAUTHORIZED"]
FeedbackType = Literal["CONFIRMED_LEGITIMATE", "REPORTED_UNAUTHORIZED"]
RuleCode = Literal["R01", "R02", "R03", "R04", "R05", "R06"]


class RiskRule(StrictModel):
    code: RuleCode
    status: RuleStatus
    points: int = Field(ge=0, le=100)
    reason: str | None = None


class RiskAssessment(StrictModel):
    """`risk_score` ranks how carefully to look. It is not the probability of fraud."""

    risk_score: int = Field(ge=0, le=100)
    raw_risk_score: int = Field(ge=0, le=100)
    adjusted_risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    personalization_applied: bool
    personalization_reason: str | None = None
    detection_mode: Literal["hybrid", "rules_only"]
    anomaly_score: float | None = None
    anomaly_threshold: float | None = None
    is_ml_anomaly: bool | None = None
    model_version: str | None = None
    risk_policy_version: str
    rules: list[RiskRule]
    reasons: list[str]
    assessed_at: datetime
    updated_at: datetime


class RiskAlert(StrictModel):
    alert_id: AlertId
    transaction_id: TransactionId
    amount_vnd: MoneyVND
    timestamp: datetime
    category: CategoryCode
    bank_name: str | None = None
    wallet_name: str | None = None
    account_masked: str | None = None
    risk_score: int = Field(ge=0, le=100)
    risk_level: RiskLevel
    status: AlertStatus
    needs_confirmation: bool
    monthly_bill: bool = Field(description="Looks like a bill this owner pays every month.")
    reasons: list[str]
    created_at: datetime


class RiskAlertDetail(RiskAlert):
    assessment: RiskAssessment
    actions: list[str]
    read_at: datetime | None = None
    resolved_at: datetime | None = None


class RiskAlertPage(StrictModel):
    items: list[RiskAlert]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class RiskSummary(StrictModel):
    """Levels count alerts the owner has not answered. `pending` holds the most urgent few."""

    unread_count: int = Field(ge=0)
    medium_count: int = Field(ge=0)
    high_count: int = Field(ge=0)
    critical_count: int = Field(ge=0)
    pending_confirmation_count: int = Field(ge=0)
    pending: list[RiskAlert]


class RiskFilters(StrictModel):
    model_config = {"extra": "forbid", "strict": False}

    risk_level: Literal["MEDIUM", "HIGH", "CRITICAL"] | None = None
    status: AlertStatus | None = None
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=1_000_000)


class RiskFeedbackInput(StrictModel):
    feedback_type: FeedbackType
    change: bool = Field(default=False, description="Must be true to replace a different earlier answer.")


class TransactionRisk(StrictModel):
    """`not_applicable`: cash, money coming in, or a transfer between the owner's own accounts."""

    transaction_id: TransactionId
    status: Literal["assessed", "pending", "failed", "not_applicable"]
    alert_id: AlertId | None = None
    assessment: RiskAssessment | None = None
