from datetime import datetime
from pathlib import Path
import pytest
from pydantic import ValidationError
from finance_ml.config import load_config
from finance_ml.schema import TransactionRecord, normalize_category


def test_load_default_config():
    cfg = load_config(Path("configs/default.yaml"))
    assert cfg.seed == 42
    assert cfg.split_ratios == (0.6, 0.2, 0.2)


def test_normalize_category_handles_unknown_and_aliases():
    assert normalize_category("Food & Dining") == "food"
    assert normalize_category("Ăn uống") == "food"
    assert normalize_category("CRYPTO_MEME") == "other"
    assert normalize_category("") == "other"
    assert normalize_category(None) == "other"


def test_normalize_category_word_boundary_prevents_false_substring_match():
    assert normalize_category("Parenting support") == "other"
    assert normalize_category("Different item") == "other"
    assert normalize_category("Monthly rent payment") == "housing"


def test_transaction_record_rejects_non_positive_amount():
    with pytest.raises(ValidationError):
        TransactionRecord(
            transaction_id="tx_1",
            user_id="user_001",
            timestamp=datetime.fromisoformat("2026-03-01T10:00:00+07:00"),
            type="expense",
            amount_vnd=0.0,
            category="food",
        )
