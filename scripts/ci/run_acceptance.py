"""Run the real UI/API/DB/ML acceptance lane and bind evidence to the candidate."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def content_hash() -> str:
    paths = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT).decode().split("\0")
    digest = hashlib.sha256()
    for relative in sorted(set(filter(None, paths))):
        path = ROOT / relative
        if path.is_file():
            digest.update(relative.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".cache/acceptance-final")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "pytest", "acceptance", "-v", "--junitxml=" + str(output / "junit.xml")]
    start_hash = content_hash()
    receipt = {"schema_version": "2", "command": command, "tier": "e2e", "git_commit": git("rev-parse", "HEAD"),
               "git_tree_sha": git("rev-parse", "HEAD^{tree}"), "branch": git("branch", "--show-current"),
               "dirty": bool(git("status", "--porcelain")), "content_sha256": start_hash,
               "started_at": datetime.now(timezone.utc).isoformat(),
               "environment": {"python": sys.version, "platform": platform.platform(), "processor": platform.processor()},
               "inputs": {path: sha256(ROOT / path) for path in ("uv.lock", "data/demo/k1_demo_manifest.json",
                          "data/demo/k1_demo_transactions.csv", "artifacts/models/active.json")},
               "limitations": ["Synthetic technical demo; not independent ML evaluation.",
                               "Candidate branch evidence is not develop acceptance until rerun there.",
                               "Teammate review, clean install and volunteer user testing are separate gates."]}
    env = {**os.environ, "FINANCE_ACCEPTANCE_OUTPUT": str(output), "PYTHONIOENCODING": "utf-8"}
    with (output / "pytest.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    receipt["exit_code"] = result.returncode
    receipt["output_sha256"] = sha256(output / "pytest.log")
    receipt["content_unchanged"] = start_hash == content_hash()
    receipt["cases"] = []
    if (output / "junit.xml").exists():
        for case in ET.parse(output / "junit.xml").iter("testcase"):
            state = "failed" if case.find("failure") is not None or case.find("error") is not None else "skipped" if case.find("skipped") is not None else "passed"
            receipt["cases"].append({"test_ref": case.attrib.get("classname", "") + "::" + case.attrib["name"],
                                     "state": state, "seconds": float(case.attrib.get("time", 0))})
    receipt["acceptance_criteria"] = [
        {"id": "K3-02-flow-and-persistence", "test_refs": [case["test_ref"] for case in receipt["cases"] if "f1_f5_chain" in case["test_ref"]]},
        {"id": "K3-02-owner-isolation", "test_refs": [case["test_ref"] for case in receipt["cases"] if "two_sessions" in case["test_ref"]]},
        {"id": "K3-02-negative-paths", "test_refs": [case["test_ref"] for case in receipt["cases"] if any(word in case["test_ref"] for word in ("rollback", "boundaries", "model_failure", "stale", "network", "edges"))]},
    ]
    receipt["negative_path_bindings"] = [case for case in receipt["cases"] if any(word in case["test_ref"] for word in ("rollback", "boundaries", "model_failure", "stale", "network", "two_sessions", "edges"))]
    (output / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    print((output / "pytest.log").read_text(encoding="utf-8"))
    print("Evidence:", output / "receipt.json")
    return result.returncode if receipt["content_unchanged"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
