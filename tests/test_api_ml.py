"""K3 HTTP inference and persistent feedback against the real demo bundle."""

import csv
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from io import StringIO
import json
from pathlib import Path
import sqlite3
import threading

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from finance_api.app import create_app
from finance_api.ml_models import transaction_fingerprint
from finance_ml.inference.loader import LoadedBundle, ModelBundleLoader
from finance_ml.inference.predictor import predict_next_7d
from finance_ml.schema import FeedbackRecord
from test_api_auth import (assert_schema, bearer, clock, db, login, template_db)  # noqa: F401


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(db, clock):
    with TestClient(create_app(db.path, clock=clock)) as result:
        yield result


def test_real_forecast_anomaly_feedback_export_and_restart(client, db, clock):
    headers = bearer(login(client))
    forecast = client.get('/forecast?as_of_date=2026-08-21', headers=headers)
    assert forecast.status_code == 200
    assert_schema(forecast, 'ForecastResult')
    assert forecast.json()['status'] == 'ok'
    assert forecast.json()['predicted_total_vnd'] == pytest.approx(709187.02)
    assert forecast.json()['forecast_end_date'] == '2026-08-28'
    batch = client.get('/anomalies', headers=headers)
    assert batch.status_code == 200
    assert_schema(batch, 'AnomalyBatchResult')
    alert = next(item for item in batch.json()['items'] if item['is_anomaly'])
    detail = client.get('/anomalies', params={'transaction_id': alert['transaction_id']}, headers=headers)
    payload = {'is_confirmed_anomaly': True, 'model_version': detail.json()['model_version'],
               'transaction_fingerprint': detail.headers['Transaction-Fingerprint']}
    url = f"/anomalies/{alert['transaction_id']}/feedback"
    saved = client.post(url, headers=headers, json=payload)
    assert saved.status_code == 200
    assert_schema(saved, 'FeedbackRecord')
    assert client.post(url, headers=headers, json=payload).json() == saved.json()
    exported = client.get('/feedback/export', headers=headers)
    rows = list(csv.DictReader(StringIO(exported.text)))
    assert rows == [{**saved.json(), 'is_confirmed_anomaly': 'true'}]
    with TestClient(create_app(db.path, clock=clock)) as restarted:
        assert restarted.get('/feedback/export', headers=headers).text == exported.text


def alert_detail(client, headers, *, flagged=True):
    batch = client.get('/anomalies', headers=headers).json()
    item = next(item for item in batch['items'] if item['is_anomaly'] == flagged)
    tid = item['transaction_id']
    detail = client.get('/anomalies', params={'transaction_id': tid}, headers=headers)
    payload = {'is_confirmed_anomaly': True, 'model_version': detail.json()['model_version'],
               'transaction_fingerprint': detail.headers['Transaction-Fingerprint']}
    return tid, payload


def error(reply, status, code):
    assert reply.status_code == status, reply.text
    assert reply.json()['error']['code'] == code
    assert_schema(reply, 'ErrorResponse')


def feedback_rows(db):
    with db.connect() as conn:
        return [tuple(r) for r in conn.execute('SELECT * FROM anomaly_feedback ORDER BY user_id,transaction_id,model_version')]


@pytest.mark.parametrize('url', ['/forecast', '/anomalies', '/feedback/export'])
def test_get_endpoints_require_live_session(client, clock, url):
    for token in [None, 'Bearer invalid']:
        error(client.get(url, headers={'Authorization': token} if token else {}), 401, 'UNAUTHENTICATED')
    headers = bearer(login(client))
    assert client.post('/auth/logout', headers=headers).status_code == 204
    error(client.get(url, headers=headers), 401, 'UNAUTHENTICATED')
    headers = bearer(login(client))
    clock.advance(8 * 3600)
    error(client.get(url, headers=headers), 401, 'UNAUTHENTICATED')


def test_feedback_requires_session_and_owner_first(client, db):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    url = f'/anomalies/{tid}/feedback'
    error(client.post(url, json=payload), 401, 'UNAUTHENTICATED')
    other = bearer(login(client, 'user_002'))
    error(client.post(url, headers=other, json={**payload, 'model_version': 'wrong'}), 404, 'NOT_FOUND')
    error(client.get('/anomalies', params=[('transaction_id', tid)], headers=other), 404, 'NOT_FOUND')
    assert feedback_rows(db) == []


