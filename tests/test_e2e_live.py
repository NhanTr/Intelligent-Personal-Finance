"""Live acceptance must preserve money instructions and require observed evidence."""

import json

from cryptography.fernet import Fernet
import pytest

from finance_api.db import Database
from scripts.ci.e2e_live import (
    LiveState, assert_preserved, assert_classification, clear_live_result,
)


def test_existing_database_without_key_is_not_rekeyed(tmp_path):
    Database(tmp_path / "personal.sqlite3").initialize()
    with pytest.raises(ValueError, match="key"):
        LiveState(tmp_path)
    assert not (tmp_path / "key.secret").exists()


def test_wrong_key_is_detected_before_starting_services(tmp_path):
    live = LiveState(tmp_path)
    live.save()
    (tmp_path / "key.secret").write_bytes(Fernet.generate_key())
    with pytest.raises(ValueError, match="key"):
        LiveState(tmp_path)


def test_interrupted_transfer_requires_recovery_without_issuing_again(tmp_path):
    live = LiveState(tmp_path)
    movement = live.plan("incoming", 10000)
    marker = movement["marker"]
    live.instruct("incoming")
    resumed = LiveState(tmp_path)
    assert resumed.plan("incoming", 10000)["marker"] == marker
    assert resumed.movement("incoming")["phase"] == "instructed"
    with pytest.raises(ValueError, match="already"):
        resumed.instruct("incoming")
    resumed.confirm("incoming")
    assert LiveState(tmp_path).movement("incoming")["phase"] == "confirmed"


def test_resume_cannot_change_amount_or_checkpoint(tmp_path):
    live = LiveState(tmp_path)
    live.plan("outgoing", 10000)
    with pytest.raises(ValueError, match="amount"):
        live.plan("outgoing", 20000)
    snapshot = {"wallets": [{"id": "mb", "amount": 123}], "checkpoints": ["original"]}
    live.freeze_baseline(snapshot)
    LiveState(tmp_path).freeze_baseline(snapshot)
    with pytest.raises(AssertionError, match="baseline"):
        live.freeze_baseline({**snapshot, "checkpoints": ["changed"]})


def test_existing_row_without_offline_proof_never_certifies_restart(tmp_path):
    live = LiveState(tmp_path)
    live.plan("outgoing", 10000)
    live.instruct("outgoing")
    live.confirm("outgoing")
    with pytest.raises(AssertionError, match="restart"):
        live.complete_restart("tx")


def test_catchup_requires_new_webhook_and_absence_before_restart(tmp_path):
    live = LiveState(tmp_path)
    live.plan("outgoing", 10000)
    live.instruct("outgoing")
    live.confirm("outgoing")
    live.begin_outage("2026-12-13T10:00:00+00:00")
    with pytest.raises(AssertionError):
        live.record_offline_event(1, "2026-12-13T09:59:59+00:00", row_exists=False)
    with pytest.raises(AssertionError):
        live.record_offline_event(1, "2026-12-13T10:00:01+00:00", row_exists=True)
    live.record_offline_event(1, "2026-12-13T10:00:01+00:00", row_exists=False)
    live.begin_restart("2026-12-13T10:00:02+00:00")
    resumed = LiveState(tmp_path)
    resumed.complete_restart("tx")
    assert LiveState(tmp_path).data["restart"]["transaction_id"] == "tx"


def bank_row(identity="planned", **changes):
    return {"transaction_id": identity, "provider_transaction_id": identity, "wallet_id": "mb",
            "source": "sepay", "timestamp": "2026-12-13T10:00:00+00:00", "type": "expense",
            "amount_vnd": 10000, "category": "other", "is_internal_transfer": 0,
            "provider_content": "CAFE E2EOUT", "note": None, "classification_source": "default",
            "needs_review": 1, **changes}


def test_resync_allows_unrelated_arrivals_but_rejects_changed_or_duplicate_planned_rows():
    row = bank_row()
    assert_preserved([row], [row, bank_row("unrelated")])
    for changed in ({"amount_vnd": 1}, {"timestamp": "changed"}, {"type": "income"},
                    {"note": "lost"}, {"category": "food"}, {"provider_transaction_id": "different"}):
        with pytest.raises(AssertionError):
            assert_preserved([row], [bank_row(**changed)])
    with pytest.raises(AssertionError):
        assert_preserved([row], [row, row])
    with pytest.raises(AssertionError):
        assert_preserved([row], [])


def test_classification_is_independent_of_provider_simulation():
    assert_classification(bank_row(category="food", classification_source="rule", needs_review=0), "food")
    with pytest.raises(AssertionError):
        assert_classification(bank_row(), "food")
    with pytest.raises(AssertionError):
        assert_classification(bank_row(category="transfer", is_internal_transfer=1), "food")


