"""Check the sample Vietnamese spenders against numbers and people that were not used to make them.

  uv run python scripts/prepare_sber_data.py           # once: public card payments into data/raw
  uv run python scripts/prepare_bank_data.py           # once: public bank data into data/raw
  uv run python scripts/validate_vietnam.py measure    # daily rhythm of real people -> data/reference
  uv run python scripts/validate_vietnam.py check      # development people, as often as needed
  uv run python scripts/validate_vietnam.py final      # people never used by this generator, one run
  uv run python scripts/validate_vietnam.py export     # sample people as CSV into data/processed/vietnam
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
os.environ.setdefault("OMP_NUM_THREADS", "2")  # Several processes train at once.
import numpy as np
import pandas as pd
from scipy.optimize import nnls
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import cross_val_predict
from sklearn.metrics import roc_auc_score

from finance_ml.data import vietnam
from finance_ml.data.population import simulate_payments
from finance_ml.models.personal_forecast import FEATURES_V3
import prepare_bank_data as berka
import prepare_sber_data as sber
import train_personal_forecast as forecast

REPORT = ROOT / "docs/vietnam-population"
# Two-digit endings of Sber customer numbers. 0-15 were used by the separate v4 experiment.
# Berka accounts ending in 8 or 9 are new to this generator, but earlier forecasts were tested on them.
RHYTHM = tuple(range(20, 30))
PEOPLE = {"check": {"sber": tuple(range(40, 44)), "berka": (2,), "seed": 11}, "final": {"sber": tuple(range(30, 36)), "berka": (8, 9), "seed": 7301}}
# Written before the first check. Every condition is reported, passed or not.
GATE = {
    "1_survey": {"largest_block_error_percent": 2.0},
    "2_regions": {"mean_share_error_points": 1.5, "and": "smaller than using the national shares everywhere"},
    "2_health": {"households_over_10_percent": [4.5, 18.0], "and": "more often in the poorest fifth than in the richest"},
    "3_rhythm": {"auc_max": 0.80, "and": "lower than the earlier generator"},
    "4_forecast": {"sber": "trained on samples only, lower WAPE than the average and than the earlier generator",
                   "berka": "lower WAPE than the average and than the earlier generator"},
}
START, N_DAYS = date(2025, 1, 6), 364
KINDS = {"food": "food", "transport": "transport", "shopping": "shopping", "health": "health", "entertainment": "entertainment", "other": "other"}


def real_cards(buckets: tuple[int, ...]) -> pd.DataFrame:
    frame = sber.load_card_payments(buckets)
    frame["day"] = (frame["date"] - pd.Timestamp(sber.FIRST_DAY)).dt.days
    frame["kind"] = frame["category"].map(KINDS)
    frame.loc[frame["purpose"].isin([sber.group_name(3), sber.group_name(91)]), "kind"] = "phone"
    return frame.dropna(subset=["kind"])


# ---- the rhythm of real people, kept only as aggregates -----------------------------------------
def measure() -> None:
    first, n_days = 14, 700
    frame = real_cards(RHYTHM)
    frame = frame[(frame["day"] >= first) & (frame["day"] < first + n_days)].assign(log=lambda f: np.log(f["amount"]))
    people, kinds = frame["account_id"].nunique(), {}
    per_kind = frame.groupby(["account_id", "kind"])["log"].agg(["mean", "size"])
    together = per_kind["mean"].where(per_kind["size"] >= 20).unstack().cov().to_numpy()
    common = float(together[~np.eye(len(together), dtype=bool)].mean())
    # Each customer counts once; adding up all money would mostly describe the biggest spenders.
    split = frame.pivot_table(index="account_id", columns="kind", values="amount", aggfunc="sum", fill_value=0)
    shares = split.div(split.sum(axis=1), axis=0).mean()
    for kind, part in frame.groupby("kind"):
        own = part.groupby("account_id").agg(n=("log", "size"), mean=("log", "mean"), total=("amount", "sum"))
        count = own["n"].reindex(frame["account_id"].unique(), fill_value=0)
        within = part["log"] - part.groupby("account_id")["log"].transform("mean")
        amount_sd = float(within.std())
        # One step further in at both ends: no single payment of a real person is kept.
        steps = within.quantile(np.linspace(0.0005, 0.9995, 101)).round(3).tolist()
        often = own[own["n"] >= 10]
        size_var = often["mean"].var() - (amount_sd ** 2 / often["n"]).mean()
        rate_var = max(0.0, count.var() - count.mean()) / count.mean() ** 2
        slope = np.polyfit(np.log(often["total"]), np.log(often["n"]), 1)[0]
        kinds[kind] = {"per_month": count.mean() / n_days * vietnam.DAYS_PER_MONTH, "share": shares[kind],
                       "rate_sd": np.sqrt(np.log1p(rate_var)), "size_sd": np.sqrt(max(0.0, size_var - common)), "amount_steps": steps,
                       "frequency_part": float(np.clip(slope, 0, 1))}
    # Some people always pay similar amounts and others do not.
    usual = frame["log"] - frame.groupby(["account_id", "kind"])["log"].transform("mean")
    own_sd = usual.groupby(frame["account_id"]).std()
    daily = frame.groupby(["account_id", "day"])["amount"].agg(["size", "sum"])
    grid = {name: daily[name].unstack(fill_value=0).reindex(columns=range(first, first + n_days), fill_value=0).to_numpy(float) for name in ("size", "sum")}
    weekday = (np.arange(first, first + n_days) + sber.FIRST_DAY.weekday()) % 7
    paid, spent = (np.array([values[:, weekday == day].mean() for day in range(7)]) / values.mean() for values in grid.values())
    weeks = grid["size"].reshape(people, n_days // 7, 7).sum(2)
    level = weeks.mean(1)
    centered, lags = weeks - level[:, None], (1, 2, 4, 8, 12)
    # Counting noise has no memory, so what neighbouring weeks share is real change in activity.
    shared = [np.median((centered[:, :-lag] * centered[:, lag:]).mean(1) / level ** 2) for lag in lags]
    keeps = (0.6, 0.95)
    weight, _ = nnls(np.array([[keep ** lag for keep in keeps] for lag in lags]), np.array(shared))
    own = (weeks.var(1) - level) / level ** 2
    write(vietnam.REFERENCE / "spending_rhythm.json", {
        "source": sber.URL, "sha256": sber.SHA256, "customers": people, "customer_number_endings": RHYTHM,
        "note": "Aggregates of anonymous card payments in Russia, 2017-2018. Measured by scripts/validate_vietnam.py.",
        "kinds": {kind: {key: value if isinstance(value, list) else round(float(value), 4) for key, value in facts.items()} for kind, facts in kinds.items()},
        "person_size_sd": round(float(np.sqrt(common)), 4), "amount_spread_sd": round(float(np.log(own_sd).std()), 4),
        "phone_part": round(float(kinds["phone"]["share"] / (kinds["phone"]["share"] + kinds["transport"]["share"])), 4),
        "weekday_payments": paid.round(4).tolist(), "weekday_amount": (spent / paid).round(4).tolist(),
        "activity": {"parts": [{"keep": keep, "sd": round(float(np.sqrt(np.log1p(w))), 4)} for keep, w in zip(keeps, weight)],
                     "person_sd": round(float(np.log(np.clip(own, 0.02, None)).std() / 2), 4)}})
    print((vietnam.REFERENCE / "spending_rhythm.json").read_text())


# ---- 1 and 2: the survey ------------------------------------------------------------------------
def group_people(seed: int, n_users: int) -> dict[str, pd.DataFrame]:
    return {group: vietnam.simulate_group([seed, i], budget, group.split("/")[0], n_users, N_DAYS, START)
            for i, (group, budget) in enumerate(vietnam.budgets().items())}


def per_month(frame: pd.DataFrame, n_users: int) -> np.ndarray:
    return frame.groupby("block")["amount"].sum().reindex(vietnam.BLOCKS, fill_value=0).to_numpy() / n_users / N_DAYS * vietnam.DAYS_PER_MONTH


def check_survey(people: dict[str, pd.DataFrame], n_users: int) -> dict:
    mine = {group: per_month(frame, n_users) for group, frame in people.items()}
    groups = {group: {"survey_total": round(vietnam.survey()["6.7", group, "total"] * 1000), "sample_total": round(values.sum()),
                      "shares_percent": dict(zip(vietnam.BLOCKS, (values / values.sum() * 100).round(1).tolist()))} for group, values in mine.items()}
    errors = {group: abs(mine[group].sum() / facts["survey_total"] - 1) * 100 for group, facts in groups.items()}
    for area in vietnam.AREAS:
        average, wanted = np.mean([mine[f"{area}/{q}"] for q in vietnam.QUINTILES], axis=0), vietnam.blocks("6.10", area)
        block_errors = np.abs(average / average.sum() / (wanted / wanted.sum()) - 1) * 100
        errors |= {f"{area} {block}": error for block, error in zip(vietnam.BLOCKS, block_errors)}
    return {"groups": groups, "largest_error_percent": round(max(errors.values()), 2)}


def check_regions(seed: int, n_users: int) -> dict:
    """The six regions give only their five totals; how the money is split was not used anywhere."""
    regions = ("red_river_delta", "northern_midlands", "central_coast", "central_highlands", "south_east", "mekong_delta")
    national, rows = vietnam.blocks("6.14", "all"), {}
    for number, region in enumerate(regions):
        mine = np.zeros(len(vietnam.BLOCKS))
        for i, quintile in enumerate(vietnam.QUINTILES):
            total = vietnam.survey()["6.7", f"{region}/{quintile}", "total"] * 1000
            mine += per_month(vietnam.simulate_group([seed, 100 + number, i], vietnam.shares_at(total) * total, "rural", n_users, N_DAYS, START), n_users)
        real = vietnam.blocks("6.12", region)
        real, mine, flat = (values / values.sum() * 100 for values in (real, mine, national))
        rows[region] = {"error_points": round(float(np.abs(mine - real).mean()), 2), "national_shares_error_points": round(float(np.abs(flat - real).mean()), 2),
                        "survey": dict(zip(vietnam.BLOCKS, real.round(1).tolist())), "sample": dict(zip(vietnam.BLOCKS, mine.round(1).tolist()))}
    return {"regions": rows, **{key: round(float(np.mean([row[key] for row in rows.values()])), 3) for key in ("error_points", "national_shares_error_points")}}


def check_health(people: dict[str, pd.DataFrame], n_users: int) -> dict:
    """Households where health takes over 10% of a year's spending (table 6.25). Only averages were used."""
    over = {}
    for group, frame in people.items():
        # Three and four people in turn: the survey's average household has about 3.5.
        sizes = np.tile([3, 4], n_users)
        home = np.repeat(np.arange(len(sizes)), sizes)[:n_users]
        own = frame.assign(home=home[frame["person"]])
        health = own[own["block"] == "health"].groupby("home")["amount"].sum().reindex(range(home[-1]), fill_value=0)
        over[group] = float((health / own.groupby("home")["amount"].sum().reindex(range(home[-1])) > 0.10).mean() * 100)
    urban = 0.382  # Share of urban people implied by the survey's own urban, rural and national averages.
    fifths = {q: round(urban * over[f"urban/{q}"] + (1 - urban) * over[f"rural/{q}"], 1) for q in vietnam.QUINTILES}
    return {"sample": {"all": round(float(np.mean(list(fifths.values()))), 1), **fifths},
            "survey": {group: vietnam.survey()["6.25", group, "health_over_10_percent"] for group in ("all", *vietnam.QUINTILES)}}


