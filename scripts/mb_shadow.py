"""Local MB experiment. Never promote, export raw predictions or contact SePay."""
import argparse
from dataclasses import replace
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from scripts import load_statement as mb
from scripts.mb_data import reconcile, snapshot
from scripts.mb_metrics import evaluate_events, monthly
from scripts.mb_replay import run, check
from finance_ml.data.vietnam import BLOCKS, DAYS_PER_MONTH
from finance_ml.mb_shadow import simulate_rhythm


def version():
    digest = hashlib.sha256()
    files = [*ROOT.glob("scripts/mb_*.py"), ROOT/"scripts/load_statement.py", ROOT/"scripts/seed_showcase.py",
             *ROOT.glob("src/**/*.py"), *ROOT.glob("data/reference/*"), ROOT/"data/assistant/cau-mau.csv",
             *ROOT.glob("artifacts/**/active.json"), *ROOT.glob("configs/*.yaml"),
             ROOT/"artifacts/month_outlook/month-v1.0.0/model.joblib",
             ROOT/"artifacts/categorization/svm-demo-v2/model.joblib",
             ROOT/"artifacts/vietnam/models/v1.1.0/bundle.joblib"]
    for p in sorted(files):
        digest.update(p.relative_to(ROOT).as_posix().encode() + b"\0" + p.read_bytes())
    return digest.hexdigest()


def simulation(events, until):
    times = [e.row.moment for e in events if e.row.kind == "expense" and e.row.moment <= until
             and not (e.label == "transfer" and e.confirmed <= until)]
    sizes, drift = [], []
    for frame, budget in simulate_rhythm(times, times[0].date()):
        totals = frame.groupby("block").amount.sum().reindex(list(BLOCKS)).to_numpy()
        drift.append(float(abs(totals / (budget * 10 * 90 / DAYS_PER_MONTH) - 1).max()))
        sizes.append(len(frame))
    check(max(drift) < .02, "KSMS distribution")
    return dict(source="ksms_mb_simulated", groups=len(sizes), rows=sum(sizes),
                max_block_relative_error=round(max(drift), 6), used_for_evaluation=False)


def prefix_hash(events, cutoff):
    # Local only. Refuse a different account or edited history on a prospective run.
    digest = hashlib.sha256()
    for event in events:
        if event.row.moment <= cutoff:
            digest.update(repr(event).encode() + b"\n")
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("statement", type=Path)
    parser.add_argument("--labels", type=Path, default=ROOT/"data/private/nhan-sao-ke.csv")
    parser.add_argument("--db", type=Path, default=ROOT/".cache/google-live/personal.sqlite3")
    parser.add_argument("--phase", choices=("development", "freeze", "future"), default="development")
    args = parser.parse_args()
    fingerprint = version()
    private = ROOT/"data/private/mb-shadow"
    private.mkdir(exist_ok=True, parents=True)
    lock = private / (fingerprint + ".json")
    start = datetime.now(mb.VN)
    since = datetime.min.replace(tzinfo=mb.VN)
    if args.phase == "future":
        frozen = json.loads(lock.read_text(encoding="utf8"))
        since = datetime.fromisoformat(frozen["cutoff"])
    statement = mb.read_statement(args.statement)
    labels = mb.read_labels(args.labels, statement)
    live, budget = snapshot(args.db)
    events, data = reconcile(statement, labels, live)
    check(events[-1].row.moment <= start, "statement time")
    if args.phase != "future" and lock.exists():
        raise ValueError("Version already frozen. Use --phase future")
    report = dict(version=fingerprint, phase=args.phase, data=data, promotion=False)
    if args.phase == "future":
        check(prefix_hash(events, since) == frozen["history"], "frozen history")
        # No simulated confirmation times on independent data. Manual labels are scoring only.
        events = [replace(e, confirmed=datetime.max.replace(tzinfo=mb.VN))
                  if e.source == "manual" and e.row.moment > since else e for e in events]
    if args.phase == "future" and not any(e.row.moment > since for e in events):
        print(json.dumps(dict(version=fingerprint, independent_rows=0, promotion=False)))
        return
    report["simulation"] = simulation(events, min(start, since) if args.phase == "future" else start)
    a = run(statement, events, False)
    b = run(statement, events, True)
    scores, urgent = evaluate_events(events, a, b, since)
    forecasts, presets = monthly(events, a, b, budget, since)
    sensitivity, _ = monthly(events, a, b, budget, since, exclude_presets=True)
    for config in "ABC":
        scores[config]["F3"] = forecasts[config]
        scores[config]["F3"]["wape_excluding_presets"] = sensitivity[config]["wape"]
    if args.phase != "future":
        scores["A"]["F6"], scores["B"]["F6"], scores["C"]["F6"] = a.shared, b.shared, b.personal
    report.update(scores=scores, checks_A=a.checks, checks_B=b.checks, protected=urgent,
                  provisional_in_scored_months=presets,
                  independent_rows=sum(e.row.moment > since for e in events) if args.phase == "future" else 0)
    check(version() == fingerprint, "unchanged source")
    if args.phase == "freeze":
        report["cutoff"] = datetime.now(mb.VN).isoformat()
        with lock.open("x", encoding="utf8") as out:
            json.dump({**report, "history": prefix_hash(events, start)}, out, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
