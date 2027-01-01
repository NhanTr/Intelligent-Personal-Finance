"""Measure category spikes on deterministic synthetic trials, separate from bank history."""
from datetime import date
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from finance_api.spending_drivers import analyse


def evaluate():
    rng = Random(210)
    tp = fp = fn = top = cause = positives = 0
    categories = ("food", "shopping", "transport")
    for trial in range(300):
        target = rng.choice(categories)
        injection = ("control", "frequency", "amount")[trial % 3]
        rows = []
        for category in categories:
            price = rng.randint(40, 130) * 1000
            for month in range(1, 8):
                count = rng.randint(8, 12)
                unit = price
                if category == target and month == 7:
                    if injection == "frequency":
                        count += rng.randint(5, 16)
                    if injection == "amount":
                        unit += price * rng.randint(50, 160) // 100
                for _ in range(count):
                    rows.append(dict(transaction_id=str(len(rows)), timestamp=f"2026-{month:02d}-01",
                                     category=category, amount_vnd=unit * rng.randint(80, 120) // 100,
                                     note=None, provider_content=None, needs_review=False))
        report = analyse(date(2026, 7, 21), date(2026, 1, 1), rows, "trial")
        for item in report.drivers:
            actual = injection != "control" and item.category == target
            detected = item.anomaly.level == "unusual"
            tp += int(actual and detected)
            fp += int(not actual and detected)
            fn += int(actual and not detected)
            if actual:
                positives += 1
                top += int(report.drivers[0].category == target)
                cause += int(item.delta_vnd > 0 and (item.frequency_vnd > item.average_effect_vnd
                             if injection == "frequency" else item.frequency_vnd < item.average_effect_vnd))
    return dict(tp=tp, fp=fp, fn=fn, precision=tp/max(1,tp+fp), recall=tp/positives,
                f1=2*tp/(2*tp+fp+fn), top_category=top/positives, main_cause=cause/positives)


if __name__ == "__main__":
    print(evaluate())