# ---- 3: can a classifier tell sample people from real ones? --------------------------------------
def rhythm_features(daily: np.ndarray, count: np.ndarray) -> list[float]:
    n_weeks = len(daily) // 7
    spent, paid = daily[:n_weeks * 7].reshape(n_weeks, 7).sum(1), count[:n_weeks * 7].reshape(n_weeks, 7).sum(1)
    active = daily[daily > 0]
    quiet = max((len(run) for run in "".join("x" if value else "." for value in count).split("x")), default=0)
    ordered = np.sort(daily)[::-1] / daily.sum()
    follow = [float(np.nan_to_num(np.corrcoef(values[:-1], values[1:])[0, 1])) for values in (spent, paid)]
    return [float((count > 0).mean()), float(count.mean()), float(paid.std() / paid.mean()), float(spent.std() / spent.mean()), *follow,
            float(ordered[0]), float(ordered[:9].sum()), float(np.median(active) / active.mean()), float(np.log(active).std()), float(quiet), float(count.max())]


def table_of(days: np.ndarray, amounts: np.ndarray, n_days: int) -> list[float]:
    return rhythm_features(np.bincount(days, amounts, n_days), np.bincount(days, None, n_days))


def check_rhythm(seed: int, buckets: tuple[int, ...], n_users: int) -> dict:
    """Everyday payments only: the card data has almost no rent, bills or school fees.

    The sample people get the card customers' own split of spending, so only the rhythm can differ.
    """
    n_days, first = 182, 280
    cards = real_cards(buckets)
    cards = cards[(cards["day"] >= first) & (cards["day"] < first + n_days)]
    real = [table_of(own["day"].to_numpy() - first, own["amount"].to_numpy(), n_days) for _, own in cards.groupby("account_id") if len(own) >= 20][:n_users]
    budget = {kind: facts["share"] * 1e6 for kind, facts in vietnam.rhythm()["kinds"].items()}
    start = (pd.Timestamp(sber.FIRST_DAY) + pd.Timedelta(first, unit="D")).date()
    mine = []
    for child in np.random.SeedSequence([seed, 3]).spawn(len(real)):
        days, _, amounts = zip(*vietnam.everyday_payments(np.random.default_rng(child), budget, start, n_days))
        mine.append(table_of(np.array(days), np.array(amounts), n_days))
    earlier = []
    for own in simulate_payments(seed, len(real), n_days, start)[1].values():
        everyday = [p for p in own if p.category not in ("housing", "utilities")]
        earlier.append(table_of(np.array([(p.day - start).days for p in everyday]), np.array([p.amount for p in everyday]), n_days))

    def auc(fake: list) -> float:
        x, y = np.array(real + fake), np.repeat([0, 1], [len(real), len(fake)])
        forest = RandomForestClassifier(400, min_samples_leaf=5, random_state=0, n_jobs=4)
        return round(float(roc_auc_score(y, cross_val_predict(forest, x, y, cv=5, method="predict_proba")[:, 1])), 3)

    names = ("active_days", "payments_per_day", "weekly_payments_cv", "weekly_spending_cv", "spending_follows", "payments_follow", "largest_day", "largest_9_days",
             "median_to_mean_day", "log_sd_day", "longest_quiet", "most_payments_in_a_day")
    medians = {name: [round(float(np.median(np.array(rows)[:, i])), 3) for rows in (real, mine, earlier)] for i, name in enumerate(names)}
    return {"people": len(real), "auc": auc(mine), "auc_earlier_generator": auc(earlier), "medians_real_sample_earlier": medians}


