import json
from pathlib import Path

import pytest

from contract_adapter import from_ml_transaction


@pytest.fixture
def manual_transactions():
    path = Path(__file__).resolve().parents[1] / "fixtures/manual_transactions.json"
    return [from_ml_transaction({**row, "user_id": "U001"})
            for row in json.loads(path.read_text(encoding="utf-8"))]