def test_pending_attempt_removes_stale_pass_and_public_summary(tmp_path):
    summary = tmp_path / "live-summary.json"
    summary.write_text(json.dumps({"status": "passed"}))
    report = {"live": {"status": "passed"}, "message": "passed"}
    clear_live_result(tmp_path, report)
    assert "live" not in report and "message" not in report
    assert not summary.exists()


def test_resume_rejects_replaced_transaction_or_lost_completed_edit(tmp_path):
    live = LiveState(tmp_path)
    live.plan("outgoing", 10000)
    original = bank_row(category="food", classification_source="rule", needs_review=0)
    live.observe("outgoing", original)
    live.preserve_bank_rows([original])
    expected = bank_row(category="shopping", note="E2E-live-note", classification_source="manual", needs_review=0)
    live.data["edit_intent"] = expected
    live.complete_edit(expected, [expected])
    resumed = LiveState(tmp_path)
    resumed.observe("outgoing", expected)
    with pytest.raises(AssertionError):
        resumed.observe("outgoing", original)
    with pytest.raises(AssertionError):
        resumed.observe("outgoing", {**expected, "transaction_id": "recreated"})


def test_edit_recovery_cannot_replace_other_original_evidence(tmp_path):
    live = LiveState(tmp_path)
    live.plan("outgoing", 10000)
    row = bank_row(category="food", classification_source="rule", needs_review=0)
    other = bank_row("other")
    live.observe("outgoing", row)
    live.preserve_bank_rows([row, other])
    edited = {**row, "category": "shopping", "classification_source": "manual", "note": "edit"}
    live.data["edit_intent"] = edited
    live.save()
    with pytest.raises(AssertionError):
        LiveState(tmp_path).complete_edit(edited, [edited])
    resumed = LiveState(tmp_path)
    resumed.complete_edit(edited, [edited, other, bank_row("new")])
    assert resumed.data["edit_completed"] is True


@pytest.mark.parametrize("code,expected", [("MB", True), ("MBBank", True), ("MBB", True),
                                          ("Vietcombank", False), ("Techcombank", False), ("VPB", False)])
def test_live_account_must_be_mb(code, expected):
    from scripts.ci.e2e_live import is_mb
    assert is_mb(code) is expected


@pytest.mark.parametrize("outcome", ["pending", "failed", "changed"])
def test_full_runner_cannot_retain_a_pass_after_an_incomplete_attempt(tmp_path, monkeypatch, outcome):
    from scripts.ci import run_e2e, e2e_live
    run = tmp_path / ".cache/run"
    run.mkdir(parents=True)
    identity = {"commit": "current"}
    report = {"identity": identity, "web_dir": str(run), "stages": [],
              "summary": {"auto": "passed", "live": "passed", "full": "passed"},
              "live": {"status": "passed"}}
    (run / "report.json").write_text(json.dumps(report))
    (run / "live-summary.json").write_text(json.dumps(report["live"]))
    monkeypatch.setattr(run_e2e, "ROOT", tmp_path)
    monkeypatch.setattr(run_e2e, "identity", lambda: identity)
    monkeypatch.setattr(run_e2e, "verify_build", lambda *_: True)
    monkeypatch.setattr(run_e2e, "auto_passed", lambda _: True)
    captured = []
    monkeypatch.setattr(run_e2e, "render_report", lambda _, value: captured.append(value))
    def attempt(directory, web, value, **kwargs):
        on_disk = json.loads((directory / "report.json").read_text())
        assert on_disk["summary"]["live"] == "running"
        assert on_disk["summary"]["full"] == "pending_live"
        assert "live" not in on_disk
        value["live"] = {"status": "passed"}
        (directory / "live-summary.json").write_text(json.dumps(value["live"]))
        if outcome == "failed":
            raise RuntimeError("private provider payload must not appear in the public report")
        if outcome == "changed":
            monkeypatch.setattr(run_e2e, "identity", lambda: {"commit": "changed"})
            return "passed"
        return "pending"
    def render(directory, value):
        (directory / "report.json").write_text(json.dumps(value))
        captured.append(value)
    monkeypatch.setattr(run_e2e, "render_report", render)
    monkeypatch.setattr(e2e_live, "run_live", attempt)
    assert run_e2e.main(["--mode", "full", "--resume", str(run)]) == (2 if outcome == "pending" else 1)
    assert "live" not in captured[0]
    assert not (run / "live-summary.json").exists()
    assert "private provider payload" not in json.dumps(captured[0])
