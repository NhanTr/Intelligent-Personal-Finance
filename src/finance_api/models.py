"""HTTP auth/transaction models matching contract 0.17.0."""

from datetime import date, datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema

from finance_ml.schema import CANONICAL_CATEGORIES, VN_TZ


ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
TIMESTAMP_PATTERN = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"
)
TransactionId = Annotated[str, Field(min_length=1, max_length=128, pattern=ID_PATTERN)]
TransactionType = Literal["income", "expense"]
CategoryCode = Literal[*CANONICAL_CATEGORIES]
MoneyVND = Annotated[int, Field(ge=1, le=9_007_199_254_740_991)]
Timestamp = Annotated[str, Field(pattern=TIMESTAMP_PATTERN)]


def canonical_timestamp(value: str) -> str:
    if re.fullmatch(TIMESTAMP_PATTERN, value) is None:
        raise ValueError("Thời điểm phải theo định dạng ISO-8601, có múi giờ và tối đa 6 chữ số ở phần giây lẻ.")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(VN_TZ).isoformat(timespec="microseconds")
    except (ValueError, OverflowError) as exc:
        raise ValueError("Thời điểm không hợp lệ hoặc nằm ngoài phạm vi ngày giờ theo UTC+7.") from exc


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
    contract_version: Literal["0.17.0"] = "0.17.0"


class FieldError(StrictModel):
    field: str
    message: str


class ErrorDetail(StrictModel):
    code: str
    message: str
    details: list[FieldError] = Field(default_factory=list)


class ErrorResponse(StrictModel):
    error: ErrorDetail


class TransactionCreate(StrictModel):
    """Owner is supplied by the authenticated session, never by the request."""

    transaction_id: TransactionId
    timestamp: Timestamp
    type: TransactionType
    amount_vnd: MoneyVND
    category: CategoryCode | None = None
    classification_mode: Literal["manual", "auto"] = Field(default="manual", exclude=True)
    is_internal_transfer: bool
    note: str | None = Field(default=None, max_length=2000)
    wallet_id: TransactionId | None = None
    custom_category_id: TransactionId | None = None

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, value: str) -> str:
        return canonical_timestamp(value)

    @model_validator(mode="after")
    def canonical_category(self) -> "TransactionCreate":
        if self.classification_mode == 'auto':
            if self.category is not None or self.is_internal_transfer or self.custom_category_id is not None:
                raise ValueError('Auto categorization cannot specify a category or transfer')
            return self
        if self.category is None:
            raise ValueError('Manual categorization requires category')
        if self.is_internal_transfer != (self.category == "transfer"):
            raise ValueError("Transfer category and flag disagree")
        return self


class Transaction(TransactionCreate):
    category: CategoryCode
    classification_model_version: str | None = None
    user_id: TransactionId
    note: str | None = Field(max_length=2000)
    source: Literal["cash", "sepay", "legacy"] = "legacy"
    provider_transaction_id: str | None = None
    provider_content: str | None = None
    classification_source: Literal["manual", "rule", "memory", "default", "svm"] = "manual"
    needs_review: bool = False
    transfer_id: str | None = None
    custom_category_name: str | None = None
    custom_category_icon: str | None = None
    custom_category_color: str | None = None


class SeedTransaction(TransactionCreate):
    """Trusted CSV rows use the same canonical transaction validation."""

    user_id: TransactionId


class TransactionPatch(StrictModel):
    classification_fingerprint: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$", exclude=True)
    custom_category_id: TransactionId | None = None
    model_config = ConfigDict(extra="forbid", strict=True, json_schema_extra={"minProperties": 1})

    timestamp: Timestamp | SkipJsonSchema[None] = None
    type: TransactionType | SkipJsonSchema[None] = None
    amount_vnd: MoneyVND | SkipJsonSchema[None] = None
    category: CategoryCode | SkipJsonSchema[None] = None
    is_internal_transfer: bool | SkipJsonSchema[None] = None
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("timestamp", "type", "amount_vnd", "category", "is_internal_transfer", mode="before")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("Only note may be null")
        return value

    @field_validator("timestamp", mode="before")
    @classmethod
    def normalize_timestamp(cls, value: str) -> str:
        # Validate before the optional union so HTTP errors identify timestamp,
        # rather than Pydantic's internal union branch names.
        if not isinstance(value, str):
            raise ValueError("timestamp must be a string")
        return canonical_timestamp(value)

    @model_validator(mode="after")
    def nonempty(self) -> "TransactionPatch":
        if not (self.model_fields_set - {'classification_fingerprint'}):
            raise ValueError("At least one mutable field is required")
        return self


class TransactionFilters(BaseModel):
    # Query values arrive as strings; body models above remain strictly typed.
    model_config = ConfigDict(extra="forbid")

    start_date: date | None = None
    end_date: date | None = None
    type: TransactionType | None = None
    category: CategoryCode | None = None
    q: str | None = Field(default=None, max_length=200)
    wallet_id: TransactionId | None = None
    source: Literal['cash','sepay','legacy'] | None = None
    kind: Literal['income','expense','transfer'] | None = None
    category_codes: list[CategoryCode] = Field(default_factory=list, max_length=30)
    custom_category_ids: list[TransactionId] = Field(default_factory=list, max_length=100)
    review_state: Literal['needs_review','automatic','manual'] | None = None
    min_amount: int | None = Field(default=None, ge=0, le=9_007_199_254_740_991)
    max_amount: int | None = Field(default=None, ge=0, le=9_007_199_254_740_991)
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    cursor: str | None = Field(default=None, max_length=1000)
    revision: str | None = Field(default=None, pattern=r"^[0-9]+$")

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def calendar_date(cls, value: str) -> date:
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
            raise ValueError("Use a YYYY-MM-DD date")
        return date.fromisoformat(value)

    @model_validator(mode="after")
    def ordered_dates(self) -> "TransactionFilters":
        if self.start_date is not None and self.end_date is not None and self.start_date > self.end_date:
            raise ValueError("end_date cannot precede start_date")
        if self.min_amount is not None and self.max_amount is not None and self.min_amount > self.max_amount:
            raise ValueError('Invalid amount range')
        if self.kind in ('income','expense') and self.type is not None and self.type != self.kind:
            raise ValueError('Conflicting kind and type')
        return self


class TransactionTotals(StrictModel):
    income_vnd: str = '0'
    expense_vnd: str = '0'
    net_vnd: str = '0'


class TransactionPage(StrictModel):
    items: list[Transaction]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    revision: str = "0"
    next_cursor: str | None = None
    summary: TransactionTotals = Field(default_factory=TransactionTotals)


class Category(StrictModel):
    code: CategoryCode
    label: str
    is_essential: bool


class CategoryList(StrictModel):
    items: list[Category]
