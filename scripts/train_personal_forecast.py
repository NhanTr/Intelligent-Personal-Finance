"""Train the personal forecast (F3 v4), then judge the frozen model on unseen people exactly once.

  uv run python scripts/prepare_bank_data.py                  # once: public bank data into data/raw
  uv run python scripts/prepare_sber_data.py                  # once: public card payments into data/raw
  uv run python scripts/train_personal_forecast.py train      # development people only
  uv run python scripts/train_personal_forecast.py holdout    # one run, needs a committed model

People are split, never their days: Berka accounts by the last digit of the account number, Sber
customers by the last two digits and simulated people by seed. The model is fitted on the training
people; the model choice and the 80% range come from the tuning people.
v2 was trained by this script at commit ec6ba30 and v3 at commit 0625c64; their models and reports
stay unchanged. The Berka test accounts were already opened once for v3, so for v4 they only show
whether anything got worse. The Sber customers and simulated people of the v4 test are new.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from finance_ml.data.population import simulate_payments
from finance_ml.models.personal_forecast import (
    BILL_HISTORY_DAYS, FEATURES_V3, HORIZON, LONG_DAYS, PersonalForecaster, bill_features, known_bills,
    personal_features, range_shares, spender_kind, to_share,
)
from finance_ml.recurring import Payment, find_bills
import prepare_bank_data as berka
import prepare_sber_data as sber

VERSION = "personal-v4.0.0"
PREVIOUS = "personal-v3.0.0"
OUTPUT = ROOT / "artifacts/forecast"
LENGTHS = (7, 14, 28, 60, BILL_HISTORY_DAYS)
WEEKS_PER_PERSON = 8
BERKA = {"train": (2, 3, 4, 5, 6, 7), "tune": (0, 1), "test": (8, 9)}
SBER = {"train": tuple(range(10)), "tune": (10, 11, 12), "test": (13, 14, 15)}  # About as many people as Berka.
# Total weight of each source of people. Card payments hold almost no rent, which people using the app do pay,
# so the simulated people count a little more. Chosen on the tuning people.
DOMAINS = {"berka": 1.0, "sber": 1.0, "simulated": 1.5}
SIMULATED = {"train": {"seed": 20270101, "n_users": 300, "n_days": 260, "start": date(2025, 5, 1)},
             "tune": {"seed": 51207, "n_users": 200, "n_days": 260, "start": date(2025, 7, 1)},
             "test": {"seed": 64279, "n_users": 200, "n_days": 260, "start": date(2025, 9, 1)}}
# Written before v4 was trained. Every condition must hold or v3 stays active.
GATE = {"sber": "lower WAPE than the usual week and v3, with short and with full history",
        "others_extra_wape_max": 0.02, "coverage_min": 0.70, "coverage_max": 0.90}


def boosted(quantile: float, **options) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(loss="quantile", quantile=quantile, max_iter=200, learning_rate=0.05,
                                         min_samples_leaf=40, random_state=42, **options)


# Three different sources need larger trees for the forecast itself. The range keeps the v3 settings: with
# these its low end rises just above zero and misses the many weeks without any spending.
CENTER = {"max_leaf_nodes": 63, "early_stopping": False}


# The middle of the outcomes is too low when a few weeks are very expensive, so slightly
# higher points are tried too. The tuning people decide.
CANDIDATES = {f"quantile_{int(q * 100)}": q for q in (0.50, 0.55, 0.60, 0.65)}


def person_rows(task: tuple[str, str, int, pd.DataFrame, list[Payment]]) -> list[dict]:
    """Forecast questions for one person: some weeks, each asked with several lengths of history."""
    domain, user, seed, daily, payments = task
    spend, rows = daily["total_expense_vnd"].to_numpy(), []
    last = len(daily) - HORIZON - 1
    if last < 27:
        return rows
    weeks = np.random.default_rng(seed).choice(np.arange(27, last + 1), min(WEEKS_PER_PERSON, last - 26), replace=False)
    for i in sorted(int(week) for week in weeks):
        origin = daily["date"].iloc[i]
        for length in LENGTHS:
            history = daily.iloc[i + 1 - length:i + 1] if length <= i + 1 else None
            if history is None or history["total_expense_vnd"].tail(28).sum() <= 0:
                continue  # The app refuses to forecast without recent spending too.
            _, month_scale = personal_features(history, origin)
            features, scale = personal_features(history, origin, LONG_DAYS)
            features |= bill_features(history, origin, known_bills(history, origin, payments), scale)
            rows.append({**features, "domain": domain, "user": user, "length": length, "scale": scale,
                         "month_scale": month_scale, "actual": float(spend[i + 1:i + 1 + HORIZON].sum())})
    return rows


def simulated_people(config: dict):
    daily, payments = simulate_payments(**config)
    for index, (user, frame) in enumerate(daily.groupby("user_id")):
        yield "simulated", user, index, frame.reset_index(drop=True), payments[user]


def real_people(domain: str, debits: pd.DataFrame):
    for account, frame in debits.groupby("account_id"):
        start = frame["date"].iloc[0]
        at = (frame["date"] - start).dt.days.to_numpy()
        n, amount = int(at[-1]) + 1, frame["amount"].to_numpy()
        first = start.date()
        daily = pd.DataFrame({"date": [first + timedelta(days=i) for i in range(n)],
                              "total_expense_vnd": np.bincount(at, amount, n), "tx_count": np.bincount(at, None, n),
                              "essential_expense_vnd": np.bincount(at, amount * frame["essential"].to_numpy(), n)})
        yield domain, f"{domain}_{account}", int(account), daily, [
            Payment(tid, first + timedelta(days=int(day)), float(value), category, purpose) for tid, day, value, category, purpose
            in zip(frame["transaction_id"], at, amount, frame["category"], frame["purpose"])]


def build_rows(split: str) -> pd.DataFrame:
    with ProcessPoolExecutor(8) as pool:
        people = [*real_people("berka", berka.load_debits(BERKA[split])),
                  *real_people("sber", sber.load_card_payments(SBER[split])), *simulated_people(SIMULATED[split])]
        return pd.DataFrame([row for rows in pool.map(person_rows, people, chunksize=20) for row in rows])


def errors(rows: pd.DataFrame, predicted: np.ndarray) -> dict[str, float]:
    actual = rows["actual"].to_numpy()
    error = np.abs(actual - predicted)
    per_user = pd.DataFrame({"user": rows["user"].to_numpy(), "error": error, "actual": actual,
                             "usual": np.abs(actual - rows["month_scale"].to_numpy())}).groupby("user").sum()
    spent = per_user[per_user["actual"] > 0]
    return {"wape": round(float(error.sum() / actual.sum()), 4),
            "bias": round(float((predicted - actual).sum() / actual.sum()), 4),
            "median_user_wape": round(float((spent["error"] / spent["actual"]).median()), 4),
            "users_better_than_usual_week": round(float((per_user["error"] < per_user["usual"]).mean()), 4)}


def groups(rows: pd.DataFrame):
    full = rows["length"].to_numpy() >= 28
    for domain in DOMAINS:
        mine = (rows["domain"] == domain).to_numpy()
        yield f"{domain}_early", mine & ~full
        yield f"{domain}_full", mine & full


def compare(rows: pd.DataFrame, answers: dict[str, np.ndarray], mask: np.ndarray, low=None, high=None) -> dict:
    part = rows[mask]
    result = {"rows": len(part), "users": int(part["user"].nunique()),
              **{name: errors(part, values[mask]) for name, values in answers.items()}}
    if low is not None:
        inside = (part["actual"] >= low[mask]) & (part["actual"] <= high[mask])
        result["interval_coverage"] = round(float(inside.mean()), 4)
        result["interval_width"] = round(float((high[mask] - low[mask]).sum() / part["actual"].sum()), 4)
    return result


def other_methods(rows: pd.DataFrame) -> dict[str, np.ndarray]:
    scale = rows["scale"].to_numpy()
    v3 = PersonalForecaster(joblib.load(OUTPUT / PREVIOUS / "model.joblib"))
    return {"usual_week": rows["month_scale"].to_numpy(), "average_90_days": scale, "v3": v3.predict_table(rows)[0] * scale}


def equal_domains(rows: pd.DataFrame, weight: np.ndarray) -> np.ndarray:
    """Each source of people counts the same in total, whatever its number of people."""
    total = pd.Series(weight).groupby(rows["domain"].to_numpy()).transform("sum").to_numpy()
    return weight / total * len(rows) / rows["domain"].nunique()


def weighted_quantile(values: np.ndarray, weight: np.ndarray, q: float) -> float:
    order = np.argsort(values)
    cumulative = np.cumsum(weight[order])
    return float(values[order][min(len(values) - 1, np.searchsorted(cumulative, q * cumulative[-1]))])


def train() -> None:
    fit, tune = build_rows("train"), build_rows("tune")
    x, x_tune = fit[list(FEATURES_V3)], tune[list(FEATURES_V3)]
    ratio, scale = (fit["actual"] / fit["scale"]).to_numpy(), tune["scale"].to_numpy()
    # An error counts by its size next to what this person really spends in a week. Otherwise
    # accounts that were nearly silent for a while would decide everything.
    level = fit.groupby("user")["actual"].transform("mean")
    size = fit["domain"].map(DOMAINS).to_numpy() * equal_domains(fit, np.clip((fit["scale"] / level.where(level > 0, fit["scale"])).to_numpy(), 0.02, 5))
    share, same = to_share(ratio), equal_domains(fit, np.ones(len(fit)))
    with ThreadPoolExecutor(2) as pool:
        middle = {name: pool.submit(boosted(q, **CENTER).fit, x, ratio, size) for name, q in CANDIDATES.items()}
        limits = {name: pool.submit(boosted(q).fit, x, share, same) for name, q in (("low", 0.10), ("high", 0.90))}
        models = {name: job.result() for name, job in middle.items()}
        limits = {name: job.result() for name, job in limits.items()}
    answers = other_methods(tune) | {name: np.maximum(0, model.predict(x_tune)) * scale for name, model in models.items()}
    report = {name: compare(tune, answers, mask) for name, mask in groups(tune)}
    chosen = min(models, key=lambda name: np.mean([group[name]["wape"] for group in report.values()]))
    # 80% range: move the high end until 80% of the tuning people's weeks are inside. The low end
    # stays, because it is often zero already and spending cannot go below that.
    low, high = range_shares(limits, x_tune)
    actual, kinds, same = to_share(tune["actual"].to_numpy() / scale), np.array(spender_kind(tune)), equal_domains(tune, np.ones(len(tune)))
    outside = np.where(actual < low, np.inf, actual - high)
    shift = {str(kind): weighted_quantile(outside[kinds == kind], same[kinds == kind], 0.80) for kind in sorted(set(kinds))}
    bundle = {"version": VERSION, "features": FEATURES_V3, "estimator": models[chosen], "range": {**limits, "high_shift": shift},
              "neutral": {name: float(x[name].median()) for name in FEATURES_V3}}
    _, low, high = (values * scale for values in PersonalForecaster(bundle).predict_table(tune))
    for name, mask in groups(tune):
        report[name] = compare(tune, answers, mask, low, high)
    folder = OUTPUT / VERSION
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, folder / "model.joblib", compress=3)
    write(folder / "training_report.json", {
        "version": VERSION, "chosen": chosen, "gate": GATE,
        "data": {"berka": {"source": berka.URL, "sha256": berka.SHA256, "split_by_last_digit": BERKA},
                 "sber": {"source": sber.URL, "sha256": sber.SHA256, "split_by_last_two_digits": SBER,
                          "first_day": sber.FIRST_DAY.isoformat()},
                 "simulated": {split: {**config, "start": config["start"].isoformat()} for split, config in SIMULATED.items()}},
        "domain_weights": DOMAINS, "history_lengths": LENGTHS, "training_rows": fit["domain"].value_counts().to_dict(),
        "training_people": fit.groupby("domain")["user"].nunique().to_dict(), "range_high_shift": shift, "tuning_people": report,
        "model_sha256": hashlib.sha256((folder / "model.joblib").read_bytes()).hexdigest()})
    show(report)
    print("\nchosen", chosen, shift)


def bill_rule_on_real_accounts(last_digits: tuple[int, ...]) -> dict:
    """The bill rule against the bank's own list of standing orders, which the rule never sees."""
    debits = berka.load_debits(last_digits)
    debits, right, found, true = debits[~debits["fee"]], 0, 0, 0
    for _, frame in debits.groupby("account_id"):
        payments = [Payment(row.transaction_id, row.date.date(), row.amount, row.category, row.purpose) for row in frame.itertuples()]
        mine = {p.transaction_id for bill in find_bills(payments) if bill.recognized for p in bill.payments}
        real = set(frame.loc[frame["standing_order"], "transaction_id"])
        right, found, true = right + len(mine & real), found + len(mine), true + len(real)
    return {"accounts": int(debits["account_id"].nunique()), "precision": round(right / found, 4), "recall": round(right / true, 4)}


