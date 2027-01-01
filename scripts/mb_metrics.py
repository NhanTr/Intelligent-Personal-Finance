"""Paired chronological evaluation. Ground truth is never used as a current input."""
from collections import defaultdict

from finance_ml.mb_shadow import Answer, alert_metrics, classification_metrics, personal_threshold, suggest


def evaluate_events(events, original, normalized, since):
    answers, prior_scores = [], []
    sorting, alerts = defaultdict(list), defaultdict(list)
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
        if n not in original.scores or n not in normalized.scores:
            continue  # Compare only paired F4 scores, never treat a missing score as normal.
        sa, ta = original.scores[n]
        sb, tb = normalized.scores[n]
        threshold = personal_threshold(tb, [(s, y) for when, s, y in prior_scores if when < at])
        flag = sb >= threshold
        if at > since:
            for key, decision in zip("ABC", (sa >= ta, sb >= tb, flag)):
                alerts[key].append((decision, e.feedback[1] if e.feedback else None))
        if e.feedback:
            prior_scores.append((max(at, e.feedback[0]), sb, e.feedback[1]))
    return {k: dict(F1={kind: classification_metrics(sorting[k, kind]) for kind in ("expense", "income")},
                    F4=alert_metrics(alerts[k])) for k in "ABC"}
