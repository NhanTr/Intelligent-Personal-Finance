"""Strict K1 feedback input and normalized transaction snapshot fingerprints."""

import hashlib
import json
from collections.abc import Mapping
from datetime import date
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import StrictModel, canonical_timestamp


class ForecastFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of_date: date | None = None

    @field_validator("as_of_date", mode="before")
    @classmethod
    def calendar_date(cls, value: str) -> date:
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
            raise ValueError("Use a YYYY-MM-DD date")
        return date.fromisoformat(value)


class ForecastFeedbackInput(StrictModel):
    as_of_date: date
    model_version: str = Field(min_length=1, max_length=128)
    rating: Literal["reasonable", "too_high", "too_low"]
    reason: Literal["one_off_expense", "missing_transactions", "habit_changed", "other"] | None = None

    @field_validator("as_of_date", mode="before")
    @classmethod
    def calendar_date(cls, value: str) -> date:
        return ForecastFilters.calendar_date(value)


class FeedbackInput(StrictModel):
    is_confirmed_anomaly: bool
    model_version: str = Field(min_length=1, max_length=128)
    transaction_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")


def transaction_fingerprint(record: Mapping[str, Any]) -> str:
    # Callers validate the canonical record first; owner/ID are checked separately.
    payload = [canonical_timestamp(record["timestamp"]), record["type"],
               record["amount_vnd"], record["category"]]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()