def holdout() -> None:
    folder = OUTPUT / VERSION
    target, model_path = folder / "holdout_report.json", folder / "model.joblib"
    if target.exists():
        raise SystemExit("The final test was already opened once; it must not be run again.")
    tracked = ["scripts/train_personal_forecast.py", "scripts/prepare_bank_data.py", "scripts/prepare_sber_data.py",
               "src/finance_ml", str(folder.relative_to(ROOT))]

    def git(*command: str) -> str:
        return subprocess.run(["git", *command], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    if git("status", "--porcelain", "--", *tracked):
        raise SystemExit("Commit the model and code before opening the final test.")
    rows = build_rows("test")
    scale = rows["scale"].to_numpy()
    center, low, high = (values * scale for values in PersonalForecaster(joblib.load(model_path)).predict_table(rows))
    answers = {**other_methods(rows), "v4": center}
    report, checks = {name: compare(rows, answers, mask, low, high) for name, mask in groups(rows)}, {}
    for name, group in report.items():
        wape = {method: values["wape"] for method, values in group.items() if isinstance(values, dict)}
        if name.startswith("sber"):
            checks[f"{name}_beats_usual_week"] = wape["v4"] < wape["usual_week"]
            checks[f"{name}_beats_v3"] = wape["v4"] < wape["v3"]
        else:
            checks[f"{name}_not_worse_than_v3"] = wape["v4"] <= wape["v3"] + GATE["others_extra_wape_max"]
        checks[f"{name}_coverage"] = GATE["coverage_min"] <= group["interval_coverage"] <= GATE["coverage_max"]
    by_length = {f"{domain}_{length}_days": compare(rows, answers, ((rows["domain"] == domain) & (rows["length"] == length)).to_numpy(), low, high)
                 for domain in DOMAINS for length in LENGTHS}
    summary = {"version": VERSION, "opened": 1,
               "data": "Sber customers and simulated people never used before; Berka accounts opened once before, for v3",
               "frozen_commit": git("rev-parse", "HEAD"), "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
               "gate": GATE, "checks": checks, "passed": all(checks.values()), **report, "by_history_length": by_length,
               "bill_rule": bill_rule_on_real_accounts(BERKA["test"])}
    write(target, summary)
    if summary["passed"]:
        (OUTPUT / "active.json").write_text(json.dumps({"version": VERSION, "bundle": f"{VERSION}/model.joblib"}) + "\n",
                                            encoding="utf-8", newline="\n")
    show(report)
    print("\n", summary["bill_rule"], json.dumps(checks, indent=2), "PASSED" if summary["passed"] else "FAILED: v3 stays active")


def write(path: Path, content: dict) -> None:
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")


def show(report: dict) -> None:
    for name, group in report.items():
        print(f"\n{name}: {group['rows']} forecasts, {group['users']} people, 80% range covers "
              f"{group.get('interval_coverage')} width {group.get('interval_width')}")
        print(pd.DataFrame({key: value for key, value in group.items() if isinstance(value, dict)}).T.to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("train", "holdout"))
    {"train": train, "holdout": holdout}[parser.parse_args().stage]()
