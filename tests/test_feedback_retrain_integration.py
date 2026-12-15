"""Issue #18 (N3-02): Multi-user feedback CSV -> retrain -> quality gate -> active model reload tests."""

from __future__ import annotations

import csv
from io import StringIO
import json
from pathlib import Path
import shutil

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from finance_api.app import create_app
from finance_ml.config import load_config
from finance_ml.data.cleaning import clean_transactions
from finance_ml.data.synthetic import generate_synthetic_dataset
from scripts.retrain import (
    _normalize_feedback_df,
    encode_scoped_transaction_id,
    load_retrain_inputs,
    retrain_and_maybe_promote,
    scope_multi_user_pipeline_inputs,
)
from test_api_auth import bearer, clock, db, login, template_db  # noqa: F401


def test_cli_preserves_colliding_public_ids_before_namespace_adapter(tmp_path, monkeypatch, capsys):
    import sys
    from scripts import retrain

    proc = tmp_path / "data" / "processed" / "synthetic"
    proc.mkdir(parents=True)
    rows = [
        {"transaction_id": "001", "user_id": uid,
         "timestamp": "2026-05-01T10:00:00+07:00", "type": "expense",
         "amount_vnd": 100000, "category": "food", "is_internal_transfer": False}
        for uid in ["NA", "002"]
    ]
    pd.DataFrame(rows).to_csv(proc / "transactions.csv", index=False)
    (proc / "profile_windows.json").write_text(json.dumps({
        uid: {"user_id": uid, "tracking_start_date": "2026-01-01",
              "tracking_end_date": "2026-10-27"} for uid in ["NA", "002"]
    }), encoding="utf-8")
    feedback_path = tmp_path / "feedback.csv"
    pd.DataFrame([
        {"transaction_id": "001", "user_id": uid, "is_confirmed_anomaly": flag,
         "model_version": "v1.0.0", "created_at": "2026-05-02T10:00:00+07:00"}
        for uid, flag in [("NA", True), ("002", False)]
    ]).to_csv(feedback_path, index=False)

    def capture(transactions, windows, feedback, *args, **kwargs):
        assert transactions["transaction_id"].tolist() == ["001", "001"]
        assert transactions["user_id"].tolist() == ["NA", "002"]
        assert set(windows) == {"NA", "002"}
        scoped_tx, scoped_fb = scope_multi_user_pipeline_inputs(transactions, feedback)
        cleaned, report = clean_transactions(scoped_tx)
        assert len(cleaned) == 2 and report.deduplicated_rows == 0
        normalized = _normalize_feedback_df(scoped_fb)
        assert set(normalized["transaction_id"]) == set(cleaned["transaction_id"])
        return {"cli_inputs_preserved": True}

    monkeypatch.setattr(retrain, "retrain_and_maybe_promote", capture)
    monkeypatch.setattr(sys, "argv", ["retrain.py", "--root", str(tmp_path),
        "--version", "v1.1.0", "--feedback-csv", str(feedback_path)])
    retrain.main()
    assert json.loads(capsys.readouterr().out)["cli_inputs_preserved"] is True
    with pytest.raises(FileNotFoundError):
        load_retrain_inputs(proc, tmp_path / "missing.csv")


def test_namespace_adapter_encodes_one_to_one_on_copy_without_mutating_inputs():
    assert encode_scoped_transaction_id("user_001", "tx-01") == '["user_001","tx-01"]'

    tx_df = pd.DataFrame(
        [
            {
                "transaction_id": "shared-001",
                "user_id": "user_001",
                "timestamp": "2026-05-10T09:00:00+07:00",
                "type": "expense",
                "amount_vnd": 150000,
                "category": "food",
                "is_internal_transfer": False,
                "note": "u1",
            },
            {
                "transaction_id": "shared-001",
                "user_id": "user_002",
                "timestamp": "2026-05-10T10:00:00+07:00",
                "type": "expense",
                "amount_vnd": 250000,
                "category": "shopping",
                "is_internal_transfer": False,
                "note": "u2",
            },
        ]
    )
    fb_df = pd.DataFrame(
        [
            {
                "transaction_id": "shared-001",
                "user_id": "user_001",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-05-11T09:00:00+07:00",
            },
            {
                "transaction_id": "shared-001",
                "user_id": "user_002",
                "is_confirmed_anomaly": "false",
                "model_version": "v1.0.0",
                "created_at": "2026-05-11T10:00:00+07:00",
            },
        ]
    )

    scoped_tx, scoped_fb = scope_multi_user_pipeline_inputs(tx_df, fb_df)

    # Caller inputs must not be mutated
    assert list(tx_df["transaction_id"]) == ["shared-001", "shared-001"]
    assert list(fb_df["transaction_id"]) == ["shared-001", "shared-001"]

    # Scoped copies use exact contract JSON array format and preserve both users in cleaning
    assert list(scoped_tx["transaction_id"]) == [
        '["user_001","shared-001"]',
        '["user_002","shared-001"]',
    ]
    assert scoped_fb is not None
    assert list(scoped_fb["transaction_id"]) == [
        '["user_001","shared-001"]',
        '["user_002","shared-001"]',
    ]

    cleaned, report = clean_transactions(scoped_tx)
    assert len(cleaned) == 2
    assert report.deduplicated_rows == 0