# ---- 4: learn from samples only, then forecast real people ---------------------------------------
def samples(maker, seed: int, n_users: int):
    daily, payments = maker(seed, n_users, N_DAYS, START)
    for index, (user, frame) in enumerate(daily.groupby("user_id")):
        yield "simulated", user, index, frame.reset_index(drop=True), payments[user]


TRAINING_SEEDS = 5  # One training run is not enough: results on bank accounts differ by a third between seeds.


def forecast_rows(people: list) -> pd.DataFrame:
    return pd.DataFrame([row for person in people for row in forecast.person_rows(person)])


def real_rows(source: str, endings: tuple[int, ...]) -> pd.DataFrame:
    debits = sber.load_card_payments(endings) if source == "sber" else berka.load_debits(endings)
    return forecast_rows(list(forecast.daily_people(debits))[:800])


def learned(task: tuple[str, int]):
    name, seed = task
    maker, n_users = {"sample": (vietnam.simulate_vietnam, 60), "earlier": (simulate_payments, 600)}[name]
    fit = forecast_rows(list(samples(maker, seed, n_users)))
    level = fit.groupby("user")["actual"].transform("mean")
    weight = np.clip((fit["scale"] / level.where(level > 0, fit["scale"])).to_numpy(), 0.02, 5)
    return forecast.boosted(0.55).fit(fit[list(FEATURES_V3)], (fit["actual"] / fit["scale"]).to_numpy(), weight)


