"""Record actual pytest collection/outcomes; filtered, skipped or incomplete suites fail."""
import json
import os
from pathlib import Path


def pytest_configure(config):
    config._e2e_collection = []
    config._e2e_reports = []
    config._e2e_deselected = []


def pytest_collection_finish(session):
    session.config._e2e_collection = [item.nodeid for item in session.items]


def pytest_deselected(items):
    if items:
        items[0].config._e2e_deselected.extend(item.nodeid for item in items)


def pytest_runtest_logreport(report):
    _REPORTS.append({'nodeid': report.nodeid, 'when': report.when,
                     'outcome': report.outcome, 'seconds': report.duration,
                     'wasxfail': getattr(report, 'wasxfail', None)})


_REPORTS = []


def pytest_sessionfinish(session, exitstatus):
    items = session.config._e2e_collection
    calls = [r for r in _REPORTS if r['when'] == 'call']
    complete = (bool(items) and not session.config._e2e_deselected
                and len(items) == len(set(items))
                and sorted(r['nodeid'] for r in calls) == sorted(items)
                and all(r['outcome'] == 'passed' and not r['wasxfail'] for r in _REPORTS))
    path = os.environ.get('SOMAY_E2E_PYTEST_RECORD')
    if path:
        Path(path).write_text(json.dumps({'collected': items, 'deselected': session.config._e2e_deselected,
                                        'reports': _REPORTS, 'complete': complete,
                                        'pytest_exit_code': int(exitstatus)}, indent=2), encoding='utf-8')
    if path and not complete:
        session.exitstatus = 1
