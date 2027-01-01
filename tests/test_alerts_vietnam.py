"""Alerts that compare a payment only with the owner's own habits (F4 v1.1.0)."""

import json
from pathlib import Path
from shutil import copytree

import numpy as np
import pandas as pd
import pytest

from finance_api.ml_runtime import load_bundle
from finance_ml.features.anomaly_features import NUMERIC_ANOMALY_COLS, PERSONAL_ANOMALY_COLS, fit_anomaly_feature_state, transform_anomaly_features
from finance_ml.inference.predictor import detect_anomalies
from scripts import train_alerts_vietnam as alerts
from scripts.check_alert_groups import measure
from scripts.retrain import serves_dataset

NEW = alerts.OUTPUT


def payments(rows: list[tuple[str, float, str]]) -> pd.DataFrame:
    return pd.DataFrame([{"transaction_id": f"t{i}", "user_id": "u", "timestamp": at + ":00+07:00", "type": "expense", "amount_vnd": amount,
                          "category": category, "is_internal_transfer": False, "note": None} for i, (at, amount, category) in enumerate(rows)])


def usual_month() -> list[tuple[str, float, str]]:
    return [(f"2026-03-{day:02d}T12:{day:02d}", 40_000 + 5_000 * (day % 5), "food") for day in range(1, 29)]


@pytest.fixture(scope="module")
def bundle():
    loaded = load_bundle(NEW)
    assert not loaded.fallback_only, loaded.error_message
    return loaded


def found(rows, bundle) -> dict[str, list[str]]:
    return {item.transaction_id: item.reasons for item in detect_anomalies(payments(rows), "u", bundle).items if item.is_anomaly}


def test_only_own_habits_count():
    frame = payments(usual_month() + [("2026-03-29T12:00", 45_000, "health"), ("2026-03-30T12:00", 900_000, "food")])
    x, context = transform_anomaly_features(frame, fit_anomaly_feature_state(frame, personal=True))
    assert x.shape == (30, len(PERSONAL_ANOMALY_COLS)) and (x >= 0).all()
    assert (x[:5] == 0).all()  # No habits are known yet.
    assert x[28, :3].max() < 0.5  # A first payment to a doctor of an ordinary size is nothing special.
    assert x[29, :3].min() > 2
    assert list(NUMERIC_ANOMALY_COLS)[0] in context  # The reasons still read the earlier columns.


def test_later_payments_change_nothing():
    rows = usual_month()
    state = fit_anomaly_feature_state(payments(rows), personal=True)
    before, _ = transform_anomaly_features(payments(rows), state)
    after, _ = transform_anomaly_features(payments(rows + [("2026-04-02T12:00", 9_000_000, "food")]), state)
    np.testing.assert_allclose(before, after[:-1])


def test_unusual_payments_are_questioned_with_a_reason(bundle):
    big = found(usual_month() + [("2026-03-29T12:00", 900_000, "food")], bundle)
    assert "Lớn hơn mọi khoản chi trước đây của bạn" in big["t28"]
    many = found(usual_month() + [(f"2026-03-29T12:{i:02d}", 80_000, "food") for i in range(6)], bundle)
    assert any("trong 24 giờ" in reason for reasons in many.values() for reason in reasons)


def test_ordinary_payments_are_left_alone(bundle):
    assert found(usual_month() + [("2026-03-29T03:00", 50_000, "health"), ("2026-03-30T12:00", 30_000, "education")], bundle) == {}
    assert found([("2026-03-01T12:00", 50_000_000, "shopping")], bundle) == {}  # A new person's habits are unknown.


def test_both_bundles_only_contain_alert_models(bundle):
    earlier = load_bundle(alerts.EARLIER)
    rows = payments(usual_month() + [("2026-03-29T12:00", 900_000, "food")])
    # Scores captured before separating the detectors from the old mixed bundles.
    for loaded, threshold, score in [(bundle, 0.07106948416508295, 0.335859), (earlier, 0.07651422320743163, 0.081610)]:
        assert not loaded.fallback_only
        assert set(vars(loaded.bundle)) == {"version", "dataset_name", "anomaly_detector", "metadata"}
        detector = loaded.bundle.anomaly_detector
        assert len(detector.isolation_forest.estimators_) == 200
        assert detector.threshold == threshold
        result = detect_anomalies(rows, "u", loaded, ["t28"])
        assert result.items[0].is_anomaly and result.items[0].anomaly_score == score
    assert (bundle.version, earlier.version) == ("v1.1.0", "v1.0.0")


def test_earlier_benchmark_is_the_failed_condition():
    report = json.loads(alerts.REPORT.read_text(encoding="utf-8"))
    assert [name for name, passed in report["checks"].items() if not passed] == ["earlier_benchmark"]
    assert measure(NEW) == {"injected": 48, "found_before": 33, "wrong_before": 15, "found_after": 31, "wrong_after": 9}


def test_activation_needs_an_explicit_decision(tmp_path, monkeypatch):
    # The pointer is relative to its bundle. Windows temporary files may be on a different drive.
    monkeypatch.setattr(alerts, "OUTPUT", copytree(NEW, tmp_path / "model"))
    pointer = tmp_path / "active.json"
    with pytest.raises(SystemExit, match="earlier_benchmark"):
        alerts.activate(False, pointer)
    assert not pointer.exists()
    alerts.activate(True, pointer)
    assert load_bundle(pointer).version == "v1.1.0"
    assert not serves_dataset(pointer, "synthetic") and serves_dataset(Path(tmp_path / "none.json"), "synthetic")
