"""Run the complete automatic gate, optionally followed by a local MB acceptance."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import platform
import signal
import shutil
import subprocess
import sys
import time
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIRED_STAGES = (
    "python-tests", "flutter-analyze", "flutter-tests",
    "flutter-build", "f1-f5", "flutter-regression", "sepay",
)
# CI runs these on separate machines; its other jobs cover the remaining stages.
BROWSER_LANES = ("f1-f5", "flutter-regression", "sepay")
FLUTTER_REVISION = "7ba05ddf9b7af365a5d690bd7c42718d74a17a75"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()


def source_hash() -> str:
    paths = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT,
    ).decode("utf-8").split("\0")
    value = hashlib.sha256()
    for relative in sorted(set(filter(None, paths))):
        path = ROOT / relative
        if path.is_file():
            value.update(relative.encode() + b"\0" + path.read_bytes() + b"\0")
    return value.hexdigest()


def tree_hash() -> str:
    return hashlib.sha256((source_hash() + git("rev-parse", "HEAD") +
                           git("diff", "--cached", "--binary")).encode()).hexdigest()


def identity() -> dict:
    return {"commit": git("rev-parse", "HEAD"), "git_tree_sha": git("rev-parse", "HEAD^{tree}"),
            "content_sha256": source_hash(), "tree_sha": "TREE:" + tree_hash(),
            "dirty": bool(git("status", "--porcelain"))}


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cases_complete(expected: list[str], reports: list[dict], deselected=()) -> bool:
    calls = [row for row in reports if row["when"] == "call"]
    return (bool(expected) and not deselected and len(expected) == len(set(expected))
            and Counter(row["nodeid"] for row in calls) == Counter(expected)
            and all(row["outcome"] == "passed" and not row.get("wasxfail") for row in reports))


def auto_passed(stages: list[dict]) -> bool:
    return (Counter(stage["name"] for stage in stages) == Counter(REQUIRED_STAGES)
            and all(stage["status"] == "passed" for stage in stages))


def lane_passed(lane: str, stages: list[dict]) -> bool:
    """One browser lane on a verified build; never evidence for the complete gate."""
    return (lane in BROWSER_LANES
            and Counter(stage["name"] for stage in stages) == Counter(("flutter-build", lane))
            and all(stage["status"] == "passed" for stage in stages))


def result_code(mode: str, auto: str, live: str) -> int:
    if "failed" in (auto, live):
        return 1
    if auto != "passed" or (mode == "full" and live != "passed"):
        return 2
    return 0


def render_report(directory: Path, report: dict) -> None:
    for stage in report["stages"]:
        case_path = directory / stage["name"] / "cases.json"
        if case_path.exists():
            case_data = json.loads(case_path.read_text(encoding="utf-8"))
            stage["cases"] = [{"id": row["nodeid"], "state": row["outcome"], "seconds": row["seconds"]}
                              for row in case_data["reports"] if row["when"] == "call"]
    report["acceptance_criteria"] = [{"id": s["name"], "test_refs": [r["id"] for r in s.get("cases", [])]}
                                     for s in report["stages"]]
    report["negative_path_bindings"] = [r for s in report["stages"] for r in s.get("cases", [])
        if any(word in r["id"] for word in ("invalid", "failure", "fallback", "offline", "expiry", "isolation", "retry_after", "reconciliation"))]
    write_json(directory / "report.json", report)
    rows = []
    suite = ET.Element("testsuite", name="Sổ Mây E2E", tests="0", failures="0", skipped="0")
    failures = 0
    for stage in report["stages"]:
        rows.append(f"<tr><td>{html.escape(stage['name'])}</td><td>{stage['status']}</td>"
                    f"<td>{stage.get('seconds', 0):.1f}s</td><td>"
                    f"<a href='{html.escape(stage.get('log', ''))}'>log</a></td></tr>")
        case = ET.SubElement(suite, "testcase", name=stage["name"], time=str(stage.get("seconds", 0)))
        if stage["status"] != "passed":
            failures += 1
            ET.SubElement(case, "failure", message=stage.get("error", "Stage failed"))
    suite.set("tests", str(len(report["stages"])))
    suite.set("failures", str(failures))
    ET.ElementTree(suite).write(directory / "junit.xml", encoding="utf-8", xml_declaration=True)
    summary = report["summary"]
    text = ("<!doctype html><html lang='vi'><meta charset='utf-8'><title>Sổ Mây E2E</title>"
            "<style>body{font:16px system-ui;max-width:1100px;margin:40px auto;padding:16px}"
            "td,th{padding:10px;border:1px solid #ddd}table{border-collapse:collapse}code{overflow-wrap:anywhere}</style>"
            "<h1>Kết quả E2E Sổ Mây</h1>"
            f"<p>Tự động: <b>{summary['auto']}</b> · MB thật: <b>{summary['live']}</b> · "
            f"Toàn bộ: <b>{summary['full']}</b></p>"
            f"<p>Commit: <code>{html.escape(report['identity']['commit'])}</code></p>"
            f"<p>{html.escape(report.get('message', ''))}</p>"
            "<table><tr><th>Bộ kiểm tra</th><th>Kết quả</th><th>Thời gian</th><th>Minh chứng</th></tr>"
            + "".join(rows) + "</table><p><a href='report.json'>JSON</a> · <a href='junit.xml'>JUnit tổng hợp</a></p>"
            "<p>JUnit chi tiết và collection/outcome nằm trong thư mục từng bộ. "
            "Tự động dùng ngân hàng giả lập; kết quả này không thay nghiệm thu MB thật.</p></html>")
    (directory / "report.html").write_text(text, encoding="utf-8")


def clean_environment() -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("FINANCE_") and k not in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / "src")]))
    return env


def command(argv, cwd, log: Path, *, env=None, timeout=1200) -> dict:
    started = time.monotonic()
    print("+ " + " ".join(map(str, argv)), flush=True)
    with log.open("w", encoding="utf-8") as stream:
        try:
            process = subprocess.Popen(list(map(str, argv)), cwd=cwd, env=env or clean_environment(),
                                       stdout=stream, stderr=subprocess.STDOUT,
                                       start_new_session=os.name != "nt",
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            try:
                code = process.wait(timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=20)
                else:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=20)
                code = 1
        except (OSError, subprocess.TimeoutExpired) as error:
            stream.write(f"\n{type(error).__name__}: {error}\n")
            code = 1
    return {"command": list(map(str, argv)), "exit_code": code, "seconds": time.monotonic() - started,
            "output_sha256": digest(log), "status": "passed" if code == 0 else "failed"}


def flutter_version_output(output: str) -> dict:
    """Fresh SDKs can prepend welcome/progress lines to --machine output."""
    decoder = json.JSONDecoder()
    for match in __import__("re").finditer(r"\{", output):
        try:
            data, _ = decoder.raw_decode(output[match.start():])
        except ValueError:
            continue
        if isinstance(data, dict) and "frameworkRevision" in data:
            return data
    raise ValueError("Flutter did not return a machine-readable version object")


def flutter_executable() -> str:
    found = shutil.which("flutter")
    local = ROOT / ".cache/flutter/bin" / ("flutter.bat" if os.name == "nt" else "flutter")
    if not found and local.is_file():
        found = str(local)
    if not found:
        raise RuntimeError("Install Flutter 3.50.2 or place its SDK in .cache/flutter")
    result = subprocess.run([found, "--suppress-analytics", "--no-version-check", "--version", "--machine"], cwd=ROOT, capture_output=True,
                            text=True, encoding="utf-8", timeout=90, env=clean_environment())
    data = flutter_version_output(result.stdout)
    if result.returncode or data.get("frameworkRevision") != FLUTTER_REVISION:
        raise RuntimeError("Flutter SDK must match pinned revision " + FLUTTER_REVISION)
    return found


def build_manifest(web: Path) -> dict:
    return {"commit": git("rev-parse", "HEAD"), "content_sha256": source_hash(),
            "flutter_revision": FLUTTER_REVISION, "bundle_sha256": digest(web / "main.dart.js")}


def verify_build(web: Path, current: dict) -> bool:
    try:
        record = json.loads((web / "e2e-build.json").read_text(encoding="utf-8"))
        return (record["commit"] == current["commit"]
                and record["content_sha256"] == current["content_sha256"]
                and record["bundle_sha256"] == digest(web / "main.dart.js")
                and record["flutter_revision"] == FLUTTER_REVISION)
    except (OSError, ValueError, KeyError):
        return False


def check_receipt(lane: str, receipt: dict, dirty: bool) -> bool:
    """Script exit codes alone cannot substitute for their expected observations."""
    if lane == "f1-f5":
        return (receipt.get("forecast_vnd") == 4960000 and receipt.get("savings_months") == [10, 8, 7]
                and receipt.get("transaction_upload_ui") == "absent" and receipt.get("worktree_dirty") is dirty)
    return all(receipt.get(key) is True for key in (
        "personal_login", "cash_checkpoint_ui", "v2_sync", "hmac_webhook", "worker_background",
        "separate_gateway", "bank_editor_locks_ui", "bank_note_edit_ui", "theme_switching_ui",
        "personal_account_label_ui", "duplicate_webhook", "disconnect_ui"))


def run_auto(directory: Path, report: dict, prebuilt: Path | None = None, lane: str | None = None) -> Path:
    if lane and not prebuilt:
        raise ValueError("A single lane needs --web-dir with a matching build")
    env = clean_environment()
    web = prebuilt or directory / "web"

    def stage(name, argv, *, cwd=ROOT, pytest=False, extra_env=None):
        target = directory / name
        target.mkdir()
        lane_env = {**env, **(extra_env or {})}
        if pytest:
            lane_env["SOMAY_E2E_PYTEST_RECORD"] = str(target / "cases.json")
            argv = [*argv, "-p", "scripts.ci.e2e_plugin", "--junitxml", str(target / "junit.xml")]
        result = command(argv, cwd, target / "run.log", env=lane_env)
        result.update(name=name, log=f"{name}/run.log")
        if pytest:
            try:
                cases = json.loads((target / "cases.json").read_text(encoding="utf-8"))
                if not cases_complete(cases["collected"], cases["reports"], cases["deselected"]):
                    raise ValueError("Missing, filtered, skipped, duplicate or incomplete cases")
                if name == "flutter-regression":
                    expected = json.loads((ROOT / "qa/e2e/required-cases.json").read_text(encoding="utf-8"))["cases"]
                    if Counter(expected) != Counter(cases["collected"]):
                        raise ValueError("Required E2E case manifest differs from actual collection")
                result["case_count"] = len(cases["collected"])
                result["evidence_sha256"] = {name: digest(target / name) for name in ("cases.json", "junit.xml")}
            except (OSError, ValueError, KeyError) as error:
                result.update(status="failed", error=str(error))
        report["stages"].append(result)
        report["summary"]["auto"] = "running"
        render_report(directory, report)
        if result["status"] != "passed":
            raise RuntimeError(f"{name} failed; see {target / 'run.log'}")
        return target

    if not lane:
        stage("python-tests", [sys.executable, "-m", "pytest", "tests", "-v", "-o", "addopts="], pytest=True)
        flutter = flutter_executable()
        setup = command([flutter, "--suppress-analytics", "--no-version-check", "pub", "get", "--enforce-lockfile"],
                        ROOT / "mobile", directory / "flutter-dependencies.log")
        if setup["exit_code"]:
            raise RuntimeError("Flutter dependency installation failed")
        prefix = [flutter, "--suppress-analytics", "--no-version-check"]
        stage("flutter-analyze", [*prefix, "analyze", "--no-pub", "--no-fatal-infos"], cwd=ROOT / "mobile")
        stage("flutter-tests", [*prefix, "test", "--no-pub"], cwd=ROOT / "mobile")
    if prebuilt:
        if not verify_build(web, report["identity"]):
            raise RuntimeError("Prebuilt Flutter artifact does not match this checkout")
        target = directory / "flutter-build"
        target.mkdir()
        (target / "run.log").write_text("Verified exact build provenance and bundle hash\n", encoding="utf-8")
        report["stages"].append({"name": "flutter-build", "status": "passed", "seconds": 0,
                                 "log": "flutter-build/run.log", "command": ["verify_build", str(web)],
                                 "output_sha256": digest(target / "run.log")})
    else:
        stage("flutter-build", [*prefix, "build", "web", "--no-pub", "--no-web-resources-cdn"], cwd=ROOT / "mobile")
        shutil.copytree(ROOT / "mobile/build/web", web)
        write_json(web / "e2e-build.json", build_manifest(web))
    report["build"] = json.loads((web / "e2e-build.json").read_text(encoding="utf-8"))
    install = command([sys.executable, "-m", "playwright", "install", "chromium"], ROOT, directory / "chromium.log")
    if install["exit_code"]:
        raise RuntimeError("Chromium installation failed")
    lanes = (lane,) if lane else BROWSER_LANES
    if "f1-f5" in lanes:
        stage("f1-f5", [sys.executable, "scripts/ci/run_flutter_acceptance.py", "--web-dir", web,
                         "--output", directory / "f1-f5/evidence"])
    if "flutter-regression" in lanes:
        stage("flutter-regression", [sys.executable, "-m", "pytest", "qa/e2e", "-v", "-o", "addopts="],
              pytest=True, extra_env={"SOMAY_E2E_WEB_DIR": str(web), "SOMAY_REGRESSION_OUTPUT": str(directory / "flutter-regression/evidence")})
    if "sepay" in lanes:
        stage("sepay", [sys.executable, "scripts/ci/run_sepay_acceptance.py", "--web-dir", web,
                        "--output", directory / "sepay/evidence"])
    for name in lanes:
        if name == "flutter-regression":
            continue
        path = directory / name / "evidence/receipt.json"
        if not check_receipt(name, json.loads(path.read_text(encoding="utf-8")), report["identity"]["dirty"]):
            raise RuntimeError("Required browser observations are missing")
        stage_record = next(stage for stage in report["stages"] if stage["name"] == name)
        stage_record["evidence_sha256"] = {"evidence/receipt.json": digest(path)}
    if identity() != report["identity"] or not verify_build(web, report["identity"]):
        raise RuntimeError("Checkout or Flutter bundle changed during E2E")
    if lane:
        # "partial" keeps --resume and the live acceptance from accepting this run.
        report["summary"].update(auto="partial", lane="passed" if lane_passed(lane, report["stages"]) else "failed")
        return web
    report["summary"]["auto"] = "passed" if auto_passed(report["stages"]) else "failed"
    report["summary"]["full"] = "pending_live"
    report["automatic_finished_at"] = datetime.now(timezone.utc).isoformat()
    return web


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["auto", "full"], default="auto")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--web-dir", type=Path, help="Use a build with matching e2e-build.json provenance")
    parser.add_argument("--lane", choices=BROWSER_LANES,
                        help="Run one browser lane on a prebuilt bundle (CI); not a complete gate")
    parser.add_argument("--resume", type=Path, help="Resume an unchanged automatic run at its live stage")
    parser.add_argument("--non-interactive", action="store_true", help="Leave live pending without prompting")
    parser.add_argument("--write-build-manifest", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.lane and (args.mode != "auto" or args.resume or not args.web_dir):
        parser.error("--lane needs --mode auto and --web-dir, without --resume")
    if args.write_build_manifest:
        write_json(args.write_build_manifest / "e2e-build.json", build_manifest(args.write_build_manifest))
        return 0
    directory = (args.resume or args.output or ROOT / ".cache/e2e" /
                 (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:6])).resolve()
    if not directory.is_relative_to((ROOT / ".cache").resolve()):
        print("Output must stay under the repository .cache directory (private ignored evidence).")
        return 2
    if args.resume:
        report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
        web = Path(report["web_dir"])
        if (report["identity"] != identity() or not verify_build(web, report["identity"])
                or report["summary"]["auto"] != "passed" or not auto_passed(report["stages"])):
            print("Cannot resume: checkout/build changed or automatic gate did not pass.")
            return 1
        for stage in report["stages"]:
            if digest(directory / stage["log"]) != stage["output_sha256"]:
                print("Cannot resume: automatic evidence was changed.")
                return 1
            for filename, expected in stage.get("evidence_sha256", {}).items():
                if digest(directory / stage["name"] / filename) != expected:
                    print("Cannot resume: automatic case evidence was changed.")
                    return 1
    else:
        if directory.exists():
            print("Output already exists; use a new directory or --resume.")
            return 2
        directory.mkdir(parents=True)
        report = {"schema_version": "2", "run_id": directory.name, "identity": identity(),
                  "started_at": datetime.now(timezone.utc).isoformat(), "environment": {
                      "python": sys.version, "platform": platform.platform()},
                  "stages": [], "summary": {"auto": "pending", "live": "pending", "full": "pending"},
                  "limitations": ["Synthetic automated bank provider; live MB requires local user actions.",
                                  "Mobile browser viewport does not certify native Android."]}
        try:
            if args.lane:
                report["lane"] = args.lane
                report["message"] = f"Chỉ chạy bộ {args.lane}; không thay cho kết quả tự động đầy đủ."
            web = run_auto(directory, report, args.web_dir.resolve() if args.web_dir else None, args.lane)
            report["web_dir"] = str(web)
        except Exception as error:
            report["summary"].update(auto="failed", full="failed")
            report["message"] = f"{type(error).__name__}: {error}"
            render_report(directory, report)
            print(report["message"], flush=True)
            return 1
    if args.lane:
        render_report(directory, report)
        print(json.dumps(report["summary"], ensure_ascii=False), flush=True)
        return 0 if report["summary"]["lane"] == "passed" else 1
    if args.mode == "full":
        from scripts.ci.e2e_live import clear_live_result, run_live
        clear_live_result(directory, report)
        report["summary"].update(live="running", full="pending_live")
        render_report(directory, report)
        try:
            report["summary"]["live"] = run_live(directory, web, report, interactive=not args.non_interactive)
            if identity() != report["identity"] or not verify_build(web, report["identity"]):
                raise RuntimeError("Checkout or Flutter bundle changed during live acceptance")
        except (EOFError, KeyboardInterrupt):
            report["summary"]["live"] = "pending"
            report["message"] = "Live acceptance paused; resume this directory from an interactive terminal."
        except Exception as error:
            report["summary"]["live"] = "failed"
            # Never print exception payloads from real banking HTTP responses.
            report["message"] = f"Live acceptance failed ({type(error).__name__}); inspect local private evidence."
        if report["summary"]["live"] != "passed":
            report.pop("live", None)
            (directory / "live-summary.json").unlink(missing_ok=True)
    report["summary"]["full"] = ("passed" if report["summary"]["live"] == "passed"
                                   else "failed" if report["summary"]["live"] == "failed" else "pending_live")
    render_report(directory, report)
    print("Report:", directory / "report.html", flush=True)
    print(json.dumps(report["summary"], ensure_ascii=False), flush=True)
    return result_code(args.mode, report["summary"]["auto"], report["summary"]["live"])


if __name__ == "__main__":
    raise SystemExit(main())
