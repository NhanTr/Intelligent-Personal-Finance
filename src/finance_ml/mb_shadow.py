"""One MB account per experiment. Never loaded by production predictors."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from math import exp, log
from statistics import median

import numpy as np

from finance_ml.data.vietnam import budgets, simulate_group


@dataclass(frozen=True)
class Answer:
    at: datetime
    confirmed: datetime
    kind: str
    amount: int
    category: str


def suggest(at, kind, amount, decision, history):
    """Rank unresolved bank rows only. Scores are votes, not probabilities."""
    if not decision["needs_review"] or decision["reason"] == "conflicting_rules":
        return decision
    votes = Counter()
    for past in history:
        if past.kind != kind or past.confirmed >= at or past.at >= at:
            continue
        days = (at.date() - past.at.date()).days
        hours = abs(at.hour - past.at.hour)
        distance = abs(log(amount / past.amount))
        weight = exp(-days / 90 - 2 * distance - min(hours, 24 - hours) / 6)
        if past.at.weekday() == at.weekday():
            weight *= 1.5
        if 26 <= days <= 35 or (days >= 26 and abs(past.at.day - at.day) <= 2):
            weight *= 2
        votes[past.category] += weight
    if not votes:
        return decision
    for index, choice in enumerate(decision["candidates"]):
        votes[choice["category"]] += .3 / (index + 1)
    return {**decision, "candidates": [{"category": k, "score": v} for k, v in votes.most_common(3)]}


def calibrated_rest(rest, same_days, past_errors):
    """Learn a bounded residual on closed months at the same forecast horizon."""
    if len(past_errors) < 2:
        return rest
    bias = float(np.clip(median(past_errors[-6:]), -.25, .25))
    return max(0., .7 * rest + .3 * same_days + bias)


def personal_threshold(base, answers):
    """Only explicit F4 feedback. A 'not mine' F4.1 report is a separate concept."""
    if len(answers) < 5:
        return base
    normal = [score for score, unusual in answers if not unusual]
    unusual = [score for score, unusual in answers if unusual]
    limit = base
    if len(normal) >= 5:
        limit = max(base, float(np.quantile(normal, .90)))
    if unusual:
        limit = min(limit, min(unusual))
    return float(np.clip(limit, base - .02, base + .02))


def ratio(n, d):
    return round(n / d, 5) if d else None


def classification_metrics(pairs):
    """Pairs of prediction and independently confirmed category (None = unlabelled)."""
    known = [(p, y) for p, y in pairs if y]
    auto = [(p, y) for p, y in known if not p["needs_review"]]
    corrected = sum(p["category"] != y for p, y in auto)
    pending = [(p, y) for p, y in known if p["needs_review"]]
    def hits(k):
        return sum(y in [c["category"] for c in p["candidates"][:k]] for p, y in pending)
    return dict(rows=len(pairs), labelled=len(known), auto_labelled=len(auto), corrections=corrected,
                precision=ratio(len(auto) - corrected, len(auto)),
                coverage=ratio(sum(not p["needs_review"] for p, _ in pairs), len(pairs)),
                pending_labelled=len(pending), top1_pending=ratio(hits(1), len(pending)),
                top3_pending=ratio(hits(3), len(pending)))


def alert_metrics(pairs):
    known = [(flag, truth) for flag, truth in pairs if truth is not None]
    asked = sum(flag for flag, _ in known)
    tp = sum(flag and truth for flag, truth in known)
    positives = sum(bool(y) for _, y in known)
    return dict(rows=len(pairs), alerts=sum(int(flag) for flag, _ in pairs), labelled=len(known),
                answered=asked, useful_share=ratio(tp, asked),
                precision=ratio(tp, asked) if asked >= 10 else None,
                recall=ratio(tp, positives) if positives >= 10 and len(known) == len(pairs) else None)


def simulate_rhythm(times: list[datetime], start: date, days=90):
    """Resample weekdays and clock times, preserving KSMS block totals exactly."""
    if not times:
        raise ValueError("No MB development history")
    rng = np.random.default_rng(20270101)
    for i, (group, budget) in enumerate(budgets().items()):
        frame = simulate_group([20270101, i], budget, group.split("/")[0], 10, days, start)
        sampled = [times[j] for j in rng.integers(len(times), size=len(frame))]
        for j, moment in enumerate(sampled):
            delta = (moment.weekday() - start.weekday()) % 7
            frame.at[j, "day"] = rng.choice(range(delta, days, 7))
        frame["minute"] = [t.hour * 60 + t.minute for t in sampled]
        frame["source"] = "ksms_mb_simulated"
        yield frame, budget
