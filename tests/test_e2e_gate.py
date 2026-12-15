"""Release-gate failures must never be mistaken for complete acceptance."""

import json
import subprocess
import sys

import pytest

from scripts.ci.run_e2e import REQUIRED_STAGES, auto_passed, cases_complete, result_code, verify_build


def test_fresh_flutter_sdk_welcome_does_not_hide_pinned_revision():
    from scripts.ci.run_e2e import FLUTTER_REVISION, flutter_version_output
    body = json.dumps({"frameworkRevision": FLUTTER_REVISION, "frameworkVersion": "3.50.2"})
    assert flutter_version_output("[!] Initializing Flutter...\nWelcome {not json}\n" + body)["frameworkRevision"] == FLUTTER_REVISION
    with pytest.raises(ValueError):
        flutter_version_output("No valid version output")


def test_missing_filtered_skipped_duplicate_and_teardown_error_are_rejected():
    rows = [{"nodeid": "a", "when": "call", "outcome": "passed"}]
    assert cases_complete(["a"], rows)
    assert not cases_complete([], [])
    assert not cases_complete(["a", "b"], rows)
    assert not cases_complete(["a"], rows + rows)
    assert not cases_complete(["a"], rows, ["omitted"])
    assert not cases_complete(["a"], [{**rows[0], "outcome": "skipped"}])
    assert not cases_complete(["a"], rows + [{"nodeid": "a", "when": "teardown", "outcome": "failed"}])


def test_full_success_requires_live_and_all_lanes():
    stages = [{"name": name, "status": "passed"} for name in REQUIRED_STAGES]
    assert auto_passed(stages)
    assert not auto_passed(stages[:-1])
    assert not auto_passed(stages + stages[:1])
    assert result_code("auto", "passed", "pending") == 0
    assert result_code("full", "passed", "pending") == 2
    assert result_code("full", "passed", "passed") == 0
    assert result_code("full", "passed", "failed") == 1
    assert result_code("full", "failed", "passed") == 1


def test_stale_build_and_bundle_modification_are_rejected(tmp_path):
    from scripts.ci.run_e2e import FLUTTER_REVISION, digest, write_json
    bundle = tmp_path / "main.dart.js"
    bundle.write_text("original")
    current = {"commit": "candidate", "content_sha256": "content"}
    write_json(tmp_path / "e2e-build.json", {**current, "flutter_revision": FLUTTER_REVISION,
                                            "bundle_sha256": digest(bundle)})
    assert verify_build(tmp_path, current)
    assert not verify_build(tmp_path, {**current, "commit": "different"})
    bundle.write_text("changed")
    assert not verify_build(tmp_path, current)


def test_live_pending_does_not_create_credentials_or_report_pass(tmp_path):
    from scripts.ci.e2e_live import run_live
    report = {}
    assert run_live(tmp_path, tmp_path, report, interactive=False) == "pending"
    assert not (tmp_path / "live-private").exists()


def test_live_movement_matching_uses_wallet_source_direction_amount_and_reference():
    from scripts.ci.e2e_live import match_transactions
    row = {"wallet_id":"mb", "source":"sepay", "amount_vnd":10000,
           "type":"income", "provider_content":"TEST E2EINabc"}
    assert match_transactions([row], "E2EINabc", 10000, "income", "mb") == [row]
    for change in ({"wallet_id":"other"}, {"source":"cash"}, {"amount_vnd":1}, {"type":"expense"},
                   {"provider_content":"unrelated"}):
        assert match_transactions([{**row, **change}], "E2EINabc", 10000, "income", "mb") == []


@pytest.mark.parametrize("body,extra", [
    ("def test_ok(): assert True\n", ["-k", "missing"]),
    ("import pytest\n@pytest.mark.skip(reason='incomplete')\ndef test_missing(): pass\n", []),
    ("import pytest\n@pytest.fixture\ndef fail():\n yield\n assert False\ndef test_ok(fail): pass\n", []),
])
def test_real_pytest_plugin_rejects_incomplete_execution(tmp_path, body, extra):
    from scripts.ci.run_e2e import ROOT, clean_environment
    file = tmp_path / "test_gate_probe.py"
    file.write_text(body)
    record = tmp_path / "record.json"
    result = subprocess.run([sys.executable, "-m", "pytest", str(file), "-q", "-o", "addopts=",
                             "-p", "scripts.ci.e2e_plugin", *extra], cwd=ROOT,
                            env={**clean_environment(), "SOMAY_E2E_PYTEST_RECORD": str(record)},
                            capture_output=True, timeout=30)
    assert result.returncode != 0
    assert json.loads(record.read_text())["complete"] is False