def test_two_users_same_transaction_id_opposite_feedback_no_row_loss_or_cross_join(tmp_path: Path):
    cfg = load_config(Path("configs/default.yaml"))
    syn = generate_synthetic_dataset(cfg)
    tx_df = syn.transactions_df.copy()

    u1_idx = tx_df[
        (tx_df["user_id"] == "user_001")
        & (tx_df["type"] == "expense")
        & (~tx_df["is_internal_transfer"])
        & (tx_df["timestamp"].astype(str) < "2026-06-01")
    ].index[0]
    u2_idx = tx_df[
        (tx_df["user_id"] == "user_002")
        & (tx_df["type"] == "expense")
        & (~tx_df["is_internal_transfer"])
        & (tx_df["timestamp"].astype(str) < "2026-06-01")
    ].index[0]

    tx_df.loc[u1_idx, "transaction_id"] = "shared-collision-tx"
    tx_df.loc[u2_idx, "transaction_id"] = "shared-collision-tx"

    # user_002 confirms True earlier; user_001 confirms False later on the SAME public transaction_id.
    # Without user-scoped IDs, clean_transactions drops user_002's row AND feedback dedup overwrites True with False (0 excluded).
    fb_opposite = pd.DataFrame(
        [
            {
                "transaction_id": "shared-collision-tx",
                "user_id": "user_002",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-06-10T09:00:00+07:00",
            },
            {
                "transaction_id": "shared-collision-tx",
                "user_id": "user_001",
                "is_confirmed_anomaly": "false",
                "model_version": "v1.0.0",
                "created_at": "2026-06-10T10:00:00+07:00",
            },
        ]
    )

    ds_dir = tmp_path / "synthetic"
    active_ptr = tmp_path / "models" / "active.json"
    rep_opposite = retrain_and_maybe_promote(
        tx_df, syn.profile_windows, fb_opposite, ds_dir, active_ptr, cfg, "v1.0.0"
    )
    assert rep_opposite["excluded_confirmed_train_anomalies"] == 1
    assert list(tx_df.loc[[u1_idx, u2_idx], "transaction_id"]) == [
        "shared-collision-tx",
        "shared-collision-tx",
    ]

    # When both users confirm True on the same public ID, BOTH train transactions must be excluded (2).
    fb_both_true = pd.DataFrame(
        [
            {
                "transaction_id": "shared-collision-tx",
                "user_id": "user_001",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-06-10T09:00:00+07:00",
            },
            {
                "transaction_id": "shared-collision-tx",
                "user_id": "user_002",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-06-10T10:00:00+07:00",
            },
        ]
    )
    rep_both = retrain_and_maybe_promote(
        tx_df, syn.profile_windows, fb_both_true, ds_dir, active_ptr, cfg, "v1.1.0"
    )
    assert rep_both["excluded_confirmed_train_anomalies"] == 2


def test_normalize_feedback_validates_contract_columns_and_skips_malformed_rows():
    missing_col_df = pd.DataFrame(
        [{"transaction_id": "tx-1", "user_id": "user_001", "is_confirmed_anomaly": "true", "created_at": "2026-05-01T00:00:00+07:00"}]
    )
    with pytest.raises(ValueError, match="model_version"):
        _normalize_feedback_df(missing_col_df)

    messy_df = pd.DataFrame(
        [
            # Invalid: missing transaction_id (NaN)
            {
                "transaction_id": float("nan"),
                "user_id": "user_001",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-05-01T09:00:00+07:00",
            },
            # Invalid: blank user_id
            {
                "transaction_id": "tx-02",
                "user_id": "   ",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-05-01T09:00:00+07:00",
            },
            # Invalid: non-boolean is_confirmed_anomaly
            {
                "transaction_id": "tx-03",
                "user_id": "user_001",
                "is_confirmed_anomaly": "maybe",
                "model_version": "v1.0.0",
                "created_at": "2026-05-01T09:00:00+07:00",
            },
            # Invalid: blank model_version
            {
                "transaction_id": "tx-04",
                "user_id": "user_001",
                "is_confirmed_anomaly": "false",
                "model_version": " ",
                "created_at": "2026-05-01T09:00:00+07:00",
            },
            # Invalid: bad created_at timestamp
            {
                "transaction_id": "tx-05",
                "user_id": "user_001",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "not-a-timestamp",
            },
            # Valid row
            {
                "transaction_id": "tx-valid",
                "user_id": "user_001",
                "is_confirmed_anomaly": "true",
                "model_version": "v1.0.0",
                "created_at": "2026-05-01T09:00:00+07:00",
            },
        ]
    )
    norm = _normalize_feedback_df(messy_df)
    assert norm is not None
    assert len(norm) == 1
    assert norm.iloc[0]["transaction_id"] == "tx-valid"
    assert bool(norm.iloc[0]["is_confirmed_anomaly"]) is True