def check_forecast(seed: int, people: dict) -> dict:
    """Average error over several training runs, for 600 people from each generator."""
    tasks = [(name, seed + number) for name in ("sample", "earlier") for number in range(TRAINING_SEEDS)]
    with ProcessPoolExecutor(6) as pool:
        tables = {source: pool.submit(real_rows, source, people[source]) for source in ("sber", "berka")}
        models = list(zip(tasks, pool.map(learned, tasks)))
        tables = {source: table.result() for source, table in tables.items()}
    result = {}
    for source, table in tables.items():
        scale = table["scale"].to_numpy()
        answers = [(name, np.maximum(0, model.predict(table[list(FEATURES_V3)])) * scale) for (name, _), model in models]
        for stage, mask in (("early", (table["length"] < 28).to_numpy()), ("full", (table["length"] >= 28).to_numpy())):
            rows = table[mask]
            wapes = {name: [forecast.errors(rows, values[mask])["wape"] for other, values in answers if other == name] for name in ("sample", "earlier")}
            result[f"{source}_{stage}"] = {
                "people": int(rows["user"].nunique()), "average": forecast.errors(rows, rows["month_scale"].to_numpy())["wape"],
                **{name: round(float(np.mean(values)), 4) for name, values in wapes.items()}, "each_run": wapes}
    return result