@pytest.mark.parametrize('origin,days,status', [
    ('2026-01-27', 27, 'insufficient_data'), ('2026-01-28', 28, 'ok'),
    ('2025-12-31', 0, 'insufficient_data'), ('2026-08-22', 0, 'insufficient_data'),
])
def test_forecast_history_boundaries(client, origin, days, status):
    reply = client.get('/forecast', params={'as_of_date': origin}, headers=bearer(login(client)))
    assert reply.status_code == 200
    assert_schema(reply, 'ForecastResult')
    result = reply.json()
    assert (result['status'], result['days_available']) == (status, days)
    assert (result['predicted_total_vnd'] is None) == (status == 'insufficient_data')


@pytest.mark.parametrize('origin', ['garbage', '2026-02-30', '9999-12-25', '9999-12-31',
                                  '0', '1790006400', '2026-01-28T00:00:00Z'])
def test_forecast_invalid_dates(client, origin):
    error(client.get('/forecast', params={'as_of_date': origin}, headers=bearer(login(client))), 422, 'VALIDATION_ERROR')


def test_default_forecast_date_is_vietnam_date_and_does_not_use_demo_date(client, clock):
    clock.instant = datetime(2026, 8, 21, 18, tzinfo=timezone.utc)
    reply = client.get('/forecast', headers=bearer(login(client)))
    assert reply.json()['as_of_date'] == '2026-08-22'
    assert reply.json()['days_available'] == 0


def test_forecast_does_not_infer_metadata_from_transactions(client, db):
    headers = bearer(login(client))
    with db.connect() as conn, conn:
        conn.execute('''UPDATE users SET tracking_start_date=NULL,tracking_end_date=NULL,
            demo_dataset_id=NULL,demo_dataset_version=NULL,demo_forecast_as_of_date=NULL WHERE user_id='user_001' ''')
    reply = client.get('/forecast?as_of_date=2026-08-21', headers=headers)
    assert reply.json()['days_available'] == 0
    assert reply.json()['predicted_total_vnd'] is None


def test_confirmed_zero_spending_and_new_user_anomaly(client, db):
    headers = bearer(login(client))
    with db.connect() as conn, conn:
        conn.execute("DELETE FROM transactions WHERE user_id='user_001'")
    assert client.get('/anomalies', headers=headers).json()['items'] == []
    # A confirmed zero-spending window is valid even without expense rows.
    fallback = LoadedBundle(None, True, 'fallback-baseline')
    client.app.state.ml_bundle = fallback
    reply = client.get('/forecast?as_of_date=2026-01-28', headers=headers)
    assert reply.json()['status'] == 'fallback_baseline'
    assert reply.json()['predicted_total_vnd'] == 0


def test_anomaly_new_user_with_one_expense_uses_global_model(client, db):
    headers = bearer(login(client))
    with db.connect() as conn, conn:
        conn.execute("DELETE FROM transactions WHERE user_id='user_001'")
        conn.execute("""UPDATE users SET tracking_start_date=NULL,tracking_end_date=NULL,
            demo_dataset_id=NULL,demo_dataset_version=NULL,demo_forecast_as_of_date=NULL WHERE user_id='user_001'""")
    payload = dict(transaction_id='new', timestamp='2026-08-21T12:00:00+07:00', type='expense',
                   amount_vnd=50000, category='food', is_internal_transfer=False)
    assert client.post('/transactions', headers=headers, json=payload).status_code == 201
    scored = client.get('/anomalies', headers=headers).json()
    assert scored['status'] == 'ok' and scored['total_evaluated'] == 1
    assert client.get('/forecast?as_of_date=2026-08-21', headers=headers).json()['predicted_total_vnd'] is None


