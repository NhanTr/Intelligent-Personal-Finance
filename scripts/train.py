"""CLI script to train anomaly detectors on a processed dataset stream."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from finance_ml.config import load_config
from finance_ml.data.daily import aggregate_daily_spending
from finance_ml.data.io import filter_eligible_windows, load_processed_stream
from finance_ml.evaluation.split import assign_transaction_splits, compute_time_cutoffs
from finance_ml.models.anomaly import train_anomaly_detector
from finance_ml.models.registry import save_model_bundle, set_active_pointer


def main() -> None:
    parser = argparse.ArgumentParser(description="Train anomaly detectors for a dataset stream.")
    parser.add_argument("--dataset", choices=["synthetic", "real_public"], default="synthetic")
    parser.add_argument("--version", default="v1.0.0")
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()

    cfg = load_config(args.config)
    proc_dir = args.root / "data" / "processed" / args.dataset
    clean_df, all_windows = load_processed_stream(proc_dir)
    core_windows = filter_eligible_windows(all_windows, min_days=180)
    core_df = clean_df[clean_df["user_id"].isin(core_windows.keys())].copy()

    daily_df = aggregate_daily_spending(core_df, core_windows)
    cutoffs = compute_time_cutoffs(daily_df, cfg.split_ratios)

    exp_df = core_df[(core_df["type"] == "expense") & (~core_df["is_internal_transfer"])].copy()
    exp_split = assign_transaction_splits(exp_df, cutoffs)
    det = train_anomaly_detector(
        exp_split[exp_split["split"] == "train"],
        exp_split[exp_split["split"] == "validation"],
        cfg,
    )

    ds_art_dir = args.root / "artifacts" / args.dataset
    meta = {
        "seed": cfg.seed,
        "config_hash": cfg.config_hash(),
        "cutoffs": cutoffs.model_dump(mode="json"),
    }
    bundle_dir = save_model_bundle(ds_art_dir, args.version, det, meta)
    set_active_pointer(ds_art_dir / "models" / "active.json", bundle_dir, args.version, args.dataset)
    if args.dataset == "synthetic":
        set_active_pointer(args.root / "artifacts" / "models" / "active.json", bundle_dir, args.version, args.dataset)

    (ds_art_dir / "split_manifest.json").write_text(
        json.dumps(cutoffs.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[{args.dataset}] Trained version={args.version} -> F4 threshold={det.threshold:.4f}")


if __name__ == "__main__":
    main()
