"""Train the month outlook (F3), then judge the frozen model on unseen people exactly once.

  uv run python scripts/prepare_bank_data.py               # once: public bank data into data/raw
  uv run python scripts/train_month_outlook.py train       # development accounts only
  uv run python scripts/train_month_outlook.py holdout     # one run, needs a committed model
  uv run python scripts/train_month_outlook.py standing    # tuning people: warnings that stayed on

People are split exactly as for the seven-day forecast: real accounts by the last digit of the
account number, simulated people by seed. The model is fitted on the training people; the point
where the app starts to warn comes from the tuning people.

A warning counts only on days when the budget has not been exceeded yet. Saying "over budget"
afterwards is not a forecast.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

os.environ.setdefault("OMP_NUM_THREADS", "4")  # Four models are fitted at the same time.
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from finance_ml.models.month_outlook import (
    FEATURES, HIGH, LEVELS, LOW, MAX_MONTHS, MIDDLE, MonthForecaster, bills_known, month_length, month_so_far, warning_level,
)
from finance_ml.models.personal_forecast import BILL_HISTORY_DAYS, to_share
from finance_ml.recurring import Payment
from prepare_bank_data import SHA256, URL
from train_personal_forecast import REAL, SIMULATED, equal_domains, real_people, simulated_people, write

VERSION = "month-v1.0.0"
OUTPUT = ROOT / "artifacts/month_outlook"
MONTHS_PER_PERSON = {"real": 2, "simulated": 4}
BUDGETS = (0.85, 1.0, 1.15)  # Shares of the usual month.
THRESHOLDS = (0.5, 0.55, 0.6, 0.65, 0.7)
RIGHT_MIN = 0.6  # The app starts to warn where at least this share of warnings came true.
RULE = 0.8  # What budget apps commonly do: tell the owner when 80% of the budget is spent.
CHECK_DAYS = (5, 10, 15, 20)
# Written before the final test is opened. Every condition must hold, or the app shows the
# expected total without a percentage.
GATE = {
    "warnings_real": "budget = usual month, with one and with three earlier months: the share of warnings that came "
                     "true is not below the 80% rule, and months warned five or more days ahead are at least 1.5 times as many",
    "total_real": "with one and with three earlier months: lower error of the month total than repeating the same days "
                  "of the earlier months, on days 5, 10, 15 and 20 together",
    "chance_real": "shown chance within 0.10 of what happened, in each fifth holding 100 forecasts or more, "
                   "budgets of 0.85, 1.0 and 1.15 usual months together",
    "warnings_simulated": "neither share below the 80% rule",
}


def months_tracked(first: date, last: date) -> list[date]:
    months, month = [], first if first.day == 1 else (first.replace(day=1) + timedelta(days=32)).replace(day=1)
    while month.replace(day=month_length(month)) <= last:
        months.append(month)
        month = (month + timedelta(days=32)).replace(day=1)
    return months


def person_rows(task: tuple[str, str, int, pd.DataFrame, list[Payment], bool]) -> list[dict]:
    """Every evening of some months of one person, seen with one or three earlier months of history."""
    domain, user, seed, daily, payments, training = task
    start = daily["date"].iloc[0]
    months, rows = months_tracked(start, daily["date"].iloc[-1]), []
    if len(months) <= MAX_MONTHS:
        return rows
    rng = np.random.default_rng(seed)
    choices = np.arange(MAX_MONTHS, len(months))
    for index in sorted(rng.choice(choices, min(MONTHS_PER_PERSON[domain], len(choices)), replace=False)):
        month = months[index]
        mine = [p for p in payments if month - timedelta(days=BILL_HISTORY_DAYS) <= p.day <= month.replace(day=month_length(month))]
        total = sum(p.amount for p in mine if p.day >= month)
        for count in ((int(rng.integers(1, MAX_MONTHS + 1)),) if training else (1, MAX_MONTHS)):
            used = months[index - count:index]
            # A person with three finished months usually has more; bills are found in all of them.
            tracked = used[0] if count < MAX_MONTHS else start
            for day in range(1, month_length(month)):
                if training and (day + seed) % 4:
                    continue  # Two days in a row say almost the same.
                today = month.replace(day=day)
                known = [p for p in mine if tracked <= p.day <= today]
                seen = month_so_far(known, bills_known(known, tracked, today), used, today)
                if seen is None:
                    break
                rows.append({**seen.features, "domain": domain, "user": user, "month": month.isoformat(),
                             "usual": seen.usual, "total": total / seen.usual})
    return rows


def build_rows(split: str) -> pd.DataFrame:
    with ProcessPoolExecutor(8) as pool:
        people = [(*person, split == "train") for person in (*real_people(REAL[split]), *simulated_people(SIMULATED[split]))]
        return pd.DataFrame([row for rows in pool.map(person_rows, people, chunksize=16) for row in rows])


def warnings(rows: pd.DataFrame, flag: np.ndarray, budget: float) -> dict[str, float]:
    """The first warning of each month, given before the budget was exceeded."""
    key = ["user", "month"]
    over = rows.groupby(key)["total"].first() > budget
    passed = rows[rows["spent"] > budget].groupby(key)["day"].min()
    first = rows[flag & (rows["spent"] <= budget).to_numpy()].groupby(key)["day"].min()
    right = first[over.loc[first.index].to_numpy()]
    # A month that goes over on its very last day has no earlier evening above the budget.
    ahead = passed.reindex(right.index).fillna(32) - right
    return {"months_warned": len(first), "came_true": round(len(right) / max(1, len(first)), 4),
            "over_months_warned_5_days_ahead": round(float((ahead >= 5).sum() / max(1, over.sum())), 4)}


def describe(rows: pd.DataFrame, rest: np.ndarray, model: MonthForecaster) -> dict:
    """Everything the gate needs, for one kind of people with one length of history."""
    spent, total, usual = (rows[name].to_numpy() for name in ("spent", "total", "usual"))
    chosen = rows["day"].isin(CHECK_DAYS).to_numpy()
    left = total - spent

    def error(predicted: np.ndarray) -> float:
        return round(float((np.abs(predicted - total) * usual)[chosen].sum() / (total * usual)[chosen].sum()), 4)

    result = {"people": int(rows["user"].nunique()), "months": int(rows.groupby(["user", "month"]).ngroups),
              "total_error": {"model": error(spent + rest[:, MIDDLE]), "same_days_of_earlier_months": error(spent + rows["same_days"].to_numpy()),
                              "spending_pace": error(spent / rows["day"].to_numpy() * (rows["day"] + rows["days_left"]).to_numpy())},
              "range_coverage": round(float(((left >= rest[:, LOW] - 1e-9) & (left <= rest[:, HIGH] + 1e-9))[chosen].mean()), 4),
              "budgets": {}}
    shown, happened = [], []
    for budget in BUDGETS:
        chance = model.chance_over(rest, budget - spent)
        rules = {f"chance_{threshold}": chance >= threshold for threshold in THRESHOLDS}
        rules |= {"spent_80_percent": spent >= RULE * budget, "same_days_over": spent + rows["same_days"].to_numpy() > budget}
        result["budgets"][str(budget)] = {
            "months_over": round(float((rows.groupby(["user", "month"])["total"].first() > budget).mean()), 4),
            **{name: warnings(rows, flag, budget) for name, flag in rules.items()}}
        shown.append(chance[chosen])
        happened.append(total[chosen] > budget)
    shown, happened = np.concatenate(shown), np.concatenate(happened)
    fifth = np.minimum(4, (shown * 5).astype(int))
    result["chance"] = [{"from": i / 5, "forecasts": int((fifth == i).sum()), "shown": round(float(shown[fifth == i].mean()), 4),
                         "happened": round(float(happened[fifth == i].mean()), 4)} for i in range(5) if (fifth == i).any()]
    return result


def groups(rows: pd.DataFrame):
    for domain in ("real", "simulated"):
        for count in (1, MAX_MONTHS):
            yield f"{domain}_{count}_months", ((rows["domain"] == domain) & (rows["months_used"] == count)).to_numpy()


def train() -> None:
    fit, tune = build_rows("train"), build_rows("tune")
    x, left = fit[list(FEATURES)], to_share((fit["total"] - fit["spent"]).clip(lower=0).to_numpy())
    weight = equal_domains(fit, np.ones(len(fit)))

    def boosted(level: float) -> HistGradientBoostingRegressor:
        # Large leaves: the evenings of one month are almost the same example.
        return HistGradientBoostingRegressor(loss="quantile", quantile=level, max_iter=150, learning_rate=0.06,
                                             min_samples_leaf=600, random_state=42).fit(x, left, weight)

    with ThreadPoolExecutor(4) as pool:
        models = list(pool.map(boosted, LEVELS))
    bundle = {"version": VERSION, "features": FEATURES, "levels": LEVELS, "models": models, "warn_at": None}
    model = MonthForecaster(bundle)
    rest = model.rest(tune)
    report = {name: describe(tune[mask].reset_index(drop=True), rest[mask], model) for name, mask in groups(tune)}
    bundle["warn_at"] = next(threshold for threshold in THRESHOLDS if all(
        group["budgets"]["1.0"][f"chance_{threshold}"]["came_true"] >= RIGHT_MIN for group in report.values()))
    folder = OUTPUT / VERSION
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, folder / "model.joblib", compress=3)
    write(folder / "training_report.json", {
        "version": VERSION, "warn_at": bundle["warn_at"], "gate": GATE,
        "data": {"real": {"source": URL, "sha256": SHA256, "split_by_last_digit": REAL},
                 "simulated": {split: {**config, "start": config["start"].isoformat()} for split, config in SIMULATED.items()}},
        "training_rows": len(fit), "tuning_people": report,
        "model_sha256": hashlib.sha256((folder / "model.joblib").read_bytes()).hexdigest()})
    show(report, bundle["warn_at"])


def gate_checks(report: dict, warn_at: float) -> dict[str, bool]:
    checks = {}
    for name, group in report.items():
        mine, rule = (group["budgets"]["1.0"][key] for key in (f"chance_{warn_at}", "spent_80_percent"))
        ahead = "over_months_warned_5_days_ahead"
        if name.startswith("simulated"):
            checks[f"{name}_warnings"] = mine["came_true"] >= rule["came_true"] and mine[ahead] >= rule[ahead]
            continue
        checks[f"{name}_warnings_come_true"] = mine["came_true"] >= rule["came_true"]
        checks[f"{name}_warnings_ahead"] = mine[ahead] >= 1.5 * rule[ahead]
        checks[f"{name}_total"] = group["total_error"]["model"] < group["total_error"]["same_days_of_earlier_months"]
        checks[f"{name}_chance"] = all(abs(part["shown"] - part["happened"]) <= 0.10 for part in group["chance"] if part["forecasts"] >= 100)
    return checks


def holdout() -> None:
    folder = OUTPUT / VERSION
    target, model_path = folder / "holdout_report.json", folder / "model.joblib"
    if target.exists():
        raise SystemExit("The final test was already opened once; it must not be run again.")
    tracked = ["scripts/train_month_outlook.py", "scripts/train_personal_forecast.py", "scripts/prepare_bank_data.py",
               "src/finance_ml", str(folder.relative_to(ROOT))]

    def git(*command: str) -> str:
        return subprocess.run(["git", *command], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()

    if git("status", "--porcelain", "--", *tracked):
        raise SystemExit("Commit the model and code before opening the final test.")
    rows, model = build_rows("test"), MonthForecaster(joblib.load(model_path))
    rest = model.rest(rows)
    report = {name: describe(rows[mask].reset_index(drop=True), rest[mask], model) for name, mask in groups(rows)}
    checks = gate_checks(report, model.warn_at)
    passed = all(checks.values())
    write(target, {"version": VERSION, "opened": 1, "frozen_commit": git("rev-parse", "HEAD"),
                   "data": "accounts and simulated people never used for this model; the same people judged the seven-day forecast",
                   "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(), "warn_at": model.warn_at,
                   "gate": GATE, "checks": checks, "passed": passed, **report})
    (OUTPUT / "active.json").write_text(json.dumps({"version": VERSION, "bundle": f"{VERSION}/model.joblib", "gives_chance": passed}) + "\n",
                                        encoding="utf-8", newline="\n")
    show(report, model.warn_at)
    print("\n", json.dumps(checks, indent=2), "PASSED" if passed else "FAILED: the app shows the total without a chance")


def standing(rows: pd.DataFrame, chance: np.ndarray, warn_at: float) -> dict:
    """Stricter than the final test: a warning that was withdrawn before the budget was exceeded is worth nothing."""
    counts = {"spent_80_percent": [0, 0, 0], "warning_without_memory": [0, 0, 0], "warning_as_shown": [0, 0, 0]}
    over = 0
    for _, month in rows.assign(chance=chance).sort_values("day").groupby(["user", "month"]):
        inside = month[month["spent"] <= 1]
        levels, warned = [], False
        for value in inside["chance"]:
            levels.append(warning_level(value, warn_at, warned) in ("likely", "watch"))
            warned = levels[-1]
        went_over = month["total"].iloc[0] > 1
        over += went_over
        end = month.loc[month["spent"] > 1, "day"].min()
        end = 32 if np.isnan(end) else end
        for name, flag in (("spent_80_percent", inside["spent"] >= RULE), ("warning_without_memory", inside["chance"] >= warn_at),
                           ("warning_as_shown", pd.Series(levels, inside.index, dtype=bool))):
            counts[name][1] += int(flag.sum())
            counts[name][2] += int(flag.sum()) * went_over
            if went_over and len(flag) and flag.iloc[-1]:
                since = inside.loc[~flag, "day"].max()
                counts[name][0] += end - (1 if np.isnan(since) else since + 1) >= 5
    return {"months_over": int(over), **{name: {
        "over_months_warned_5_days_ahead_without_a_break": round(float(ahead / over), 4),
        "warning_days_in_months_that_went_over": round(float(right / max(1, days)), 4)} for name, (ahead, days, right) in counts.items()}}


def standing_report() -> None:
    """Added after the final test, so it uses the tuning people and is not final-test evidence."""
    model = MonthForecaster(joblib.load(OUTPUT / VERSION / "model.joblib"))
    rows = build_rows("tune")
    chance = model.chance_over(model.rest(rows), (1 - rows["spent"]).to_numpy())
    report = {name: standing(rows[mask], chance[mask], model.warn_at) for name, mask in groups(rows)}
    write(OUTPUT / VERSION / "standing_report.json", {"version": VERSION, "data": "tuning people, budget = usual month", **report})
    print(json.dumps(report, indent=2))


def show(report: dict, warn_at: float) -> None:
    print(f"warn at {warn_at}")
    for name, group in report.items():
        print(f"\n{name}: {group['months']} months of {group['people']} people, error {group['total_error']}, range covers {group['range_coverage']}")
        print("   chance shown/happened", [(part["shown"], part["happened"], part["forecasts"]) for part in group["chance"]])
        for budget, rules in group["budgets"].items():
            print(f"   budget {budget} over {rules['months_over']}", {key: tuple(value.values()) for key, value in rules.items()
                  if key in (f"chance_{warn_at}", "spent_80_percent", "same_days_over")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("train", "holdout", "standing"))
    {"train": train, "holdout": holdout, "standing": standing_report}[parser.parse_args().stage]()