@pytest.mark.parametrize('kind', ['missing', 'bad_json', 'missing_bundle', 'corrupt_joblib', 'wrong_type', 'wrong_version'])
def test_unavailable_models_preserve_crud_forecast_and_export(db, clock, tmp_path, kind):
    pointer = tmp_path / 'active.json'
    if kind == 'bad_json':
        pointer.write_text('{', encoding='utf-8')
    elif kind != 'missing':
        pointer.write_text(json.dumps({'version': 'v1.0.0', 'bundle_dir': '.'}), encoding='utf-8')
        if kind == 'corrupt_joblib':
            (tmp_path / 'bundle.joblib').write_bytes(b'broken')
        elif kind == 'wrong_type':
            joblib.dump({'version': 'v1.0.0'}, tmp_path / 'bundle.joblib')
        elif kind == 'wrong_version':
            bundle = ModelBundleLoader(ROOT / 'artifacts/models/active.json').load().bundle
            joblib.dump(bundle, tmp_path / 'bundle.joblib')
            pointer.write_text(json.dumps({'version': 'v9', 'bundle_dir': '.'}), encoding='utf-8')
    with TestClient(create_app(db.path, clock=clock, model_pointer=pointer)) as client:
        headers = bearer(login(client))
        assert client.app.state.ml_bundle.fallback_only
        forecast = client.get('/forecast?as_of_date=2026-01-28', headers=headers)
        assert forecast.json()['status'] == 'fallback_baseline'
        assert forecast.json()['predicted_total_vnd'] == 1012000
        assert client.get('/forecast?as_of_date=2026-01-27', headers=headers).json()['status'] == 'insufficient_data'
        batch = client.get('/anomalies', headers=headers)
        assert batch.json()['status'] == 'model_unavailable'
        assert batch.json()['items'] == [] and 'Transaction-Fingerprint' not in batch.headers
        with db.connect() as conn:
            tid = conn.execute("SELECT transaction_id FROM transactions WHERE user_id='user_001' LIMIT 1").fetchone()[0]
        payload = dict(is_confirmed_anomaly=True, model_version='v1.0.0', transaction_fingerprint='0' * 64)
        error(client.post(f'/anomalies/{tid}/feedback', headers=headers, json=payload), 503, 'MODEL_UNAVAILABLE')
        error(client.post('/anomalies/absent/feedback', headers=headers, json=payload), 404, 'NOT_FOUND')
        assert client.get('/transactions', headers=headers).status_code == 200
        assert client.patch(f'/transactions/{tid}', headers=headers, json={'note': 'still works'}).status_code == 200
        assert len(client.get('/feedback/export', headers=headers).text.splitlines()) == 1
        assert feedback_rows(db) == []


def test_bundle_loaded_once_and_pointer_change_requires_restart(db, clock, tmp_path, monkeypatch):
    from finance_api import app as api_app
    from finance_api.ml_runtime import load_bundle
    pointer = tmp_path / 'active.json'
    pointer.write_text(json.dumps({'version': 'v1.0.0', 'bundle_dir': str(ROOT / 'artifacts/synthetic/models/v1.0.0')}))
    calls = []
    def load(path):
        calls.append(path)
        return load_bundle(path)
    monkeypatch.setattr(api_app, 'load_bundle', load)
    with TestClient(create_app(db.path, clock=clock, model_pointer=pointer)) as client:
        headers = bearer(login(client))
        pointer.write_text('{')
        for _ in range(2):
            assert client.get('/forecast?as_of_date=2026-08-21', headers=headers).json()['status'] == 'ok'
            assert client.get('/anomalies', headers=headers).json()['status'] == 'ok'
        assert calls == [pointer]
    with TestClient(create_app(db.path, clock=clock, model_pointer=pointer)) as client:
        assert client.app.state.ml_bundle.fallback_only
    assert calls == [pointer, pointer]


def test_forecast_matches_python_and_ignores_future_expenses(client, db):
    headers = bearer(login(client))
    before = client.get('/forecast?as_of_date=2026-01-28', headers=headers).json()
    frame = pd.read_csv(ROOT / 'data/demo/k1_demo_transactions.csv')
    expected = predict_next_7d(frame[frame.user_id == 'user_001'], 'user_001', date(2026, 1, 28),
                              client.app.state.ml_bundle, date(2026, 1, 1))
    assert before == expected.model_dump(mode='json')
    payload = dict(transaction_id='future', timestamp='2026-01-29T00:00:00+07:00', type='expense',
                   amount_vnd=9_007_199_254_740_991, category='food', is_internal_transfer=False)
    assert client.post('/transactions', headers=headers, json=payload).status_code == 201
    assert client.get('/forecast?as_of_date=2026-01-28', headers=headers).json() == before


def test_anomaly_target_filter_preserves_full_causal_history_and_fingerprint_rules(client, db):
    headers = bearer(login(client))
    batch = client.get('/anomalies', headers=headers)
    assert 'Transaction-Fingerprint' not in batch.headers
    items = batch.json()['items']
    target = items[-1]
    detail = client.get('/anomalies', params={'transaction_id': target['transaction_id']}, headers=headers)
    assert detail.json()['items'] == [target]
    assert 'Transaction-Fingerprint' in detail.headers
    repeated = client.get('/anomalies', params=[('transaction_id', target['transaction_id'])] * 2, headers=headers)
    assert 'Transaction-Fingerprint' not in repeated.headers
    multiple = client.get('/anomalies', params=[('transaction_id', x['transaction_id']) for x in items[:2]], headers=headers)
    assert 'Transaction-Fingerprint' not in multiple.headers
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM transactions WHERE user_id='user_001' AND type='income' LIMIT 1").fetchone()
    income = client.get('/anomalies', params={'transaction_id': row['transaction_id']}, headers=headers)
    assert income.json()['items'] == [] and 'Transaction-Fingerprint' not in income.headers
    error(client.get('/anomalies?transaction_id=absent', headers=headers), 404, 'NOT_FOUND')


