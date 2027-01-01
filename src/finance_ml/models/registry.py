"""Versioned model bundle serialization and active pointer management."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any
import joblib
import sklearn

from finance_ml.models.anomaly import TrainedAnomalyDetector
from finance_ml.schema import VN_TZ


@dataclass
class ModelBundle:
    version: str
    dataset_name: str
    anomaly_detector: TrainedAnomalyDetector
    metadata: dict[str, Any]


def save_model_bundle(
    dataset_dir: Path,
    version: str,
    anomaly_det: TrainedAnomalyDetector,
    metadata: dict[str, Any],
) -> Path:
    dataset_dir = Path(dataset_dir)
    dataset_name = dataset_dir.name
    bundle_dir = dataset_dir / "models" / version
    bundle_dir.mkdir(parents=True, exist_ok=True)

    full_meta = {
        "version": version,
        "dataset_name": dataset_name,
        "trained_at": datetime.now(timezone.utc).astimezone(VN_TZ).isoformat(),
        "sklearn_version": sklearn.__version__,
        "anomaly_threshold": anomaly_det.threshold,
        "anomaly_validation_alert_rate": anomaly_det.validation_alert_rate,
        **metadata,
    }

    bundle = ModelBundle(
        version=version,
        dataset_name=dataset_name,
        anomaly_detector=anomaly_det,
        metadata=full_meta,
    )

    joblib.dump(bundle, bundle_dir / "bundle.joblib")
    (bundle_dir / "metadata.json").write_text(
        json.dumps(full_meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return bundle_dir


def set_active_pointer(
    pointer_path: Path,
    bundle_dir: Path,
    version: str,
    dataset_name: str,
) -> None:
    pointer_path = Path(pointer_path)
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    rel_bundle = os.path.relpath(Path(bundle_dir).resolve(), pointer_path.parent.resolve()).replace(os.sep, "/")
    payload = {
        "version": version,
        "dataset_name": dataset_name,
        "bundle_dir": rel_bundle,
        "updated_at": datetime.now(timezone.utc).astimezone(VN_TZ).isoformat(),
    }
    pointer_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def resolve_pointer_bundle_dir(pointer_path: Path) -> Path:
    pointer_path = Path(pointer_path)
    ptr = json.loads(pointer_path.read_text(encoding="utf-8"))
    raw = Path(ptr["bundle_dir"])
    if raw.is_absolute():
        return raw
    return (pointer_path.parent / raw).resolve()
