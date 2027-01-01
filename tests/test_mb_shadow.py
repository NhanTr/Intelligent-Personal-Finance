"""Synthetic probes only. No personal files, app connections or final ML sets."""
from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from scripts import load_statement as mb
from scripts.mb_data import Entry, reconcile, snapshot
from scripts.mb_metrics import evaluate_events
from finance_ml.mb_shadow import (Answer, alert_metrics, classification_metrics,
                                  personal_threshold, simulate_rhythm, suggest)
from finance_ml.recurring import Payment, find_bills

AT = datetime(2026, 4, 8, 9, tzinfo=mb.VN)
DAY = timedelta(days=1)
PENDING = dict(category="other", candidates=[], reason="unclear_purpose", needs_review=True)


def event(i, moment=AT):
    return mb.Row(i, moment, f"test{i}", "expense", 50000, 0, "chuyen tien", "")


def live(row):
    return dict(ref=row.reference, type=row.kind, amount_vnd=row.amount, timestamp=row.moment.isoformat(),
                content="", category="food", confirmed_at=(row.moment + DAY).isoformat(), answered=None)


def test_merge_precedence_and_duplicate_rejection():
    rows = tuple(event(i) for i in range(4))
    statement = mb.Statement(0, 0, rows)
    labels = {0: ("transfer", True), 1: ("food", False), 2: ("transfer", True)}
    bank = live(rows[0])
    entries, counts = reconcile(statement, labels, [bank])
    assert [e.source for e in entries] == ["app", "manual", "preset", "unknown"]
    assert [e.label for e in entries] == ["food", "food", None, None]
    assert counts["matched"] == counts["overrides"] == 1
    assert entries[0].content == ""
    with pytest.raises(ValueError):
        reconcile(statement, labels, [bank, bank])
    for key, value in (("type", "income"), ("amount_vnd", 50001), ("ref", "another")):
        with pytest.raises(ValueError):
            reconcile(statement, labels, [{**bank, key: value}])


def test_snapshot_missing_db_never_creates(tmp_path):
    import sqlite3
    path = tmp_path / "missing.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        snapshot(path)
    assert not path.exists()


def test_ranking_keeps_review_and_uses_only_prior_same_direction_feedback():
    history = [Answer(AT - n * DAY, AT - DAY, "expense", 50000, label) for n, label in
               [(30, "food"), (3, "health"), (10, "housing"), (13, "education")]]
    history += [Answer(AT - DAY, AT, "expense", 50000, "other"),
                Answer(AT - DAY, AT - DAY, "income", 50000, "salary")]
    out = suggest(AT, "expense", 50000, PENDING, history)
    assert out["needs_review"] and out["category"] == "other"
    assert [c["category"] for c in out["candidates"]] == ["food", "health", "housing"]
    assert suggest(AT, "expense", 50000, PENDING, []) == PENDING
    for decision in (dict(PENDING, needs_review=False), dict(PENDING, reason="conflicting_rules")):
        assert suggest(AT, "expense", 50000, decision, history) == decision


def test_corrections_and_abstentions_are_not_free_hits():
    auto = dict(PENDING, needs_review=False)
    metrics = classification_metrics([(auto, None), (auto, "other"), (auto, "food"), (PENDING, "other")])
    assert metrics["precision"] == .5 and metrics["coverage"] == .75
    assert metrics["corrections"] == 1 and metrics["top3_pending"] == 0
    assert alert_metrics([(True, None)])["precision"] is None
    assert alert_metrics([(True, True)] * 10 + [(False, None)])["recall"] is None
    assert alert_metrics([(True, True)] * 10 + [(False, True)] * 10)["recall"] == .5


def test_calibration_fallback_bounds_and_feedback():
    assert personal_threshold(.07, [(.1, False)] * 4) == .07
    assert personal_threshold(.07, [(.1, False)] * 5) == pytest.approx(.09)
    assert personal_threshold(.07, [(.1, False)] * 5 + [(.06, True)]) == .06


def test_f4_threshold_uses_only_feedback_available_before_scoring():
    events = [Entry(event(i, AT + i * DAY), "", "app", "food", AT + i * DAY,
                    (AT + i * DAY, False)) for i in range(8)]
    trial = SimpleNamespace(decisions={i: PENDING for i in range(8)},
                            scores={i: (.08 if i < 5 else .075, .07) for i in range(8)})
    scores = evaluate_events(events, trial, trial, AT + 4 * DAY)
    assert scores["B"]["F4"]["alerts"] == 3
    assert scores["C"]["F4"]["alerts"] == 0
    events = [replace(e, feedback=(AT + 9 * DAY, False)) for e in events]
    assert evaluate_events(events, trial, trial, AT + 4 * DAY)["C"]["F4"]["alerts"] == 3


def test_f4_excludes_transfers_and_unpaired_scores():
    events = [Entry(event(1), "", "app", "transfer", AT + DAY), Entry(event(2), "", "app", "food", AT + DAY)]
    trial = SimpleNamespace(decisions={1: PENDING, 2: PENDING}, scores={1: (.08, .07)})
    assert evaluate_events(events, trial, trial, AT - DAY)["B"]["F4"]["rows"] == 0


def test_simulation_is_separate_and_preserves_clock_support():
    frame, _ = next(simulate_rhythm([AT], date(2026, 1, 1)))
    assert set(frame.source) == {"ksms_mb_simulated"}
    assert set(frame.minute) == {540}
    assert all((date(2026, 1, 1) + int(day) * DAY).weekday() == AT.weekday() for day in frame.day)


def test_added_rare_recurring_case_is_separate_from_mb_results():
    rows = [Payment(str(m), date(2026, m, 8), 100000, "utilities", "internet")
            for m in range(1, 4)]
    assert find_bills(rows)[0].recognized


def test_replay_sandbox_end_to_end_without_bank():
    from scripts.mb_replay import run
    from scripts.mb_shadow import prefix_hash
    entries = []
    balance = 0
    for month in range(1, 7):
        for kind, category, amount, sign in (("income", "salary", 5000000, 1), ("expense", "utilities", 99000, -1)):
            moment = AT.replace(month=month, day=5 if sign == 1 else 8)
            number = len(entries) + 1
            balance += sign * amount
            row = mb.Row(number, moment, f"probe{number}", kind, amount, balance, "internet", "")
            entries.append(Entry(row, row.content, "manual", category, moment + timedelta(hours=1)))
    statement = mb.Statement(0, balance, tuple(e.row for e in entries))
    trial = run(statement, entries, True)
    assert trial.checks["f4_assessed"] == 6
    assert trial.checks["recurring"] >= 1
    assert trial.checks["budget_fixture"] and trial.checks["synthetic_bill_detected"]
    assert trial.checks["savings_options"] == 3
    assert prefix_hash(entries[:8], AT) == prefix_hash(entries, AT)
    assert prefix_hash(entries[1:], AT) != prefix_hash(entries, AT)
