"""Verify the three-user demo handoff without evaluating the final ML test set."""

import csv
from datetime import date, timedelta
import hashlib
import io
import json
import pytest

from finance_ml.schema import TransactionRecord
from scripts.build_demo_snapshot import (
    AS_OF_DATE, CSV_NAME, MANIFEST_NAME, ROOT, USERS, build_snapshot, write_snapshot,
)


def test_snapshot_is_reproducible_and_keeps_test_period_out(tmp_path):
    csv_bytes = (ROOT / "data/demo" / CSV_NAME).read_bytes()
    manifest_bytes = (ROOT / "data/demo" / MANIFEST_NAME).read_bytes()
    assert build_snapshot() == (csv_bytes, manifest_bytes)
    output = tmp_path / "regenerated"
    write_snapshot(output)
    assert (output / CSV_NAME).read_bytes() == csv_bytes
    assert (output / MANIFEST_NAME).read_bytes() == manifest_bytes
    manifest = json.loads(manifest_bytes)
    assert b"\r" not in csv_bytes and b"\r" not in manifest_bytes
    assert not csv_bytes.startswith(b"\xef\xbb\xbf")
    assert hashlib.sha256(csv_bytes).hexdigest() == manifest["csv"]["sha256"]
    rows = list(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"))))
    records = [TransactionRecord.model_validate(row) for row in rows]
    assert len(records) == manifest["csv"]["transaction_count"] == 1191
    assert {r.user_id for r in records} == set(USERS)
    assert len({(r.user_id, r.transaction_id) for r in records}) == len(records)
    for profile in manifest["profiles"]:
        own = [r for r in records if r.user_id == profile["user_id"]]
        assert len(own) == profile["transaction_count"]
        assert profile["tracking_start_date"] == "2026-01-01"
        assert profile["tracking_end_date"] == AS_OF_DATE.isoformat()
        assert all(date(2026, 1, 1) <= r.timestamp.date() <= AS_OF_DATE for r in own)
    metadata = json.loads((ROOT / "artifacts/synthetic/models/v1.0.0/metadata.json").read_text(encoding="utf-8"))
    assert manifest["source"]["config_hash"] == metadata["config_hash"]
    assert manifest["source"]["seed"] == metadata["seed"]
    assert manifest["final_test_start_date"] == metadata["cutoffs"]["test_start"]
    assert date.fromisoformat(manifest["forecast_as_of_date"]) == AS_OF_DATE
    assert date.fromisoformat(manifest["forecast_start_date"]) == AS_OF_DATE + timedelta(days=1)
    assert date.fromisoformat(manifest["forecast_end_date"]) == AS_OF_DATE + timedelta(days=7)
    assert manifest["forecast_end_date"] < manifest["final_test_start_date"]


def test_snapshot_writer_refuses_existing_directory_without_overwriting(tmp_path):
    target = tmp_path / "handoff"
    target.mkdir()
    original = target / CSV_NAME
    original.write_bytes(b"keep previous handoff\n")
    with pytest.raises(FileExistsError):
        write_snapshot(target)
    assert original.read_bytes() == b"keep previous handoff\n"
    assert not (target / MANIFEST_NAME).exists()