def test_quality_gate_blocks_degraded_candidate_and_preserves_active_pointer(tmp_path: Path):
    cfg = load_config(Path("configs/default.yaml"))
    syn = generate_synthetic_dataset(cfg)
    ds_dir = tmp_path / "synthetic"
    global_ptr = tmp_path / "models" / "active.json"

    r_base = retrain_and_maybe_promote(
        syn.transactions_df, syn.profile_windows, None, ds_dir, global_ptr, cfg, "v1.0.0"
    )
    assert r_base["promoted"] is True

    strict_cfg = cfg.model_copy(deep=True)
    strict_cfg.anomaly.alert_rate_bounds = (0.001, 0.01)

    r_rejected = retrain_and_maybe_promote(
        syn.transactions_df, syn.profile_windows, None, ds_dir, global_ptr, strict_cfg, "v1.1.0"
    )
    assert r_rejected["f4_gate_ok"] is False
    assert r_rejected["promoted"] is False
    assert (ds_dir / "models" / "v1.1.0" / "retrain_report.json").exists()

    # Active pointers must still point to v1.0.0
    assert json.loads(global_ptr.read_text(encoding="utf-8"))["version"] == "v1.0.0"
    assert json.loads((ds_dir / "models" / "active.json").read_text(encoding="utf-8"))["version"] == "v1.0.0"


def test_end_to_end_backend_http_feedback_csv_export_retrain_and_api_reload(
    db, clock, tmp_path: Path
):
    repo_root = Path(__file__).resolve().parents[1]
    ds_dir = tmp_path / "artifacts" / "synthetic"
    v1_dir = ds_dir / "models" / "v1.0.0"
    shutil.copytree(repo_root / "artifacts" / "synthetic" / "models" / "v1.0.0", v1_dir)

    global_ptr = tmp_path / "artifacts" / "models" / "active.json"
    ds_ptr = ds_dir / "models" / "active.json"
    from finance_ml.models.registry import set_active_pointer

    set_active_pointer(ds_ptr, v1_dir, "v1.0.0", "synthetic")
    set_active_pointer(global_ptr, v1_dir, "v1.0.0", "synthetic")

    exported_frames: list[pd.DataFrame] = []
    with TestClient(
        create_app(db.path, clock=clock, model_pointer=global_ptr, start_worker=False)
    ) as client:
        for uid, confirmed in [("user_001", True), ("user_002", False)]:
            headers = bearer(login(client, uid))
            batch = client.get("/anomalies", headers=headers).json()
            assert batch["model_version"] == "v1.0.0"
            flagged = next(item for item in batch["items"] if item["is_anomaly"])
            tid = flagged["transaction_id"]
            detail = client.get("/anomalies", params={"transaction_id": tid}, headers=headers)
            save_res = client.post(
                f"/anomalies/{tid}/feedback",
                headers=headers,
                json={
                    "is_confirmed_anomaly": confirmed,
                    "model_version": detail.json()["model_version"],
                    "transaction_fingerprint": detail.headers["Transaction-Fingerprint"],
                },
            )
            assert save_res.status_code == 200

            csv_res = client.get("/feedback/export", headers=headers)
            assert csv_res.status_code == 200
            reader = csv.DictReader(StringIO(csv_res.text))
            assert reader.fieldnames == [
                "transaction_id",
                "user_id",
                "is_confirmed_anomaly",
                "model_version",
                "created_at",
            ]
            exported_frames.append(pd.read_csv(StringIO(csv_res.text)))

    combined_fb_csv = tmp_path / "backend_feedback_export.csv"
    pd.concat(exported_frames, ignore_index=True).to_csv(combined_fb_csv, index=False)

    cfg = load_config(repo_root / "configs" / "default.yaml")
    syn = generate_synthetic_dataset(cfg)
    fb_from_disk = pd.read_csv(combined_fb_csv)

    report = retrain_and_maybe_promote(
        syn.transactions_df,
        syn.profile_windows,
        fb_from_disk,
        ds_dir,
        global_ptr,
        cfg,
        new_version="v1.1.0",
    )
    assert report["promoted"] is True
    assert report["f3_gate_ok"] is True
    assert report["f4_gate_ok"] is True
    assert report["smoke_test_passed"] is True

    # Historical v1.0.0 bundle and metadata remain intact for rollback
    assert (v1_dir / "bundle.joblib").exists()
    assert (v1_dir / "metadata.json").exists()
    assert json.loads(global_ptr.read_text(encoding="utf-8"))["version"] == "v1.1.0"

    # Restarting FastAPI against the same active pointer loads v1.1.0 automatically
    with TestClient(
        create_app(db.path, clock=clock, model_pointer=global_ptr, start_worker=False)
    ) as reloaded_client:
        headers = bearer(login(reloaded_client, "user_001"))
        f3 = reloaded_client.get("/forecast?as_of_date=2026-08-21", headers=headers).json()
        f4 = reloaded_client.get("/anomalies", headers=headers).json()
        assert f3["status"] == "ok"
        assert f3["model_version"] == "v1.1.0"
        assert f4["status"] == "ok"
        assert f4["model_version"] == "v1.1.0"
