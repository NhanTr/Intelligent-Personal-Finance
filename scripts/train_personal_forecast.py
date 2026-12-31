"""Train the personal forecast (F3 v2), then judge the frozen model on new users exactly once.

  uv run python scripts/train_personal_forecast.py train      # development users only
  uv run python scripts/train_personal_forecast.py holdout    # one run, needs a committed model

All data here is simulated. The v1 final test and its unlock record are never read.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.model_selection import GroupKFold

from finance_ml.data.population import simulate_population
from finance_ml.features.forecast_features import FORECAST_FEATURE_COLUMNS, _compute_causal_row
from finance_ml.models.personal_forecast import FEATURES, HORIZON, PersonalForecaster, personal_features, tier

VERSION = "personal-v2.0.0"
OUTPUT = ROOT / "artifacts/forecast"
LENGTHS = (7, 14, 19, 28, 40)
DEV = {"seed": 20261231, "n_users": 160, "n_days": 240, "start": date(2025, 7, 1)}
HOLDOUT = {"seed": 77031, "n_users": 100, "n_days": 240, "start": date(2025, 10, 1)}
SPREAD_FLOOR = 0.25
# Written before the holdout is opened. Every condition must hold or v2 is not activated.
GATE = {"coverage_min": 0.70, "coverage_max": 0.90}


def candidates() -> dict[str, object]:
    boosted = {"learning_rate": 0.05, "min_samples_leaf": 40, "random_state": 42}
    return {
        "hgb_absolute": HistGradientBoostingRegressor(loss="absolute_error", max_iter=150, **boosted),
        "hgb_absolute_long": HistGradientBoostingRegressor(loss="absolute_error", max_iter=300, l2_regularization=1.0, **boosted),
        "hgb_squared": HistGradientBoostingRegressor(max_iter=150, **boosted),
        "random_forest": RandomForestRegressor(150, min_samples_leaf=20, max_features=0.5, random_state=42, n_jobs=4),
    }


def _user_rows(frame: pd.DataFrame) -> list[dict]:
    frame = frame.reset_index(drop=True)
    spend, rows = frame["total_expense_vnd"].to_numpy(), []
    for i in range(27, len(frame) - HORIZON, 5):
        origin = frame["date"][i]
        for length in LENGTHS:
            history = frame.iloc[max(0, i + 1 - length):i + 1]
            if history["total_expense_vnd"].sum() <= 0:
                continue  # The app refuses to forecast here too.
            features, scale = personal_features(history, origin)
            row = {**features, "length": length, "scale": scale, "user": frame["user_id"][0],
                   "actual": float(spend[i + 1:i + 1 + HORIZON].sum()), "last_7d": float(spend[i - 6:i + 1].sum())}
            if length >= 28:
                raw = _compute_causal_row(history, origin, horizon_days=HORIZON)
                row |= {f"v1_{name}": raw[name] for name in FORECAST_FEATURE_COLUMNS}
            rows.append(row)
    return rows


def build_rows(config: dict) -> pd.DataFrame:
    daily = simulate_population(**config)
    with ProcessPoolExecutor(4) as pool:
        parts = pool.map(_user_rows, [frame for _, frame in daily.groupby("user_id")], chunksize=5)
        return pd.DataFrame([row for part in parts for row in part])


def errors(rows: pd.DataFrame, predicted: np.ndarray) -> dict[str, float]:
    error = np.abs(rows["actual"].to_numpy() - predicted)
    size = rows.groupby("user")["actual"].transform("mean").to_numpy()
    keep = size > 0
    return {"mae_vnd": round(float(error.mean())), "wape": round(float(error.sum() / rows["actual"].sum()), 4),
            # Each user counts by their own spending level, so big spenders do not dominate.
            "user_normalized_error": round(float((error[keep] / size[keep]).mean()), 4),
            "bias": round(float((predicted - rows["actual"]).sum() / rows["actual"].sum()), 4)}


def train() -> None:
    rows = build_rows(DEV)
    x, y = rows[list(FEATURES)], rows["actual"] / rows["scale"]
    out_of_user, report = {}, {}
    for name, model in candidates().items():
        prediction = np.zeros(len(rows))
        for fit, test in GroupKFold(5).split(x, y, rows["user"]):
            prediction[test] = np.maximum(0, model.fit(x.iloc[fit], y.iloc[fit]).predict(x.iloc[test]))
        out_of_user[name] = prediction
        report[name] = errors(rows, prediction * rows["scale"].to_numpy())
    report["last_7_days"] = errors(rows, rows["last_7d"].to_numpy())
    report["usual_week"] = errors(rows, rows["scale"].to_numpy())
    chosen = min(candidates(), key=lambda name: report[name]["user_normalized_error"])
    center = out_of_user[chosen]
    # 80% interval from errors on users the fold did not train on, relative to the forecast size.
    residual = (y.to_numpy() - center) / (center + SPREAD_FLOOR)
    tiers = np.array([tier(int(days)) for days in rows["days_used"]])
    intervals = {name: {"low": float(min(0, np.quantile(residual[tiers == name], 0.10))),
                        "high": float(max(0, np.quantile(residual[tiers == name], 0.90)))} for name in ("early", "full")}
    bundle = {"version": VERSION, "features": FEATURES, "estimator": candidates()[chosen].fit(x, y),
              "intervals": intervals, "spread_floor": SPREAD_FLOOR,
              "neutral": {name: float(x[name].median()) for name in FEATURES}}
    folder = OUTPUT / VERSION
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, folder / "model.joblib", compress=3)
    summary = {"version": VERSION, "data": "simulated", "chosen": chosen, "development_users": DEV["n_users"],
               "rows": len(rows), "history_lengths": LENGTHS, "cross_validation_by_user": report,
               "intervals": intervals, "holdout_config": {**HOLDOUT, "start": HOLDOUT["start"].isoformat()}, "gate": GATE,
               "model_sha256": hashlib.sha256((folder / "model.joblib").read_bytes()).hexdigest()}
    (folder / "training_report.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2))


def holdout() -> None:
    folder = OUTPUT / VERSION
    target, model_path = folder / "holdout_report.json", folder / "model.joblib"
    if target.exists():
        raise SystemExit("The holdout was already opened once; it must not be run again.")
    tracked = ["scripts/train_personal_forecast.py", "src/finance_ml", str(folder.relative_to(ROOT))]
    if subprocess.run(["git", "status", "--porcelain", "--", *tracked], cwd=ROOT, capture_output=True, text=True, check=True).stdout:
        raise SystemExit("Commit the model and code before opening the holdout.")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    model = PersonalForecaster(joblib.load(model_path))
    v1 = joblib.load(ROOT / "artifacts/synthetic/models/v1.0.0/bundle.joblib")
    rows = build_rows(HOLDOUT)
    center, low, high = (values * rows["scale"].to_numpy() for values in model.predict_table(rows))
    inside = (rows["actual"] >= low) & (rows["actual"] <= high)

    def compare(mask: np.ndarray, with_v1: bool = False) -> dict:
        part = rows[mask]
        result = {"rows": len(part), "users": int(part["user"].nunique()), "v2": errors(part, center[mask]),
                  "last_7_days": errors(part, part["last_7d"].to_numpy()), "usual_week": errors(part, part["scale"].to_numpy()),
                  "interval_coverage": round(float(inside[mask].mean()), 4)}
        if with_v1:
            table = part[[f"v1_{name}" for name in FORECAST_FEATURE_COLUMNS]].set_axis(list(FORECAST_FEATURE_COLUMNS), axis=1)
            result["v1"] = errors(part, np.asarray(v1.forecast_estimator.predict(table), dtype=float))
        return result

    days = rows["days_used"].to_numpy()
    report = {"early": compare(days < 28), "full": compare(days >= 28, True)}
    checks = {}
    for name, result in report.items():
        for other in ("last_7_days", "usual_week", "v1"):
            if other in result:
                checks[f"{name}_beats_{other}"] = all(result["v2"][key] < result[other][key] for key in ("wape", "user_normalized_error"))
        checks[f"{name}_coverage"] = GATE["coverage_min"] <= result["interval_coverage"] <= GATE["coverage_max"]
    full = days >= 28
    per_user = pd.Series([errors(rows[full & (rows["user"] == user)], center[full & (rows["user"] == user).to_numpy()])["wape"]
                          for user in rows.loc[full, "user"].unique()])
    summary = {"version": VERSION, "data": "simulated, unseen users, new seed", "opened": 1, "frozen_commit": commit,
               "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(), "gate": GATE, "checks": checks,
               "passed": all(checks.values()), **report,
               "by_history_length": {str(n): compare((rows["length"] == n).to_numpy()) for n in LENGTHS},
               "wape_per_user_full": {f"p{q}": round(float(per_user.quantile(q / 100)), 4) for q in (10, 25, 50, 75, 90)}}
    target.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    if summary["passed"]:
        (OUTPUT / "active.json").write_text(json.dumps({"version": VERSION, "bundle": f"{VERSION}/model.joblib"}) + "\n",
                                            encoding="utf-8", newline="\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("train", "holdout"))
    {"train": train, "holdout": holdout}[parser.parse_args().stage]()
