"""Load and smoke-check the trusted local bundle once per application lifespan."""

from datetime import date
import json
import logging
import math
from pathlib import Path

import pandas as pd

from finance_ml.data.cleaning import CANONICAL_TX_COLUMNS
from finance_ml.inference.loader import LoadedBundle, ModelBundleLoader
from finance_ml.inference.predictor import detect_anomalies, predict_next_7d
from finance_ml.models.registry import ModelBundle
from finance_ml.schema import AnomalyBatchResult, ForecastResult, CANONICAL_CATEGORIES


logger = logging.getLogger(__name__)


def validate_forecast(result: ForecastResult) -> ForecastResult:
    value = result.predicted_total_vnd
    if result.status == "insufficient_data":
        if value is not None:
            raise ValueError("Insufficient forecast must not contain a prediction")
    elif value is None or not math.isfinite(value) or value < 0:
        raise ValueError("Forecast must be finite nonnegative VND")
    return result


def validate_anomalies(result: AnomalyBatchResult) -> AnomalyBatchResult:
    if result.threshold is not None and not math.isfinite(result.threshold):
        raise ValueError("Anomaly threshold must be finite")
    for item in result.items:
        if not all(math.isfinite(v) for v in (item.amount_vnd, item.anomaly_score, item.threshold)):
            raise ValueError("Anomaly scores and amounts must be finite")
    return result


def validate_feature_state(bundle: ModelBundle) -> None:
    state = bundle.anomaly_detector.feature_state
    positive = [state.global_median_amount, state.global_log_std, *state.cat_medians.values()]
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in positive):
        raise ValueError("Invalid anomaly category or global statistics")
    if not math.isfinite(state.global_log_mean) or state.global_log_std < 0.1:
        raise ValueError("Invalid anomaly log statistics")
    if type(state.min_prior_tx) is not int or state.min_prior_tx < 1:
        raise ValueError("Invalid anomaly history threshold")


def load_bundle(pointer: Path) -> LoadedBundle:
    loaded = ModelBundleLoader(pointer, allow_baseline_fallback=True).load()
    if not loaded.fallback_only:
        try:
            bundle = loaded.bundle
            if not isinstance(bundle, ModelBundle) or not isinstance(bundle.version, str) or not 1 <= len(bundle.version) <= 128:
                raise ValueError("Invalid model bundle type or version")
            if pointer.suffix == ".json":
                declared = json.loads(pointer.read_text(encoding="utf-8"))
                if declared["version"] != bundle.version:
                    raise ValueError("Pointer and model bundle versions differ")
            validate_feature_state(bundle)
            # Exercise both public inference paths without training or touching the DB.
            probe = pd.DataFrame([{"transaction_id": "probe", "user_id": "probe",
                "timestamp": "2026-01-28T12:00:00+07:00", "type": "expense", "amount_vnd": 100,
                "category": "food", "is_internal_transfer": False, "note": None}],
                columns=list(CANONICAL_TX_COLUMNS))
            validate_forecast(predict_next_7d(probe, "probe", date(2026, 1, 28), loaded, date(2026, 1, 1)))
            # Cover the full category vocabulary, not only the sample category.
            for category in CANONICAL_CATEGORIES:
                if category == "transfer":
                    continue
                probe["category"] = category
                scored = validate_anomalies(detect_anomalies(probe, "probe", loaded))
                if scored.status != "ok" or len(scored.items) != 1:
                    raise ValueError("Model bundle did not score the probe transaction")
        except Exception as exc:
            loaded = LoadedBundle(None, True, "fallback-baseline", f"{type(exc).__name__}: {exc}")
    if loaded.fallback_only:
        logger.warning("ML baseline fallback: version=%s reason=%s", loaded.version, loaded.error_message)
    else:
        logger.info("ML bundle ready: version=%s forecast=%s", loaded.version, loaded.bundle.selected_forecast_name)
    return loaded
