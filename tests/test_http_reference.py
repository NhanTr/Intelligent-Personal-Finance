"""K1 normalization vectors; DB/HTTP runtime tests are owned by K2/K3."""

from copy import deepcopy

import pytest

from scripts.http_contract_reference import canonical_timestamp, transaction_fingerprint


RECORD = {
    "timestamp": "2026-09-14T19:30:00+07:00", "type": "expense",
    "amount_vnd": 2_450_000, "category": "shopping", "note": "Ghi chú",
}
EXPECTED = "09e2d86981a55596fba3beb9eaa2bd40d849fddd437e11fa61f20ad149266f98"


def test_fingerprint_matches_published_vector_and_equivalent_timezones():
    assert transaction_fingerprint(RECORD) == EXPECTED
    assert canonical_timestamp(RECORD["timestamp"]) == "2026-09-14T19:30:00.000000+07:00"
    for timestamp in ("2026-09-14T12:30:00Z", "2026-09-14T14:30:00.000000+02:00"):
        assert transaction_fingerprint({**RECORD, "timestamp": timestamp}) == EXPECTED
    assert transaction_fingerprint({**RECORD, "note": "Đã sửa"}) == EXPECTED


@pytest.mark.parametrize("changes", [
    {"timestamp": "2026-09-14T19:30:00.000001+07:00"}, {"type": "income"},
    {"amount_vnd": 2_450_001}, {"category": "food"},
])
def test_changing_each_scored_field_invalidates_the_fingerprint(changes):
    assert transaction_fingerprint({**RECORD, **changes}) != EXPECTED


@pytest.mark.parametrize("timestamp", [
    "2026-08-21T12:00:00.1234561+07:00", "2026-08-21T12:00:00.1234560+07:00",
    "2026-08-21T12:00:00", "2026-02-30T12:00:00+07:00",
    "2026-08-21T12:00:00+00:60", "2026-08-21T12:00:00+07:99",
    "2026-08-21T12:00:00+24:00",
])
def test_reference_rejects_invalid_original_timestamp(timestamp):
    with pytest.raises(ValueError):
        canonical_timestamp(timestamp)


@pytest.mark.parametrize("amount", [True, 2_450_000.0, 0, -1, 9_007_199_254_740_992])
def test_fingerprint_rejects_noncanonical_money(amount):
    record = deepcopy(RECORD)
    record["amount_vnd"] = amount
    with pytest.raises(ValueError):
        transaction_fingerprint(record)
