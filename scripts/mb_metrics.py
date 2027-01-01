"""Paired chronological evaluation. Ground truth is never used as a current input."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta

import pandas as pd

from scripts.load_statement import VN
from finance_api.month_outlook import full_months
from finance_ml.mb_shadow import (Answer, alert_metrics, calibrated_rest, classification_metrics,
                                  personal_threshold, ratio, suggest)
from finance_ml.models.month_outlook import MIDDLE, load_month_forecaster, month_length, month_so_far
from finance_ml.recurring import Payment, find_bills


def evaluate_events(events, original, normalized, since):
    answers, prior_scores = [], []
    sorting, alerts = defaultdict(list), defaultdict(list)
    urgent = 0
    for e in events:
        r = e.row
        n, at = r.number, r.moment
        base, known = original.decisions[n], normalized.decisions[n]
        personal = suggest(at, r.kind, r.amount, known, answers)
        if at > since:
            for key, prediction in zip("ABC", (base, known, personal)):
                sorting[key, r.kind].append((prediction, e.label))
        if e.label:
            answers.append(Answer(at, e.confirmed, r.kind, r.amount, e.label))
        if r.kind != "expense" or e.label == "transfer":
            continue
        sa, ta, _ = original.risk[n]
        sb, tb, level = normalized.risk[n]
        threshold = personal_threshold(tb, [(s, y) for when, s, y in prior_scores if when < at])
        flag = sb >= threshold
        if level in ("HIGH", "CRITICAL"):
            flag |= sb >= tb
            urgent += int(at > since)
        if at > since:
            for key, decision in zip("ABC", (sa >= ta, sb >= tb, flag)):
                alerts[key].append((decision, e.feedback[1] if e.feedback else None))
        if e.feedback:
            prior_scores.append((max(at, e.feedback[0]), sb, e.feedback[1]))
    return {k: dict(F1={kind: classification_metrics(sorting[k, kind]) for kind in ("expense", "income")},
                    F4=alert_metrics(alerts[k])) for k in "ABC"}, urgent


def ledger(events, trial, as_of, normalized, exclude_presets=False):
    payments = []
    for e in events:
        r = e.row
        if r.kind != "expense" or r.moment > as_of:
            continue
        if exclude_presets and e.source == "preset":
            continue
        category = trial.decisions[r.number]["category"]
        if e.confirmed and e.confirmed <= as_of and (normalized or e.source == "app"):
            category = e.label
        elif normalized and category == "transfer":
            category = "other"  # still unverified
        if category != "transfer":
            payments.append(Payment(str(r.number), r.moment.date(), r.amount, category, e.content))
    return payments


def monthly(events, original, normalized, budget, since, exclude_presets=False):
    model = load_month_forecaster()
    if model is None:
        raise RuntimeError("Monthly model missing")
    first = events[0].row.moment.date()
    last = events[-1].row.moment.date().replace(day=1)
    errors = defaultdict(list)
    results = {key: [] for key in "ABC"}
    provisional = 0
    month = first.replace(day=1)
    while month < last:
        used = full_months(first, month)
        rows = [e for e in events if e.row.kind == "expense" and e.row.moment.date().replace(day=1) == month]
        truth = sum(e.row.amount for e in rows if e.label != "transfer"
                    and not (exclude_presets and e.source == "preset"))
        closed = datetime.combine(month.replace(day=month_length(month)), time.max, VN)
        if len(used) == 3:
            residuals = {}
            for day in (5, 10, 15, 20):
                today = month.replace(day=day)
                at = datetime.combine(today, time.max, VN)
                projections = []
                for trial, norm in ((original, False), (normalized, True)):
                    history = ledger(events, trial, at, norm, exclude_presets)
                    seen = month_so_far(history, find_bills(history), used, today)
                    if seen is None:
                        break
                    points = model.rest(pd.DataFrame([seen.features]))[0]
                    projections.append((seen, points))
                if len(projections) < 2:
                    continue
                seen, points = projections[1]
                center = calibrated_rest(points[MIDDLE], seen.features["same_days"], errors[day])
                projections.append((seen, (points + center - points[MIDDLE]).clip(min=0)))
                # Residuals only from labels available by the close, with no future corrections.
                observed = sum(p.amount for p in ledger(events, normalized, closed, True, exclude_presets)
                               if p.day.replace(day=1) == month)
                residuals[day] = (observed - seen.spent) / seen.usual - (
                    .7 * points[MIDDLE] + .3 * seen.features["same_days"])
                if datetime.combine(month, time.min, VN) <= since:
                    continue
                for key, (view, rest) in zip("ABC", projections):
                    total = view.spent + view.usual * rest[MIDDLE]
                    warn = None
                    if budget and budget[1] <= at and view.spent <= budget[0]:
                        chance = model.chance_over(rest[None, :], (budget[0] - view.spent) / view.usual)[0]
                        warn = bool(chance >= model.warn_at)
                    results[key].append((truth, abs(total - truth), warn))
            for day, error in residuals.items():
                errors[day].append(error)
            if datetime.combine(month, time.min, VN) > since:
                provisional += sum(e.source == "preset" for e in rows)
        month = closed.date() + timedelta(days=1)

    def summary(rows):
        eligible = [(y > budget[0], warned) for y, _, warned in rows if warned is not None]
        hits = sum(over and warned for over, warned in eligible)
        return dict(checkpoints=len(rows), wape=ratio(sum(r[1] for r in rows), sum(r[0] for r in rows)),
                    budget_checks=len(eligible), warning_precision=ratio(hits, sum(w for _, w in eligible)),
                    warning_recall=ratio(hits, sum(y for y, _ in eligible)))
    return {k: summary(v) for k, v in results.items()}, provisional
