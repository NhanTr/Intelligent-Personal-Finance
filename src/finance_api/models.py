"""Strict ingress and public auth models matching HTTP contract 0.2.0."""

from datetime import date, datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from finance_ml.schema import CANONICAL_CATEGORIES, VN_TZ


ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
TIMESTAMP_PATTERN = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LoginInput(StrictModel):
    user_id: str = Field(min_length=1, max_length=128, pattern=ID_PATTERN)
    password: str = Field(min_length=1, max_length=256)


class TrackingWindow(StrictModel):
    start_date: date
    end_date: date


class DemoContext(StrictModel):
    dataset_id: str
    dataset_version: str
    forecast_as_of_date: date


class User(StrictModel):
    user_id: str = Field(min_length=1, max_length=128, pattern=ID_PATTERN)
    tracking_window: TrackingWindow | None
    demo_context: DemoContext | None


class LoginResult(StrictModel):
    access_token: str = Field(min_length=32)
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: User


class Health(StrictModel):
    status: Literal["ok"] = "ok"
    contract_version: Literal["0.2.0"] = "0.2.0"


class FieldError(StrictModel):
    field: str
    message: str


class ErrorDetail(StrictModel):
    code: str
    message: str
    details: list[FieldError] = Field(default_factory=list)


class ErrorResponse(StrictModel):
    error: ErrorDetail


class SeedTransaction(StrictModel):
    """Trusted CSV rows are still validated before reaching SQLite."""

    transaction_id: str = Field(min_length=1, max_length=128, pattern=ID_PATTERN)
    user_id: str = Field(min_length=1, max_length=128, pattern=ID_PATTERN)
    timestamp: str
    type: Literal["income", "expense"]
    amount_vnd: int = Field(ge=1, le=9_007_199_254_740_991)
    category: str
    is_internal_transfer: bool
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: str) -> str:
        if re.fullmatch(TIMESTAMP_PATTERN, value) is None:
            raise ValueError("timestamp requires timezone and at most six fractional digits")
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(VN_TZ).isoformat(timespec="microseconds")

    @model_validator(mode="after")
    def canonical_category(self) -> "SeedTransaction":
        if self.category not in CANONICAL_CATEGORIES:
            raise ValueError("Unknown category")
        if self.is_internal_transfer != (self.category == "transfer"):
            raise ValueError("Transfer category and flag disagree")
        return self