@pytest.mark.parametrize('changes', [
    {'is_confirmed_anomaly': 'false'}, {'is_confirmed_anomaly': 1}, {'model_version': ''},
    {'model_version': 'a' * 129}, {'transaction_fingerprint': 'A' * 64}, {'transaction_fingerprint': 'x'},
    {'transaction_fingerprint': None}, {'user_id': 'user_002'}, {'created_at': 'forged'},
])
def test_strict_feedback_validation(client, db, changes):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    error(client.post(f'/anomalies/{tid}/feedback', headers=headers, json={**payload, **changes}), 422, 'VALIDATION_ERROR')
    assert feedback_rows(db) == []


def test_feedback_changes_label_and_keeps_older_version(client, db, clock):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    url = f'/anomalies/{tid}/feedback'
    first = client.post(url, headers=headers, json=payload).json()
    clock.advance(2)
    assert client.post(url, headers=headers, json=payload).json() == first
    with db.connect() as conn, conn:
        conn.execute('INSERT INTO anomaly_feedback VALUES (?,?,?,?,?)',
                     ('user_001', tid, 'older', 1, first['created_at']))
    second = client.post(url, headers=headers, json={**payload, 'is_confirmed_anomaly': False})
    assert second.status_code == 200
    assert second.json()['is_confirmed_anomaly'] is False
    assert second.json()['created_at'] != first['created_at']
    assert second.json()['created_at'].endswith('+07:00')
    rows = list(csv.DictReader(StringIO(client.get('/feedback/export', headers=headers).text)))
    assert len(rows) == 2 and {r['model_version'] for r in rows} == {payload['model_version'], 'older'}
    assert [FeedbackRecord.model_validate(r).is_confirmed_anomaly for r in rows] == [True, False]


@pytest.mark.parametrize('change,expected', [
    ({'model_version': 'old'}, 'MODEL_VERSION_CONFLICT'),
    ({'transaction_fingerprint': '0' * 64}, 'STALE_TRANSACTION'),
])
def test_feedback_conflict_writes_nothing(client, db, change, expected):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    error(client.post(f'/anomalies/{tid}/feedback', headers=headers, json={**payload, **change}), 409, expected)
    assert feedback_rows(db) == []


def test_non_alert_and_stale_priority(client, db):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers, flagged=False)
    url = f'/anomalies/{tid}/feedback'
    error(client.post(url, headers=headers, json=payload), 409, 'NOT_AN_ALERT')
    original = client.get(f'/transactions/{tid}', headers=headers).json()
    assert client.patch(f'/transactions/{tid}', headers=headers, json={'amount_vnd': original['amount_vnd'] + 1}).status_code == 200
    error(client.post(url, headers=headers, json=payload), 409, 'STALE_TRANSACTION')
    assert feedback_rows(db) == []


def test_two_users_same_id_are_isolated_in_scores_feedback_and_export(client, db):
    headers = bearer(login(client))
    other = bearer(login(client, 'user_002'))
    tid, payload = alert_detail(client, headers)
    original = client.get(f'/transactions/{tid}', headers=headers).json()
    original = {k:original[k] for k in ('transaction_id','timestamp','type','amount_vnd','category','is_internal_transfer','note')}
    original['amount_vnd'] = 8_000_000
    assert client.post('/transactions', headers=other, json=original).status_code == 201
    result = client.post(f'/anomalies/{tid}/feedback', headers=headers, json=payload)
    assert result.status_code == 200
    assert len(client.get('/feedback/export', headers=other).text.splitlines()) == 1
    assert client.get('/anomalies', params={'transaction_id': tid}, headers=other).json()['items'][0]['amount_vnd'] == 8_000_000


