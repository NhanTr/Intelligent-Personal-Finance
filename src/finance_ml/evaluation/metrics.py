"""Evaluation metrics for F4 synthetic injection benchmark."""

from __future__ import annotations

from typing import Any
import numpy as np
from sklearn.metrics import f1_score, precision_score, recall_score


def compute_anomaly_injection_metrics(
    y_true: np.ndarray,
    is_flagged: np.ndarray,
) -> dict[str, Any]:
    yt = np.asarray(y_true, dtype=bool)
    yp = np.asarray(is_flagged, dtype=bool)
    return {
        "evaluation_scope": "synthetic_injection_benchmark_only",
        "total_evaluated": int(len(yt)),
        "true_anomaly_count": int(yt.sum()),
        "alert_count": int(yp.sum()),
        "alert_rate": float(yp.mean()) if len(yp) > 0 else 0.0,
        "precision": float(precision_score(yt, yp, zero_division=0.0)),
        "recall": float(recall_score(yt, yp, zero_division=0.0)),
        "f1": float(f1_score(yt, yp, zero_division=0.0)),
    }
