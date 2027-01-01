"""Train the unusual-payment alerts (F4) on the sample Vietnamese people (KSMS 2024) and compare with the earlier model.

  uv run python scripts/train_alerts_vietnam.py fit       # candidate, several seeds
  uv run python scripts/train_alerts_vietnam.py check     # development people, as often as needed
  uv run python scripts/train_alerts_vietnam.py final     # customers never used before, one run
  uv run python scripts/train_alerts_vietnam.py build     # the bundle for the app, from the judged candidate
  uv run python scripts/train_alerts_vietnam.py activate  # refuses when a condition failed, unless --despite-failed

DATA USED TO TRAIN v1.1.0 (all simulated, no real person's payments):
- To learn: 300 sample Vietnamese people (30 in each of 10 groups: urban or rural, five income groups),
  260 days from 2025-05-01, seed 20270101, about 96,000 expenses.
- To choose the threshold: 200 other sample people, 260 days from 2025-07-01, seed 51207.
- Both come from `finance_ml.data.vietnam.simulate_vietnam`. How much each group spends, and on what:
  household living standards survey KSMS 2024 of the National Statistics Office (`data/reference/ksms_2024.csv`).
  How spending spreads over the days: aggregate measurements of 2,946 Sber card customers in Russia
  (`data/reference/spending_rhythm.json`), because the survey says nothing about days.
- No hour and no label of unusual payments exists in these sources; the model uses neither.
They are the people of the month outlook trial (`train_month_outlook.SIMULATED`), so both models can come
from one dataset.

DATA USED ONLY TO CHOOSE THE FEATURES AND TO JUDGE, never to fit the model: real payments of two foreign
banks, Sber (Russia) and Berka (Czech Republic), see `PEOPLE`. Nobody knows which payments of a real
person were unusual, so unusual payments are added at known places. The seven-day forecast in the same
bundle is the one of v1.0.0, trained on the earlier simulated people (`finance_ml.data.synthetic`).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import joblib
import numpy as np
import pandas as pd

from finance_ml.config import load_config
from finance_ml.data.synthetic import generate_synthetic_dataset
from finance_ml.data.vietnam import GROUPS, simulate_vietnam, survey
from finance_ml.models.anomaly import score_expense_anomalies, train_anomaly_detector
from finance_ml.models.registry import ModelBundle, set_active_pointer
from finance_ml.recurring import Payment, find_bills
from finance_ml.schema import VN_TZ
import prepare_bank_data as berka
import prepare_sber_data as sber
from train_month_outlook import SIMULATED

CONFIG = load_config(ROOT / "configs/default.yaml")
VERSION = "v1.1.0"
EARLIER = ROOT / "artifacts/synthetic/models/v1.0.0"
OUTPUT = ROOT / "artifacts/vietnam/models" / VERSION
TRIAL = ROOT / "data/processed/vietnam_alerts"
REPORT = ROOT / "docs/vietnam-population/alerts_report.json"
# The number is added to the seeds of the sample people. The first model is the candidate; the others only explain it.
TRIED = ("vietnam_0", "vietnam_1", "vietnam_2", "earlier_people", "earlier_features")
# Two-digit endings of Sber customer numbers. 90-99 were never used by any earlier work. Berka accounts
# ending in 8 or 9 already judged the forecasts, never the alerts.
PEOPLE = {"check": {"sber": tuple(range(40, 44)), "berka": (0, 1), "sber_people": 600},
          "final": {"sber": tuple(range(90, 100)), "berka": (8, 9), "sber_people": 2000}}
DAYS, MIN_PAYMENTS = 180, 20
ALERT_SHARE = 0.05
# Written before the first result. Every condition must hold, or the earlier model stays.
GATE = {
    "equal_alerts": "both models cut to question 5% of the real payments: the candidate finds at least as many of the added "
                    "events (95% interval of the difference above -0.02 on Sber, difference above -0.02 on Berka)",
    "found_min": 0.80, "real_payments_questioned": [0.01, 0.10],
    "levels": "every condition holds at the spending level of the survey and at that of the earlier simulated people",
    "earlier_benchmark_found_min": 0.80,
}
KINDS = ("largest_ever", "far_above_category", "many_at_once")


def vietnam_expenses(config: dict, shift: int = 0) -> pd.DataFrame:
    """Payments in the app's shape. No source gives the time of day, so the hour is drawn evenly and says nothing."""
    config = {**config, "seed": config["seed"] + shift}
    _, payments = simulate_vietnam(config["seed"], config["n_users"] // len(GROUPS), config["n_days"], config["start"])
    frame = pd.DataFrame([(f"{user}_{p.transaction_id}", user, p.day, p.amount, p.category) for user, own in payments.items() for p in own],
                         columns=["transaction_id", "user_id", "day", "amount_vnd", "category"])
    minutes = np.random.default_rng(config["seed"]).integers(0, 24 * 60, len(frame))
    frame["timestamp"] = at_minute(frame.pop("day"), minutes)
    return frame


def at_minute(days: pd.Series, minutes: np.ndarray) -> pd.Series:
    return (pd.to_datetime(days) + pd.to_timedelta(minutes, unit="m")).dt.tz_localize(VN_TZ)


def earlier_expenses() -> list[pd.DataFrame]:
    """The earlier simulated people, split by time as in scripts/train.py: 60% to learn, 20% for the threshold."""
    data = generate_synthetic_dataset(CONFIG).transactions_df
    data = data[(data["type"] == "expense") & ~data["is_internal_transfer"] & data["user_id"].ne(CONFIG.synthetic.short_user_id)]
    day = (pd.to_datetime(data["timestamp"]) - pd.to_datetime(data["timestamp"]).min()).dt.days / CONFIG.synthetic.core_days
    return [data[day < 0.6], data[(day >= 0.6) & (day < 0.8)]]


def fit_one(name: str) -> str:
    """`earlier_people` and `earlier_features` change one thing each, to tell data and features apart."""
    shift = int(name[-1]) if name[-1].isdigit() else 0
    data = earlier_expenses() if name == "earlier_people" else [vietnam_expenses(SIMULATED[part], shift) for part in ("train", "tune")]
    detector = train_anomaly_detector(*data, CONFIG, personal=name != "earlier_features")
    TRIAL.mkdir(parents=True, exist_ok=True)
    joblib.dump(detector, TRIAL / f"{name}.joblib", compress=3)
    return f"{name}: threshold {detector.threshold:.4f}, questions {detector.validation_alert_rate:.1%} of the tuning people's payments"


def fit() -> None:
    with ProcessPoolExecutor(5) as pool:
        for line in pool.map(fit_one, TRIED):
            print(line)


def usual_hours(rng: np.random.Generator, category: pd.Series) -> np.ndarray:
    """The hours of the earlier simulated people, because the banks publish none. This favours the earlier model."""
    fixed = {"transport": 8, "housing": 10, "utilities": 19}
    hours = category.map(fixed).fillna(-1).to_numpy(int)
    food, free = (category == "food").to_numpy(), hours < 0
    hours = np.where(food, rng.choice([7, 12, 19], len(hours)), np.where(free, rng.integers(14, 22, len(hours)), hours))
    return hours * 60 + rng.integers(0, 60, len(hours))


def add_events(rng: np.random.Generator, own: pd.DataFrame, user: str) -> pd.DataFrame:
    """One event of each kind in the second half of the window, measured against what this person usually pays."""
    start, days = own["timestamp"].min(), (own["timestamp"].max() - own["timestamp"].min()).days
    extra = []
    for kind, day in zip(KINDS, rng.choice(np.arange(days // 2, days), len(KINDS), replace=False)):
        at = start.normalize() + timedelta(days=int(day), minutes=int(usual_hours(rng, pd.Series(["shopping"]))[0]))
        before = own[own["timestamp"] < at]
        counts = before["category"].value_counts()
        category = str(rng.choice(counts[counts >= 5].index if (counts >= 5).any() else counts.index[:1]))
        usual = float(before.loc[before["category"] == category, "amount_vnd"].median())
        if kind == "largest_ever":
            amounts = [before["amount_vnd"].max() * rng.uniform(1.5, 3)]
        elif kind == "far_above_category":
            amounts = [usual * rng.uniform(8, 14)]
        else:
            amounts = usual * 2 * rng.uniform(0.8, 1.2, 6)
        extra += [(f"{user}_{kind}_{i}", user, at + timedelta(minutes=8 * i), float(amount), category, "khoan la", kind)
                  for i, amount in enumerate(amounts)]
    return pd.concat([own, pd.DataFrame(extra, columns=list(own))], ignore_index=True)


def real_people(debits: pd.DataFrame, source: str, limit: int | None, monthly: float) -> list[pd.DataFrame]:
    """A window of each person's payments, all scaled by one factor so that the average person spends `monthly` VND."""
    rng, windows = np.random.default_rng(20270101), []
    for account, own in debits.groupby("account_id"):
        own = own[own["date"] > own["date"].max() - timedelta(days=DAYS)]
        if len(own) >= MIN_PAYMENTS and (own["date"].max() - own["date"].min()).days >= DAYS * 2 / 3:
            windows.append(own)
    if limit and len(windows) > limit:
        windows = [windows[i] for i in sorted(rng.choice(len(windows), limit, replace=False))]
    factor = monthly / np.mean([own["amount"].sum() / DAYS * 30.4 for own in windows])
    people = []
    for own in windows:
        user = f"{source}_{own['account_id'].iloc[0]}"
        people.append(add_events(rng, pd.DataFrame({
            "transaction_id": [f"{user}_{i}" for i in range(len(own))], "user_id": user,
            "timestamp": at_minute(own["date"].reset_index(drop=True), usual_hours(rng, own["category"])),
            "amount_vnd": np.maximum(1000.0, (own["amount"].to_numpy() * factor / 1000).round() * 1000),
            "category": own["category"].to_numpy(), "note": own["purpose"].to_numpy(), "event": ""}), user))
    return people


def score(task: tuple[pd.DataFrame, dict]) -> pd.DataFrame:
    """Scores minus the model's threshold. Like the app, recognised monthly bills are not put forward."""
    rows, detectors = task
    rows = rows.reset_index(drop=True)
    billed = set()
    for _, own in rows.groupby("user_id"):
        payments = [Payment(r.transaction_id, r.timestamp.date(), r.amount_vnd, r.category, r.note) for r in own.itertuples()]
        billed |= {p.transaction_id for bill in find_bills(payments) if bill.recognized for p in bill.payments}
    hidden = rows["transaction_id"].isin(billed).to_numpy()
    for name, detector in detectors.items():
        scored = score_expense_anomalies(rows[["transaction_id", "user_id", "timestamp", "amount_vnd", "category"]], detector)
        margin = scored.set_index("transaction_id")["anomaly_score"].reindex(rows["transaction_id"]).to_numpy() - detector.threshold
        rows[name] = np.where(hidden, -9.0, margin)
    return rows


def events_of(rows: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    """An event is found when at least one of its payments is questioned."""
    return rows[rows["event"] != ""].groupby(["user_id", "event"])[names].max().reset_index()


def interval(events: pd.DataFrame, found: dict[str, np.ndarray]) -> list[float]:
    """Candidate minus earlier share of events found, with a 95% interval from drawing people again."""
    gap = pd.Series(found["candidate"].astype(float) - found["earlier"]).groupby(events["user_id"].to_numpy()).mean().to_numpy()
    draws = np.random.default_rng(0).integers(0, len(gap), (2000, len(gap)))
    return [round(float(value), 4) for value in (gap.mean(), *np.quantile(gap[draws].mean(1), [0.025, 0.975]))]


def compare(rows: pd.DataFrame, names: list[str]) -> dict:
    real, events = rows[rows["event"] == ""], events_of(rows, names)
    months = real["user_id"].nunique() * DAYS / 30.4
    cut = {name: float(np.quantile(real[name], 1 - ALERT_SHARE)) for name in names}
    equal = {name: (events[name] > cut[name]).to_numpy() for name in names}
    result = {"people": int(real["user_id"].nunique()), "real_payments": len(real), "events": len(events), "as_in_the_app": {}, "equal_alerts": {}}
    for name in names:
        result["as_in_the_app"][name] = {
            "real_payments_questioned": round(float((real[name] >= 0).mean()), 4),
            "questions_per_person_month": round(float((real[name] >= 0).sum() / months), 2),
            "found": round(float((events[name] >= 0).mean()), 4),
            "found_by_kind": (events[name] >= 0).groupby(events["event"]).mean().round(4).to_dict()}
        result["equal_alerts"][name] = {"found": round(float(equal[name].mean()), 4),
                                        "found_by_kind": pd.Series(equal[name]).groupby(events["event"]).mean().round(4).to_dict()}
    result["equal_alerts"]["candidate_minus_earlier"] = interval(events, equal)
    return result


def earlier_benchmark(detectors: dict) -> dict:
    """The 48 payments that the earlier generator made unusual: home ground of the earlier model."""
    data = generate_synthetic_dataset(CONFIG).anomaly_eval_df
    rows = data.assign(event=np.where(data["is_injected_anomaly"].astype(bool), "x", ""))
    rows = score((rows[["transaction_id", "user_id", "timestamp", "amount_vnd", "category", "note", "event"]], detectors))
    unusual = rows["event"] != ""
    return {name: {"injected": int(unusual.sum()), "found": int((rows[name][unusual] >= 0).sum()), "wrong": int((rows[name][~unusual] >= 0).sum())}
            for name in detectors}


def spending_levels() -> dict[str, float]:
    """VND per person and month: the survey's national average, and the average of the earlier simulated people."""
    data = generate_synthetic_dataset(CONFIG).transactions_df
    data = data[(data["type"] == "expense") & ~data["is_internal_transfer"] & data["user_id"].ne(CONFIG.synthetic.short_user_id)]
    averages = [survey()["6.7", group, "total"] * 1000 for group in GROUPS]
    return {"survey": float(np.mean(averages)),
            "earlier": float(data["amount_vnd"].sum() / data["user_id"].nunique() / CONFIG.synthetic.core_days * 30.4)}


def run(stage: str) -> dict:
    people = PEOPLE[stage]
    detectors = {"earlier": joblib.load(EARLIER / "bundle.joblib").anomaly_detector,
                 "candidate": joblib.load(TRIAL / f"{TRIED[0]}.joblib"), **{name: joblib.load(TRIAL / f"{name}.joblib") for name in TRIED[1:]}}
    debits = {"sber": sber.load_card_payments(people["sber"]), "berka": berka.load_debits(people["berka"]).query("~fee")}
    report = {"stage": stage, "gate": GATE, "people": people, "spending_levels_vnd": spending_levels(),
              "candidate_sha256": hashlib.sha256((TRIAL / f"{TRIED[0]}.joblib").read_bytes()).hexdigest(), "groups": {}}
    checks = {}
    with ProcessPoolExecutor(8) as pool:
        for level, monthly in report["spending_levels_vnd"].items():
            for source, frame in debits.items():
                everyone = real_people(frame, source, people["sber_people"] if source == "sber" else None, monthly)
                parts = [(pd.concat(everyone[i:i + 25], ignore_index=True), detectors) for i in range(0, len(everyone), 25)]
                group = compare(pd.concat(pool.map(score, parts), ignore_index=True), list(detectors))
                report["groups"][f"{source}_{level}"] = group
                app, gap = group["as_in_the_app"]["candidate"], group["equal_alerts"]["candidate_minus_earlier"]
                low, high = GATE["real_payments_questioned"]
                checks[f"{source}_{level}_equal_alerts"] = gap[1 if source == "sber" else 0] > -0.02
                checks[f"{source}_{level}_questions"] = low <= app["real_payments_questioned"] <= high
                checks[f"{source}_{level}_found"] = app["found"] >= GATE["found_min"]
    benchmark = report["earlier_benchmark"] = earlier_benchmark(detectors)
    checks["earlier_benchmark"] = benchmark["candidate"]["found"] >= GATE["earlier_benchmark_found_min"] * benchmark["candidate"]["injected"]
    report["checks"] = {name: bool(passed) for name, passed in checks.items()}
    report["passed"] = all(report["checks"].values())
    return report


def show(report: dict) -> None:
    for name, group in report["groups"].items():
        print(f"\n{name}: {group['people']} people, {group['real_payments']} real payments")
        for part in ("as_in_the_app", "equal_alerts"):
            for model, values in group[part].items():
                print(f"  {part:14} {model:24} {json.dumps(values)}")
    print("\nearlier benchmark", json.dumps(report["earlier_benchmark"]))
    print("PASSED" if report["passed"] else "NOT PASSED", "- failed:", [name for name, passed in report["checks"].items() if not passed])


def final() -> None:
    if REPORT.exists():
        raise SystemExit("These customers were already used once; the final run must not be repeated.")
    report = run("final")
    REPORT.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    show(report)


def build() -> None:
    """The judged alert model next to the unchanged seven-day forecast of v1.0.0, which shares its file."""
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    candidate = TRIAL / f"{TRIED[0]}.joblib"
    if hashlib.sha256(candidate.read_bytes()).hexdigest() != report["candidate_sha256"]:
        raise SystemExit("This is not the model that the final run judged. Run fit again with the same code.")
    earlier, detector = joblib.load(EARLIER / "bundle.joblib"), joblib.load(candidate)
    metadata = {**earlier.metadata, "version": VERSION, "dataset_name": "vietnam", "forecast_trained_at": earlier.metadata["trained_at"],
                "trained_at": datetime.fromtimestamp(candidate.stat().st_mtime, VN_TZ).isoformat(timespec="seconds"), "anomaly_threshold": detector.threshold,
                "anomaly_validation_alert_rate": detector.validation_alert_rate, "anomaly_training_people": {
                    part: {**SIMULATED[part], "start": SIMULATED[part]["start"].isoformat()} for part in ("train", "tune")},
                "anomaly_report": str(REPORT.relative_to(ROOT)), "forecast_from": earlier.version}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    joblib.dump(ModelBundle(VERSION, "vietnam", earlier.selected_forecast_name, earlier.forecast_estimator,
                            earlier.all_forecast_models, detector, metadata), OUTPUT / "bundle.joblib", compress=3)
    (OUTPUT / "metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {(OUTPUT / 'bundle.joblib').stat().st_size / 1e6:.1f} MB")


def activate(despite_failed: bool, pointer: Path = ROOT / "artifacts/models/active.json") -> None:
    failed = [name for name, passed in json.loads(REPORT.read_text(encoding="utf-8"))["checks"].items() if not passed]
    if failed and not despite_failed:
        raise SystemExit(f"Not activated. Failed conditions: {', '.join(failed)}. The owner of the project may still decide: --despite-failed")
    set_active_pointer(pointer, OUTPUT, VERSION, "vietnam")
    print(f"The app now uses {VERSION} for alerts." + (f" Accepted although this failed: {', '.join(failed)}" if failed else ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("fit", "check", "final", "build", "activate"))
    parser.add_argument("--despite-failed", action="store_true")
    chosen = parser.parse_args()
    {"fit": fit, "check": lambda: show(run("check")), "final": final, "build": build,
     "activate": lambda: activate(chosen.despite_failed)}[chosen.stage]()