@pytest.mark.parametrize('change,keep', [
    ({'note': 'ghi chú'}, True), ({'timestamp': None}, True), ({'amount_vnd': 99999999}, False),
])
def test_real_feedback_invalidation_and_noop(client, db, change, keep):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    url = f'/anomalies/{tid}/feedback'
    assert client.post(url, headers=headers, json=payload).status_code == 200
    record = client.get(f'/transactions/{tid}', headers=headers).json()
    if change == {'timestamp': None}:
        change = {'timestamp': datetime.fromisoformat(record['timestamp']).astimezone(timezone.utc).isoformat()}
    assert client.patch(f'/transactions/{tid}', headers=headers, json=change).status_code == 200
    assert bool(feedback_rows(db)) == keep
    if keep:
        assert client.post(url, headers=headers, json=payload).status_code == 200
    assert client.delete(f'/transactions/{tid}', headers=headers).status_code == 204
    assert feedback_rows(db) == []


def test_feedback_insert_failure_rolls_back(client, db):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    with db.connect() as conn:
        conn.execute("""CREATE TRIGGER feedback_failure BEFORE INSERT ON anomaly_feedback
            BEGIN SELECT RAISE(ABORT,'injected feedback write failure'); END""")
    with TestClient(client.app, raise_server_exceptions=False) as safe:
        reply = safe.post(f'/anomalies/{tid}/feedback', headers=headers, json=payload)
    error(reply, 500, 'INTERNAL_ERROR')
    assert 'injected' not in reply.text and feedback_rows(db) == []


def test_fingerprint_matches_published_vector():
    assert transaction_fingerprint(dict(timestamp='2026-09-14T12:30:00Z', type='expense',
        amount_vnd=2450000, category='shopping')) == '09e2d86981a55596fba3beb9eaa2bd40d849fddd437e11fa61f20ad149266f98'


def test_single_alert_fingerprint_uses_same_snapshot_when_database_changes_before_scoring(client, db, monkeypatch):
    from finance_api import ml_service
    headers = bearer(login(client))
    tid, _ = alert_detail(client, headers)
    original_record = client.get(f'/transactions/{tid}', headers=headers).json()
    real_detect = ml_service.detect_anomalies
    def change_then_score(frame, user_id, bundle, targets=None):
        with db.connect() as conn, conn:
            conn.execute('UPDATE transactions SET amount_vnd=amount_vnd+1 WHERE user_id=? AND transaction_id=?', ('user_001', tid))
        return real_detect(frame, user_id, bundle, targets)
    with monkeypatch.context() as patch:
        patch.setattr(ml_service, 'detect_anomalies', change_then_score)
        detail = client.get('/anomalies', params={'transaction_id': tid}, headers=headers)
    assert detail.json()['items'][0]['amount_vnd'] == original_record['amount_vnd']
    assert detail.headers['Transaction-Fingerprint'] == transaction_fingerprint(original_record)
    payload = dict(is_confirmed_anomaly=True, model_version=detail.json()['model_version'],
                   transaction_fingerprint=detail.headers['Transaction-Fingerprint'])
    error(client.post(f'/anomalies/{tid}/feedback', headers=headers, json=payload), 409, 'STALE_TRANSACTION')
    assert feedback_rows(db) == []


def test_feedback_holds_write_lock_through_rescoring_and_upsert(client, db, monkeypatch):
    from finance_api import ml_service
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    scoring = threading.Event()
    attempted = threading.Event()
    real_detect = ml_service.detect_anomalies
    def blocked_writer():
        assert scoring.wait(5)
        connection = sqlite3.connect(db.path, timeout=0)
        try:
            with pytest.raises(sqlite3.OperationalError, match='locked'):
                connection.execute('UPDATE transactions SET amount_vnd=1 WHERE user_id=? AND transaction_id=?', ('user_001', tid))
        finally:
            connection.close()
            attempted.set()
    def rescore(frame, user_id, bundle, targets=None):
        scoring.set()
        assert attempted.wait(5)
        return real_detect(frame, user_id, bundle, targets)
    monkeypatch.setattr(ml_service, 'detect_anomalies', rescore)
    with ThreadPoolExecutor(max_workers=1) as pool:
        writer = pool.submit(blocked_writer)
        assert client.post(f'/anomalies/{tid}/feedback', headers=headers, json=payload).status_code == 200
        writer.result(timeout=5)
    assert len(feedback_rows(db)) == 1
    # A subsequent genuine PATCH must remove the just-saved label atomically.
    assert client.patch(f'/transactions/{tid}', headers=headers, json={'amount_vnd': 1}).status_code == 200
    assert feedback_rows(db) == []


