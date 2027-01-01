"""CLI script to evaluate F4 on validation, latency SLA, manual review CSV, and (if unlocked) test."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from finance_ml.config import load_config
from finance_ml.data.cleaning import clean_transactions
from finance_ml.data.daily import aggregate_daily_spending
from finance_ml.evaluation.metrics import compute_anomaly_injection_metrics
from finance_ml.evaluation.split import assign_transaction_splits, compute_time_cutoffs
from finance_ml.evaluation.test_guard import TestLockGuard
from finance_ml.inference.benchmark import run_latency_benchmark
from finance_ml.inference.loader import LoadedBundle
from finance_ml.models.anomaly import score_expense_anomalies
from finance_ml.models.registry import resolve_pointer_bundle_dir
from finance_ml.data.io import filter_eligible_windows, load_processed_stream
from finance_ml.reporting.model_card import render_model_card
from finance_ml.reporting.review_export import export_manual_review_sample


def _save_eval_figures(
    dataset_name: str,
    val_scored: pd.DataFrame,
    threshold: float,
    figures_dir: Path,
) -> None:
    figures_dir.mkdir(parents=True, exist_ok=True)

    if not val_scored.empty:
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.hist(val_scored["anomaly_score"].to_numpy(dtype=float), bins=30, edgecolor="black")
        ax.axvline(threshold, color="red", linestyle="--", label=f"Threshold={threshold:.3f}")
        ax.set_title(f"[{dataset_name}] Phân phối điểm bất thường trên Validation")
        ax.set_xlabel("anomaly_score")
        ax.legend()
        fig.tight_layout()
        fig.savefig(figures_dir / "anomaly_score_distribution.png", dpi=140)
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate F4 models with strict 1-shot test lock.")
    parser.add_argument("--dataset", choices=["synthetic", "real_public"], default="synthetic")
    parser.add_argument("--config", type=Path, default=Path("configs/default.yaml"))
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--unlock-test", action="store_true", help="Explicitly unlock 1-shot test evaluation.")
    parser.add_argument("--reason", type=str, default=None, help="Audit reason when --unlock-test is set.")
    args = parser.parse_args()

    cfg = load_config(args.config)
    ds_art_dir = args.root / "artifacts" / args.dataset
    metrics_dir = ds_art_dir / "metrics"
    figures_dir = ds_art_dir / "figures"
    metrics_dir.mkdir(parents=True, exist_ok=True)

    ptr_file = ds_art_dir / "models" / "active.json"
    bundle = joblib.load(resolve_pointer_bundle_dir(ptr_file) / "bundle.joblib")

    proc_dir = args.root / "data" / "processed" / args.dataset
    clean_df, all_windows = load_processed_stream(proc_dir)
    core_windows = filter_eligible_windows(all_windows, min_days=180)
    core_df = clean_df[clean_df["user_id"].isin(core_windows.keys())].copy()
    daily_df = aggregate_daily_spending(core_df, core_windows)
    cutoffs = compute_time_cutoffs(daily_df, cfg.split_ratios)

    # 1. Validation evaluation + manual review CSV export
    exp_df = core_df[(core_df["type"] == "expense") & (~core_df["is_internal_transfer"])].copy()
    exp_split = assign_transaction_splits(exp_df, cutoffs)
    val_scored = score_expense_anomalies(
        exp_split[exp_split["split"] == "validation"],
        bundle.anomaly_detector,
        history_expense_df=exp_split[exp_split["split"] == "train"],
    )
    export_manual_review_sample(
        val_scored,
        ds_art_dir / "anomaly_manual_review_validation.csv",
        top_k=30,
        random_k=30,
        seed=cfg.seed,
    )
    _save_eval_figures(args.dataset, val_scored, bundle.anomaly_detector.threshold, figures_dir)

    val_payload = {
        "dataset": args.dataset,
        "model_version": bundle.version,
        "anomaly_validation": {
            "threshold": bundle.anomaly_detector.threshold,
            "total_evaluated": int(len(val_scored)),
            "flagged_count": int(val_scored["is_anomaly"].sum()),
            "alert_rate": float(val_scored["is_anomaly"].mean()) if len(val_scored) > 0 else 0.0,
        },
    }
    (metrics_dir / "validation_metrics.json").write_text(
        json.dumps(val_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # 2. Synthetic injected-anomaly benchmark (strictly isolated)
    anom_eval_csv = proc_dir / "anomaly_eval.csv"
    if args.dataset == "synthetic" and anom_eval_csv.exists():
        raw_aeval = pd.read_csv(anom_eval_csv)
        clean_aeval, _ = clean_transactions(raw_aeval)
        label_map = dict(zip(raw_aeval["transaction_id"].astype(str), raw_aeval["is_injected_anomaly"].astype(bool)))
        scored_aeval = score_expense_anomalies(
            clean_aeval,
            bundle.anomaly_detector,
            history_expense_df=exp_split[exp_split["split"] == "train"],
        )
        y_true_inj = scored_aeval["transaction_id"].astype(str).map(label_map).fillna(False).to_numpy(dtype=bool)
        inj_metrics = compute_anomaly_injection_metrics(y_true_inj, scored_aeval["is_anomaly"].to_numpy(dtype=bool))
        (metrics_dir / "synthetic_anomaly_eval.json").write_text(
            json.dumps(inj_metrics, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # 3. Latency SLA benchmark (>= 20 runs, <= 3.0s target)
    sample_uid = sorted(core_windows.keys())[0]
    loaded_bundle = LoadedBundle(bundle=bundle, fallback_only=False, version=bundle.version)
    bench = run_latency_benchmark(loaded_bundle, core_df, sample_uid, n_runs=25)
    (metrics_dir / "latency_benchmark.json").write_text(
        json.dumps(bench, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # 4. Optional 1-shot test evaluation (guarded by TestLockGuard; skipped when --unlock-test is False)
    if args.unlock_test:
        guard = TestLockGuard(metrics_dir / "test_evaluation_lock.json")
        lock_state = guard.verify_and_record(unlock=True, reason=args.reason, config_hash=cfg.config_hash())
        dev_history = exp_split[exp_split["split"].isin(["train", "validation"])]
        test_scored = score_expense_anomalies(
            exp_split[exp_split["split"] == "test"],
            bundle.anomaly_detector,
            history_expense_df=dev_history,
        )
        export_manual_review_sample(
            test_scored,
            ds_art_dir / "anomaly_manual_review_test.csv",
            top_k=30,
            random_k=30,
            seed=cfg.seed,
        )
        test_payload = {
            "dataset": args.dataset,
            "model_version": bundle.version,
            "unlock_count": lock_state["unlock_count"],
            "anomaly_test": {
                "threshold": bundle.anomaly_detector.threshold,
                "total_evaluated": int(len(test_scored)),
                "flagged_count": int(test_scored["is_anomaly"].sum()),
                "alert_rate": float(test_scored["is_anomaly"].mean()) if len(test_scored) > 0 else 0.0,
            },
        }
        (metrics_dir / "test_metrics.json").write_text(
            json.dumps(test_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"[{args.dataset}] Test split unlocked & evaluated (unlock_count={lock_state['unlock_count']}).")
    else:
        print(f"[{args.dataset}] Validation complete. Test split remains LOCKED (policy 2A).")

    render_model_card(args.root / "docs" / "model_card.md", args.root / "artifacts")


if __name__ == "__main__":
    main()
