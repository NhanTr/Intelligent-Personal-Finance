"""How many injected unusual payments F4 still puts forward after monthly bills are grouped separately.

Uses the benchmark that `finance_ml.data.synthetic` keeps apart from training; no locked test set is read.

    uv run python scripts/check_alert_groups.py [model folder, otherwise the active model]
"""

from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def measure(pointer: Path = ROOT / "artifacts/models/active.json") -> dict[str, int]:
    from finance_api.ml_runtime import load_bundle
    from finance_api.ml_service import sort_alerts
    from finance_ml.config import load_config
    from finance_ml.data.synthetic import generate_synthetic_dataset
    from finance_ml.inference.predictor import detect_anomalies
    from finance_ml.recurring import Payment, find_bills

    data = generate_synthetic_dataset(load_config(ROOT / "configs/default.yaml")).anomaly_eval_df
    bundle = load_bundle(pointer)
    unusual = dict(zip(data.transaction_id, data.is_injected_anomaly.fillna(False).astype(bool)))
    count = {"injected": sum(unusual.values()), "found_before": 0, "wrong_before": 0, "found_after": 0, "wrong_after": 0}
    for user_id, rows in data.groupby("user_id"):
        payments = {row.transaction_id: Payment(row.transaction_id, pd.Timestamp(row.timestamp).date(), row.amount_vnd,
                                                row.category, row.note or "") for row in rows.itertuples()}
        result = detect_anomalies(rows.drop(columns=["is_injected_anomaly", "anomaly_type"]), user_id, bundle)
        for item in sort_alerts(result, payments, find_bills(payments.values()), {}).items:
            if item.is_anomaly:
                name = "found" if unusual[item.transaction_id] else "wrong"
                count[f"{name}_before"] += 1
                count[f"{name}_after"] += item.review_group == "review"
    return count


if __name__ == "__main__":
    result = measure(*map(Path, sys.argv[1:2]))
    for name, label in (("before", "Trước khi tách khoản định kỳ"), ("after", "Sau khi tách")):
        found, wrong = result[f"found_{name}"], result[f"wrong_{name}"]
        print(f"{label}: bắt được {found}/{result['injected']} khoản cài sẵn, báo nhầm {wrong}")
