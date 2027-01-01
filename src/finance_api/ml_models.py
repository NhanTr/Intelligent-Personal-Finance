"""Strict K1 feedback input and normalized transaction snapshot fingerprints."""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from pydantic import Field

from .models import StrictModel, canonical_timestamp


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