def test_concurrent_identical_feedback_is_one_persistent_record(client, db):
    headers = bearer(login(client))
    tid, payload = alert_detail(client, headers)
    barrier = threading.Barrier(2)
    def save(_):
        barrier.wait(timeout=5)
        return client.post(f'/anomalies/{tid}/feedback', headers=headers, json=payload)
    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(save, range(2)))
    assert all(reply.status_code == 200 for reply in replies)
    assert replies[0].json() == replies[1].json()
    assert len(feedback_rows(db)) == 1


def test_forecast_metadata_and_history_share_one_read_snapshot(client, db, monkeypatch):
    headers = bearer(login(client))
    expected = client.get('/forecast?as_of_date=2026-08-21', headers=headers).json()
    with db.connect() as conn:
        assert conn.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    original_connect = client.app.state.db.connect
    writes = []
    def writer():
        with db.connect() as conn, conn:
            conn.execute("UPDATE transactions SET amount_vnd=amount_vnd+10000000 WHERE user_id='user_001'")
            conn.execute("UPDATE users SET tracking_end_date='2026-08-22' WHERE user_id='user_001'")
        writes.append(True)
    @contextmanager
    def intercepted():
        with original_connect() as conn:
            def trace(sql):
                if 'FROM transactions WHERE user_id=' in sql and not writes:
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        pool.submit(writer).result(timeout=5)
            conn.set_trace_callback(trace)
            yield conn
    # The writer uses the original DB wrapper, not the intercepted app wrapper.
    from finance_api.db import Database
    app_db = Database(db.path)
    monkeypatch.setattr(app_db, 'connect', intercepted)
    from finance_api.ml_service import OwnedMl
    from finance_api.repository import CurrentUser, public_user
    with db.connect() as conn:
        owner = CurrentUser(public_user(conn.execute("SELECT * FROM users WHERE user_id='user_001'").fetchone()), 'unused')
    actual = OwnedMl(app_db, owner, client.app.state.ml_bundle).forecast(date(2026, 8, 21))
    assert actual.model_dump(mode='json') == expected
    assert writes == [True]


def test_invalid_database_timestamp_returns_500_without_partial_inference(client, db):
    headers = bearer(login(client))
    with db.connect() as conn, conn:
        conn.execute("UPDATE transactions SET timestamp='invalid' WHERE user_id='user_001'")
    with TestClient(client.app, raise_server_exceptions=False) as safe:
        for url in ['/anomalies', '/forecast?as_of_date=2026-08-21']:
            reply = safe.get(url, headers=headers)
            error(reply, 500, 'INTERNAL_ERROR')
            assert 'invalid' not in reply.text


def test_unexpected_inference_failure_is_error_not_fabricated_fallback(client, monkeypatch):
    from finance_api import ml_service
    headers = bearer(login(client))
    def broken(*args, **kwargs):
        raise RuntimeError('sensitive model path')
    monkeypatch.setattr(ml_service, 'predict_next_7d', broken)
    with TestClient(client.app, raise_server_exceptions=False) as safe:
        result = safe.get('/forecast?as_of_date=2026-08-21', headers=headers)
    error(result, 500, 'INTERNAL_ERROR')
    assert 'sensitive' not in result.text


@pytest.mark.parametrize('timestamp', ['9999-01-01T12:00:00+07:00', '0001-01-01T07:00:00+07:00',
                                     '0001-01-02T00:00:00+07:00'])
def test_full_http_timestamp_range_can_be_scored_and_cannot_break_historical_forecast(client, timestamp):
    headers = bearer(login(client))
    expected = client.get('/forecast?as_of_date=2026-01-28', headers=headers).json()
    tx = dict(transaction_id='extreme', timestamp=timestamp, type='expense',
              amount_vnd=100, category='food', is_internal_transfer=False)
    assert client.post('/transactions', headers=headers, json=tx).status_code == 201
    scored = client.get('/anomalies?transaction_id=extreme', headers=headers)
    assert scored.status_code == 200
    assert scored.json()['items'][0]['transaction_id'] == 'extreme'
    assert scored.json()['items'][0]['timestamp'] == timestamp
    if timestamp.startswith('0001-01-01'):
        # A second early transaction exercises history-window subtraction near date.min.
        tx.update(transaction_id='early_second', timestamp='0001-01-01T08:00:00+07:00')
        assert client.post('/transactions', headers=headers, json=tx).status_code == 201
        assert client.get('/anomalies?transaction_id=early_second', headers=headers).status_code == 200
    assert client.get('/forecast?as_of_date=2026-01-28', headers=headers).json() == expected
