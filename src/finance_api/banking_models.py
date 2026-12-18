"""Validated ingress for wallets and read-only bank synchronization."""

from datetime import date
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .models import CategoryCode, StrictModel, TransactionId, canonical_timestamp


class WalletInput(StrictModel):
    name: str = Field(min_length=1, max_length=100)


class OpeningBalance(StrictModel):
    amount_vnd: int = Field(ge=0, le=9_007_199_254_740_991)
    as_of: str
    reason: str = Field(default="Xác nhận số dư", min_length=1, max_length=500)

    _timestamp = field_validator("as_of")(canonical_timestamp)


class ConnectionInput(StrictModel):
    api_token: str = Field(min_length=10, max_length=4096, repr=False, pattern=r"^[!-~]+$")


class AccountSelection(StrictModel):
    account_ids: list[str] = Field(min_length=1, max_length=20)


class PublicUrl(StrictModel):
    url: str = Field(max_length=500)

    @field_validator("url")
    @classmethod
    def https_origin(cls, value):
        from urllib.parse import urlsplit
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Use an HTTPS origin")
        if url.path not in ("", "/"):
            raise ValueError("Use the tunnel origin without a path")
        return value.rstrip("/")


class CategoryRuleInput(StrictModel):
    custom_category_id: TransactionId | None = None
    keyword: str = Field(min_length=2, max_length=200)
    category: CategoryCode
    type: Literal["income", "expense"] | None = None


class TransferInput(StrictModel):
    outgoing_id: TransactionId
    incoming_id: TransactionId


class TrackingInput(StrictModel):
    start_date: str
    end_date: str
    confirmed: Literal[True]

    @model_validator(mode="after")
    def dates(self):
        start, end = date.fromisoformat(self.start_date), date.fromisoformat(self.end_date)
        if start > end or start.isoformat() != self.start_date or end.isoformat() != self.end_date:
            raise ValueError("Invalid tracking period")
        return self


class WebhookEvent(StrictModel):
    # Provider may add fields; known fields remain strictly validated.
    model_config = {"extra": "ignore", "strict": True}
    id: int = Field(ge=1)
    gateway: str = Field(min_length=1, max_length=100)
    transactionDate: str = Field(max_length=100)
    accountNumber: str = Field(min_length=1, max_length=100)
    transferType: Literal["in", "out"]
    transferAmount: int = Field(ge=1, le=9_007_199_254_740_991)


class Wallet(StrictModel):
    wallet_id: str
    user_id: str
    name: str
    kind: Literal["cash", "bank"]
    bank_code: str | None
    account_number: str | None
    opening_balance_vnd: int | None
    opening_at: str | None
    active: bool
    created_at: str
    balance_vnd: int | None
    balance_status: Literal["calculated", "unknown", "stale"]
    as_of: str | None


class WalletList(StrictModel):
    items: list[Wallet]


class Balances(StrictModel):
    items: list[Wallet]
    cash_vnd: int | None
    bank_vnd: int | None
    total_vnd: int | None
    complete: bool


class BankAccount(StrictModel):
    needs_opening_balance: bool = False
    provider_metadata: dict = Field(default_factory=dict)
    last_attempt_at: str | None = None
    last_success_at: str | None = None
    last_transaction_at: str | None = None
    sync_error: str | None = None
    id: str
    name: str
    bank_code: str
    account_number: str
    selected: bool
    wallet_id: str | None


class SepayConnection(StrictModel):
    setup_status: str = "select_accounts"
    sync_status: str = "idle"
    requested: int = 0
    completed: int = 0
    connection_id: str
    status: Literal["active", "disconnected"]
    environment: Literal["live", "sandbox"]
    webhook_verified_at: str | None
    last_sync_at: str | None
    last_error: str | None
    webhook_url: str | None
    accounts: list[BankAccount]


class ConnectionResult(StrictModel):
    connection: SepayConnection | None


class SavedConnection(ConnectionResult):
    webhook_secret: str | None = Field(default=None, repr=False)


class RotatedSecret(StrictModel):
    webhook_secret: str = Field(repr=False)
    webhook_url: str | None


class QueuedSync(StrictModel):
    request_id: int = 0
    queued: Literal[True]


class TransferSuggestion(StrictModel):
    outgoing_id: str
    incoming_id: str
    amount_vnd: int
    outgoing_wallet: str
    incoming_wallet: str


class TransferSuggestions(StrictModel):
    items: list[TransferSuggestion]


class LinkedTransfer(StrictModel):
    transfer_id: str
