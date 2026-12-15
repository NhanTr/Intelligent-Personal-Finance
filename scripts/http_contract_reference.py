"""Executable K1 examples; HTTP handlers and DB concurrency belong to K2/K3."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import hashlib
import json
import re
from typing import Any

from finance_ml.schema import CANONICAL_CATEGORIES, VN_TZ


TIMESTAMP_PATTERN = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"
)


def canonical_timestamp(value: str) -> str:
    """Reject excess precision before datetime can silently truncate it."""
    if not isinstance(value, str) or re.fullmatch(TIMESTAMP_PATTERN, value) is None:
        raise ValueError("timestamp must include a timezone and at most six fractional digits")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(VN_TZ).isoformat(timespec="microseconds")


def transaction_fingerprint(record: Mapping[str, Any]) -> str:
    """Hash the normalized four-field snapshot, independent of note and owner."""
    amount = record["amount_vnd"]
    if type(amount) is not int or not 1 <= amount <= 9_007_199_254_740_991:
        raise ValueError("amount_vnd must be a positive integer VND value")
    if record["type"] not in ("income", "expense"):
        raise ValueError("type must be income or expense")
    if record["category"] not in CANONICAL_CATEGORIES:
        raise ValueError("category must be canonical")
    payload = [
        canonical_timestamp(record["timestamp"]), record["type"], amount, record["category"],
    ]
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