# ---- everything together ---------------------------------------------------------------------------
def fingerprint() -> str:
    files = ("src/finance_ml/data/vietnam.py", "scripts/validate_vietnam.py", "data/reference/ksms_2024.csv", "data/reference/spending_rhythm.json")
    return hashlib.sha256(b"".join((ROOT / name).read_bytes() for name in files)).hexdigest()


def survey_parts(seed: int) -> dict:
    groups, n_users = group_people(seed, 900), 900
    return {"1_survey": check_survey(groups, n_users), "2_regions": check_regions(seed, 60), "2_health": check_health(groups, n_users)}


def run(stage: str) -> dict:
    people = PEOPLE[stage]
    with ProcessPoolExecutor(3) as pool:
        survey = pool.submit(survey_parts, people["seed"])
        cards = pool.submit(check_rhythm, people["seed"], people["sber"], 800)
        ahead = pool.submit(check_forecast, people["seed"], people)
        report = {"stage": stage, "fingerprint": fingerprint(), "gate": GATE, "people": people, **survey.result(),
                  "3_rhythm": cards.result(), "4_forecast": ahead.result()}
    regions, health, rhythm, results = report["2_regions"], report["2_health"]["sample"], report["3_rhythm"], report["4_forecast"]
    low, high = GATE["2_health"]["households_over_10_percent"]
    report["checks"] = {
        "1_survey": report["1_survey"]["largest_error_percent"] <= GATE["1_survey"]["largest_block_error_percent"],
        "2_regions_close": regions["error_points"] <= GATE["2_regions"]["mean_share_error_points"],
        "2_regions_better_than_national": regions["error_points"] < regions["national_shares_error_points"],
        "2_health_level": low <= health["all"] <= high, "2_health_poorest_over_richest": health["quintile_1"] > health["quintile_5"],
        "3_rhythm_auc": rhythm["auc"] <= GATE["3_rhythm"]["auc_max"], "3_rhythm_better_than_earlier": rhythm["auc"] < rhythm["auc_earlier_generator"],
        **{f"4_{name}_better_than_{other}": row["sample"] < row[other] for name, row in results.items() for other in ("average", "earlier")}}
    report["checks"] = {name: bool(passed) for name, passed in report["checks"].items()}
    return report


def write(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")


def check() -> None:
    print(json.dumps({key: value for key, value in run("check").items() if key not in ("gate", "people")}, indent=1))


def final() -> None:
    target = REPORT / "final_report.json"
    if target.exists():
        raise SystemExit("The final people were already used once; this must not be run again.")
    report = run("final")
    write(target, report)
    print(json.dumps({key: report[key] for key in ("4_forecast", "checks")}, indent=1))


def export() -> None:
    folder = ROOT / "data/processed/vietnam"
    folder.mkdir(parents=True, exist_ok=True)
    _, payments = vietnam.simulate_vietnam(2024, 10, 182, date(2026, 7, 1))
    rows = [{"transaction_id": f"{user}-{p.transaction_id}", "user_id": user, "timestamp": f"{p.day.isoformat()}T12:00:00+07:00", "type": "expense",
             "amount_vnd": int(p.amount), "category": p.category, "is_internal_transfer": False, "note": p.content} for user, own in payments.items() for p in own]
    pd.DataFrame(rows).to_csv(folder / "transactions.csv", index=False)
    print(f"{len(rows):,} payments of {len(payments)} sample people -> {folder / 'transactions.csv'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stage", choices=("measure", "check", "final", "export"))
    {"measure": measure, "check": check, "final": final, "export": export}[parser.parse_args().stage]()
