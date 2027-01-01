"""Reject readable but unusable model bundles before serving requests."""

import copy
from pathlib import Path

import joblib
import pytest

from finance_api.config import Settings
from finance_api.ml_runtime import load_bundle
from finance_ml.inference.loader import ModelBundleLoader


ROOT = Path(__file__).resolve().parents[1]


class InvalidEstimator:
    def __init__(self, output):
        self.output = output

    def predict(self, frame):
        if self.output == 'raise':
            raise ValueError('incompatible estimator')
        return [self.output] * len(frame)


@pytest.mark.parametrize('output', [float('nan'), float('inf'), -1.0, 'raise'])
def test_unusable_forecast_estimator_degrades_at_startup(tmp_path, output):
    loaded = ModelBundleLoader(ROOT / 'artifacts/models/active.json').load()
    bundle = copy.copy(loaded.bundle)
    bundle.forecast_estimator = InvalidEstimator(output)
    joblib.dump(bundle, tmp_path / 'bundle.joblib')
    actual = load_bundle(tmp_path)
    assert actual.fallback_only and actual.version == 'fallback-baseline'
    assert actual.bundle is None and actual.error_message


def test_unusable_anomaly_model_degrades_at_startup(tmp_path):
    loaded = ModelBundleLoader(ROOT / 'artifacts/models/active.json').load()
    bundle = copy.copy(loaded.bundle)
    bundle.anomaly_detector = None
    joblib.dump(bundle, tmp_path / 'bundle.joblib')
    actual = load_bundle(tmp_path)
    assert actual.fallback_only and actual.bundle is None


@pytest.mark.parametrize('version', ['', 'x' * 129, 3])
def test_invalid_bundle_version_degrades(tmp_path, version):
    bundle = copy.copy(ModelBundleLoader(ROOT / 'artifacts/models/active.json').load().bundle)
    bundle.version = version
    joblib.dump(bundle, tmp_path / 'bundle.joblib')
    assert load_bundle(tmp_path).fallback_only


def test_settings_model_pointer_from_environment(monkeypatch):
    monkeypatch.setenv('FINANCE_MODEL_POINTER', 'custom/active.json')
    assert Settings.from_env().model_pointer == Path('custom/active.json')


def test_model_readiness_and_fallback_are_logged_without_http_surface(tmp_path, caplog):
    import logging
    with caplog.at_level(logging.INFO):
        active = load_bundle(ROOT / 'artifacts/models/active.json')
        assert not active.fallback_only
        assert load_bundle(tmp_path / 'missing.json').fallback_only
    assert f'version={active.version} forecast=random_forest' in caplog.text
    assert 'ML baseline fallback' in caplog.text


@pytest.mark.parametrize('value', ['corrupt', float('nan'), -1])
def test_corrupt_category_statistics_degrade_before_first_real_request(tmp_path, value):
    bundle = copy.deepcopy(ModelBundleLoader(ROOT / 'artifacts/models/active.json').load().bundle)
    bundle.anomaly_detector.feature_state.cat_medians['shopping'] = value
    joblib.dump(bundle, tmp_path / 'bundle.joblib')
    assert load_bundle(tmp_path).fallback_only
