"""Build a fixed three-user demo snapshot without saving the full ML data stream."""

from __future__ import annotations

import argparse
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path

import pandas as pd

from finance_ml.config import load_config
from finance_ml.data.synthetic import generate_synthetic_dataset
from finance_ml.schema import VN_TZ


ROOT = Path(__file__).resolve().parents[1]
SOURCE_REVISION = "704dbf028345f03f18281fa5683ffe5c11a7e560"
GENERATOR_SHA256 = "9e1320362b28ef0918e2123332c67de257cd86971800e4e26e1ec5ac74a8f7b0"
# Keep the original source revision and hash in the already published manifest.
# The current config omits the retired weekly models, with identical generator inputs.
SOURCE_CONFIG_HASH = "1968cd04cb6f343d"
CONFIG_HASH = "f6b475ce57298895"
USERS = ("user_001", "user_002", "user_003")
AS_OF_DATE = date(2026, 8, 21)
CSV_NAME = "k1_demo_transactions.csv"
MANIFEST_NAME = "k1_demo_manifest.json"


def build_snapshot() -> tuple[bytes, bytes]:
    """Return deterministic CSV/manifest bytes; do not train, evaluate or write data."""
    cfg = load_config(ROOT / "configs/default.yaml")
    generator_path = ROOT / "src/finance_ml/data/synthetic.py"
    generator_hash = hashlib.sha256(generator_path.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    if cfg.config_hash() != CONFIG_HASH or generator_hash != GENERATOR_SHA256:
        raise ValueError("Pinned synthetic source/config changed; review and version the demo manifest first")
    metadata = json.loads((ROOT / "artifacts/synthetic/models/v1.0.0/metadata.json").read_text(encoding="utf-8"))
    if metadata["config_hash"] not in {SOURCE_CONFIG_HASH, CONFIG_HASH}:
        raise ValueError("Model metadata does not match the pinned source configuration")
    test_start = date.fromisoformat(metadata["cutoffs"]["test_start"])
    if AS_OF_DATE + timedelta(days=7) >= test_start:
        raise ValueError("Demo forecast horizon must end before the final test period")

    bundle = generate_synthetic_dataset(cfg)
    tx = bundle.transactions_df
    local_dates = pd.to_datetime(tx["timestamp"], utc=True).dt.tz_convert(VN_TZ).dt.date
    snapshot = tx[tx["user_id"].isin(USERS) & (local_dates <= AS_OF_DATE)].copy()
    snapshot = snapshot.sort_values(["user_id", "timestamp", "transaction_id"], kind="mergesort")
    snapshot["timestamp"] = snapshot["timestamp"].map(
        lambda value: value.isoformat(timespec="microseconds"),
    )
    snapshot["amount_vnd"] = snapshot["amount_vnd"].astype("int64")
    snapshot["is_internal_transfer"] = snapshot["is_internal_transfer"].map({True: "true", False: "false"})
    columns = ["transaction_id", "user_id", "timestamp", "type", "amount_vnd", "category", "is_internal_transfer", "note"]
    csv_bytes = snapshot.to_csv(index=False, columns=columns, lineterminator="\n").encode("utf-8")
    profiles = []
    for uid in USERS:
        window = bundle.profile_windows[uid]
        if not window.tracking_start_date <= AS_OF_DATE <= window.tracking_end_date:
            raise ValueError(f"No confirmed history at demo origin for {uid}")
        profiles.append({
            "user_id": uid,
            "tracking_start_date": window.tracking_start_date.isoformat(),
            "tracking_end_date": AS_OF_DATE.isoformat(),
            "transaction_count": int((snapshot["user_id"] == uid).sum()),
        })
    manifest = {
        "manifest_version": "1.0.0",
        "dataset_id": "k1_synthetic_three_users",
        "dataset_version": "1.0.0",
        "source_type": "synthetic",
        "source": {
            "generator": "finance_ml.data.synthetic.generate_synthetic_dataset",
            "revision": SOURCE_REVISION, "generator_sha256": generator_hash,
            "config_path": "configs/default.yaml", "config_hash": SOURCE_CONFIG_HASH, "seed": cfg.seed,
        },
        "timezone": cfg.timezone,
        "currency_unit": "VND",
        "csv": {"path": CSV_NAME, "sha256": hashlib.sha256(csv_bytes).hexdigest(),
                "encoding": "UTF-8", "line_ending": "LF", "transaction_count": len(snapshot)},
        "profiles": profiles,
        "forecast_as_of_date": AS_OF_DATE.isoformat(),
        "forecast_start_date": (AS_OF_DATE + timedelta(days=1)).isoformat(),
        "forecast_end_date": (AS_OF_DATE + timedelta(days=7)).isoformat(),
        "final_test_start_date": test_start.isoformat(),
        "usage": "Technical demo only; lecturer acceptance pending. Not independent evaluation evidence.",
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return csv_bytes, manifest_bytes


def write_snapshot(output_dir: Path) -> None:
    """Require a new directory so regeneration cannot overwrite existing handoffs."""
    csv_bytes, manifest_bytes = build_snapshot()
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / CSV_NAME).write_bytes(csv_bytes)
    (output_dir / MANIFEST_NAME).write_bytes(manifest_bytes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New, non-existing output directory")
    args = parser.parse_args()
    write_snapshot(args.output_dir)
    print(f"Wrote {CSV_NAME} and {MANIFEST_NAME} to {args.output_dir}")


if __name__ == "__main__":
    main()
