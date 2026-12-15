"""Run and verify the complete Flutter regression for issue #28."""

from argparse import ArgumentParser
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from shutil import copyfile
import subprocess
import sys
from xml.etree import ElementTree

QA = Path(__file__).resolve().parent
ROOT = QA.parents[1]
CACHE = ROOT / ".cache/issue-28"
EVIDENCE = QA / "evidence"
FINAL = CACHE / "regression-final.xml"
RUN = CACHE / "regression-final-run.json"
ACCEPTANCE = CACHE / "review-acceptance" / "receipt.json"
INPUTS = (
    "mobile/build/web/main.dart.js",
    "src/finance_api/models.py",
    "scripts/ci/run_flutter_acceptance.py",
    "qa/issue-28/test_flutter_regression.py",
    "data/demo/k1_demo_manifest.json",
)
HISTORY = (
    "regression", "regression-adaptive", "regression-form",
    "regression-ui", "regression-csv", "regression-retry",
)
ACCEPTANCE_CASES = {"T01", "T05", "T06", "T08", "T10", "T11", "T12", "T16", "T22", "T27", "T31"}
CASE_TESTS = {'T02': ('test_invalid_transaction_form[T02]',),
 'T03': ('test_invalid_transaction_form[T03]',),
 'T04': ('test_invalid_transaction_form[T04]',),
 'T07': ('test_T07_combined_filters',),
 'T09': ('test_csv[T09]',),
 'T13': ('test_T13_T14_T42_account_isolation',),
 'T14': ('test_T13_T14_T42_account_isolation',),
 'T15': ('test_T15_requires_session',),
 'T17': ('test_T17_T37_dashboard_zero_and_new_spending',),
 'T18': ('test_savings_boundaries[T18]',),
 'T19': ('test_savings_boundaries[T19]',),
 'T20': ('test_savings_boundaries[T20]',),
 'T21': ('test_forecast_boundaries[T21-T40-day-27]', 'test_forecast_boundaries[T21-empty]'),
 'T23': ('test_T23_T40_model_fallback[missing]', 'test_T23_T40_model_fallback[corrupt]'),
 'T24': ('test_T24_T25_T27_T41_alert_details_and_feedback',),
 'T25': ('test_T24_T25_T27_T41_alert_details_and_feedback',),
 'T26': ('test_T26_T30_reject_stale_and_offline_feedback',),
 'T28': ('test_T28_missing_seed_csv',),
 'T29': ('test_csv[T29]',),
 'T30': ('test_T26_T30_reject_stale_and_offline_feedback',),
 'T32': ('test_csv[T32]',),
 'T33': ('test_csv[T33]',),
 'T34': ('test_csv[T34]',),
 'T35': ('test_csv[T35]',),
 'T36': ('test_csv[T36]',),
 'T37': ('test_T17_T37_dashboard_zero_and_new_spending',),
 'T38': ('test_savings_boundaries[T38]',),
 'T39': ('test_savings_boundaries[T39-zero]', 'test_savings_boundaries[T39-negative]'),
 'T40': ('test_forecast_boundaries[T40-day-28]',
         'test_forecast_boundaries[T21-T40-day-27]',
         'test_T23_T40_model_fallback[missing]',
         'test_T23_T40_model_fallback[corrupt]'),
 'T41': ('test_T41_empty_alerts', 'test_T24_T25_T27_T41_alert_details_and_feedback'),
 'T42': ('test_T13_T14_T42_account_isolation',)}


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def read_json(path):
    require(path.is_file(), f"Missing evidence: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def snapshot():
    return {
        "base_sha": git("rev-parse", "HEAD").decode().strip(),
        "base_tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "worktree_dirty": bool(git("status", "--porcelain")),
        "runtime_patch_sha256": sha256(git("diff", "--binary", "HEAD", "--", "src", "mobile")).hexdigest(),
        "input_sha256": {path: digest(ROOT / path) for path in INPUTS},
    }


def run_final():
    require(not FINAL.exists() and not RUN.exists(),
            "Archive the existing regression-final.xml and regression-final-run.json before rerunning.")
    CACHE.mkdir(parents=True, exist_ok=True)
    before = snapshot()
    started = datetime.now(timezone.utc).isoformat()
    command = ["-m", "pytest", "qa/issue-28/test_flutter_regression.py", "-vv", "--tb=short",
               "--junitxml", ".cache/issue-28/regression-final.xml"]
    env = {**os.environ, "SOMAY_REGRESSION_OUTPUT": str(CACHE / "regression-final")}
    result = subprocess.run([sys.executable, *command], cwd=ROOT, env=env, check=False)
    unchanged = before == snapshot()
    write_json(RUN, {
        **before,
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "command": command,
        "pytest_exit_code": result.returncode,
        "inputs_unchanged": unchanged,
        "junit_sha256": digest(FINAL) if FINAL.exists() else None,
    })
    require(unchanged and result.returncode == 0,
            "Final Flutter regression failed or inputs changed. Inspect the original JUnit.")


def junit(path):
    require(path.is_file(), f"Missing JUnit: {path}")
    fields = ("tests", "failures", "errors", "skipped")
    root = ElementTree.parse(path).getroot()
    totals = {field: sum(int(suite.get(field, "0")) for suite in root.iter("testsuite")) for field in fields}
    names = Counter(case.attrib["name"] for case in root.iter("testcase"))
    incomplete = any(
        result.tag in {"failure", "error", "skipped"}
        for case in root.iter("testcase") for result in case
    )
    return totals, names, incomplete


def verify_final():
    expected = set().union(*CASE_TESTS.values())
    require(len(expected) == 29, "The case mapping must cover all 29 regression tests.")
    totals, names, incomplete = junit(FINAL)
    require(totals == {"tests": len(expected), "failures": 0, "errors": 0, "skipped": 0}
            and names == Counter(expected) and not incomplete,
            "The final JUnit must contain each of the 29 expected tests exactly once, all passed.")
    run = read_json(RUN)
    require(run["junit_sha256"] == digest(FINAL) and run["pytest_exit_code"] == 0
            and run["inputs_unchanged"] is True, "The final JUnit does not match its successful run receipt.")
    require(all(run.get(key) == value for key, value in snapshot().items()),
            "Current checkout inputs differ from the final regression receipt.")
    return {**run, **totals, "junit": FINAL.name}


def check_acceptance(path, build, manifest):
    receipt = read_json(path)
    require(receipt["flutter_js_sha256"] == build and receipt["manifest_sha256"] == manifest
            and len(receipt["flows"]) == 5 and receipt["date_only_entry"] == "rejected"
            and receipt["timestamp_after_picker"] == "2026-11-14T12:34:56.123456+07:00"
            and receipt["duplicate_import"] == "rejected"
            and receipt["cross_account_saved_budget"] == "isolated",
            f"Invalid Flutter acceptance receipt: {path}")
    return receipt


def assemble(write=False):
    final = verify_final()
    inputs = final["input_sha256"]
    build = inputs[INPUTS[0]]
    manifest = inputs[INPUTS[-1]]
    clean = check_acceptance(EVIDENCE / "receipt.json", build, manifest)
    require(clean["worktree_dirty"] is False, "The baseline receipt must be from a clean checkout.")
    current = check_acceptance(ACCEPTANCE, build, manifest)
    require(current["sha"] == final["base_sha"] and current["git_tree_sha"] == final["base_tree"]
            and current["worktree_dirty"] == final["worktree_dirty"],
            "The review acceptance must match the final regression checkout.")

    latency = read_json(EVIDENCE / "latency.json")
    require(len(latency) == 2 and all(
        len(route["samples_ms"]) == 20 and max(route["samples_ms"]) <= 3000 for route in latency.values()
    ), "The clean baseline is missing its 40 passing latency samples.")
    require("+15: All tests passed" in (CACHE / "flutter-tests.log").read_text(encoding="utf-8-sig"),
            "The Flutter unit test log is incomplete.")
    backend, _, failed = junit(CACHE / "backend.xml")
    require(backend == {"tests": 17, "failures": 0, "errors": 0, "skipped": 0} and not failed,
            "The baseline Python checks did not pass.")
    timestamp, _, failed = junit(CACHE / "timestamp-api.xml")
    require(timestamp["tests"] > 0 and not failed and not any(
        timestamp[key] for key in ("failures", "errors", "skipped")
    ), "The localized timestamp API checks did not pass.")

    historical = {}
    for name in HISTORY:
        path = CACHE / (name + ".xml")
        if path.is_file():
            historical[path.name] = junit(path)[0]

    recording = read_json(ROOT / "docs/issue-27/demo/recording.json")
    demo = read_json(CACHE / "artifact-check.json")
    require(recording["sha"] == demo["recorded_source_sha"] and recording["flutter_js_sha256"] == build,
            "The recorded video uses a different Flutter bundle.")
    require(demo["video_sha256"] == digest(ROOT / "docs/issue-27/demo/so-may-f1-f5.webm")
            and demo["powerpoint_sha256"] == digest(ROOT / "docs/issue-27/so-may-demo.pptx"),
            "Demo assets differ from the playback and slide verification.")

    matrix = QA / "ma-tran-hoi-quy.csv"
    with matrix.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    require(len(rows) == 42 and {row["id"] for row in rows} == ACCEPTANCE_CASES | CASE_TESTS.keys()
            and all(row["candidate_status"] == "not_run" for row in rows)
            and sum(row["critical"] == "True" for row in rows) == 39,
            "The develop preflight must preserve the complete matrix and untested candidate status.")
    records = []
    for row in rows:
        case = row["id"]
        row["flutter_preflight"] = "passed"
        if case in ACCEPTANCE_CASES:
            row["evidence"] = "evidence/review-acceptance.json"
            record = {"id": case, "result": "passed", "source": "review-acceptance.json"}
        else:
            row["evidence"] = "evidence/flutter-regression.json"
            record = {"id": case, "result": "passed", "source": FINAL.name, "tests": list(CASE_TESTS[case])}
        records.append(record)
        if case == "T09":
            row["observed"] = (
                "HTTP 422, báo timestamp dòng 3 bằng tiếng Việt, tiền dòng 4 và danh mục dòng 5. "
                "SQLite giữ nguyên khi tệp có cả dòng hợp lệ."
            )
        if case == "T27":
            row["observed"] = (
                "API khởi động với DB mới, Chromium tải Flutter Web cùng origin và đi qua F1–F5. "
                "Bộ hồi quy chạy lại API và đọc được phản hồi đã lưu."
            )

    files = {
        "csv-rollback.png": CACHE / "regression-final/csv[T09]/browser-1.png",
        "model-unavailable.png": CACHE / "regression-final/T23_T40_model_fallback[missing]/model-unavailable.png",
        "stale-feedback.png": CACHE / "regression-final/T26_T30_reject_stale_and_offline_feedback/stale-feedback.png",
    }
    for path in files.values():
        require(path.is_file(), f"Missing screenshot from the complete regression: {path}")

    data = {
        "develop_sha": clean["sha"], "develop_tree": clean["git_tree_sha"],
        "flutter_bundle_sha256": build, "manifest_sha256": manifest,
        "clean_acceptance_started_at": clean["started_at"],
        "environment": {"platform": platform.platform(), "python": platform.python_version(),
                        "flutter": "3.50.2", "chromium": current["chromium"]},
        "scope": "local review on develop base; release candidate not selected",
        "full_regression": final, "initial_attempts": historical,
        "case_rule": "Use the complete passing JUnit for supplemental cases, never the union of retries.",
        "cases_by_status": {"passed": len(rows)}, "critical_passed": 39, "critical_total": 39,
        "candidate_cases_run": 0, "cases": records, "flutter_unit_passed": 15,
        "backend_junit_totals": backend, "timestamp_api_junit_totals": timestamp,
        "raw_local_junit": [*historical, FINAL.name, "backend.xml", "timestamp-api.xml"],
        "demo_artifacts": demo,
    }
    if write:
        for name, path in files.items():
            copyfile(path, EVIDENCE / name)
        copyfile(ACCEPTANCE, EVIDENCE / "review-acceptance.json")
        write_json(EVIDENCE / "flutter-regression.json", data)
        with matrix.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    print(f"Verified {len(rows)}/42 cases, 39/39 critical, and the complete {final['tests']}/29 JUnit.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run-final", action="store_true", help="Run pytest and capture final provenance")
    parser.add_argument("--write", action="store_true", help="Update the evidence and matrix after verification")
    args = parser.parse_args()
    raise SystemExit("Historical issue-28 assembler is read-only. Use scripts/ci/run_e2e.py for current acceptance.")
    require(not (args.run_final and args.write), "Run and assemble are separate operations.")
    if args.run_final:
        run_final()
    else:
        assemble(write=args.write)
