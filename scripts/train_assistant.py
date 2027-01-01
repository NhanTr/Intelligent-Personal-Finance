"""Hỏi Sổ Mây (F6): pick how sure the model must be, then check it once on sentences it never saw.

    python scripts/train_assistant.py train
    python scripts/train_assistant.py test
    python scripts/train_assistant.py score CAU.csv     # sentences written by other people

`train` uses only the "mau" rows of data/assistant/cau-mau.csv. The model itself is fitted from that
file when the app starts, so what is published is the sentence file, its hash and one number.

Conditions, written before the test file was scored:
1. When the app acts without asking, it is right at least 95% of the time.
2. It acts without asking on at least 60% of the sentences; always asking would pass the first rule too.
3. When it asks, the right meaning is among the three choices at least 90% of the time.

Version 1.0.0 passed, but it refused unknown ways of speaking as "outside my subject". Version 1.1.0
never refuses on its own, so it acts less often. No sentence, weight or condition was changed because
of the test result; `test_report_v1.0.0.json` keeps the first reading of the same test file.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from finance_ml.models import assistant as model  # noqa: E402

VERSION = "assistant-v1.1.0"
OUT = ROOT / "artifacts/assistant"
TEST = ROOT / "data/assistant/cau-kiem-tra.csv"
AIM = 0.97  # Stricter than the 95% gate, because cross-validation looks a little better than new people.
GATE = {"right_when_acting": 0.95, "acts": 0.60, "right_in_three_when_asking": 0.90}
FOLDS, ROUNDS = 10, 3


def measure(chances: np.ndarray, names: list[str], truth: list[str], sure_at: float) -> dict:
    order, right = np.argsort(-chances, axis=1), np.array(truth)
    names = np.array(names)
    first = names[order[:, 0]] == right
    sure = (chances.max(1) >= sure_at) & (names[order[:, 0]] != model.OUTSIDE)
    three = (names[order[:, :3]] == right[:, None]).any(1)
    return {"sentences": len(right), "right": round(float(first.mean()), 4), "acts": round(float(sure.mean()), 4),
            "right_when_acting": round(float(first[sure].mean()), 4) if sure.any() else None,
            "wrong_when_acting": int((sure & ~first).sum()),
            "right_in_three_when_asking": round(float(three[~sure].mean()), 4) if (~sure).any() else None}


def cross_validate(pairs: list[tuple[str, str]]) -> tuple[np.ndarray, list[str], list[str]]:
    texts, truth = np.array([t for t, _ in pairs], object), np.array([m for _, m in pairs])
    rng, chances, answers, names = np.random.default_rng(20270101), [], [], []
    for _ in range(ROUNDS):
        fold = np.empty(len(truth), int)
        for meaning in model.MEANINGS:
            rows = np.flatnonzero(truth == meaning)
            rng.shuffle(rows)
            fold[rows] = np.arange(len(rows)) % FOLDS
        for k in range(FOLDS):
            fitted = model.SentenceModel(list(texts[fold != k]), list(truth[fold != k]))
            chances.append(fitted.chances(list(texts[fold == k])))
            answers += list(truth[fold == k])
            names = fitted.meanings
    return np.vstack(chances), names, answers


def pick_sure_at(chances: np.ndarray, names: list[str], truth: list[str]) -> float:
    """The lowest limit from which acting is right often enough, at it and at every stricter limit."""
    limits = np.arange(0.30, 0.96, 0.01)
    good = [(measure(chances, names, truth, limit)["right_when_acting"] or 1) >= AIM for limit in limits]
    return round(float(next(limit for i, limit in enumerate(limits) if all(good[i:]))), 2)


def train() -> None:
    rows = model.read_sentences()
    pairs = [(model.mask(r["cau"]), r["loai"]) for r in rows if r["dung_de"] == "mau"]
    chances, names, truth = cross_validate(pairs)
    sure_at = pick_sure_at(chances, names, truth)
    weight, model.IDEA_WEIGHT = model.IDEA_WEIGHT, 0.0
    plain_words = measure(*cross_validate(pairs), sure_at)
    model.IDEA_WEIGHT = weight
    built = model.build(VERSION, sure_at, rows)
    report = {"version": VERSION, "sure_at": sure_at, "train_sentences": len(pairs),
              "cross_validation": measure(chances, names, truth, sure_at),
              "without_idea_features": plain_words,
              "comparison_sentences": measure(built.shared.chances([t for t, _ in built.check]), built.shared.meanings,
                                              [m for _, m in built.check], sure_at)}
    OUT.mkdir(parents=True, exist_ok=True)
    write(OUT / "training_report.json", report)
    write(OUT / "active.json", {"version": VERSION, "sure_at": sure_at, "sentences_sha256": model.file_hash(model.SENTENCES)})


def score(path: Path) -> dict:
    model.load_assistant.cache_clear()
    loaded = model.load_assistant()
    if loaded is None:
        raise SystemExit("Run `train` first: the published model does not match the sentence file.")
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = [r for r in csv.DictReader(source) if r["cau"].strip()]
    unknown = {r["loai"] for r in rows} - set(model.MEANINGS)
    if unknown:
        raise SystemExit(f"Unknown meanings: {sorted(unknown)}")
    texts = [model.mask(r["cau"]) for r in rows]
    repeated = {t for t, _ in loaded.train + loaded.check} & set(texts)
    chances, names, truth = loaded.shared.chances(texts), loaded.shared.meanings, [r["loai"] for r in rows]
    result = measure(chances, names, truth, loaded.sure_at)
    top = chances.argmax(1)
    return {"version": loaded.version, "file": path.name, "sentences_sha256": model.file_hash(path),
            "also_in_training": len(repeated), **result,
            "gate": {name: result[name] is None or result[name] >= limit for name, limit in GATE.items()},
            "mistakes": [{"cau": r["cau"], "loai": r["loai"], "hieu_la": names[i], "chac": round(float(c[i]), 2),
                          "tu_lam": bool(c[i] >= loaded.sure_at and names[i] != model.OUTSIDE)} for r, i, c in zip(rows, top, chances) if names[i] != r["loai"]]}


def write(path: Path, data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)


def main() -> None:
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "train":
        train()
    elif action == "test":
        target = OUT / "test_report.json"
        if target.exists():
            raise SystemExit("The test sentences were already used. Write new ones instead of tuning on these.")
        write(target, score(TEST))
    elif action == "score" and len(sys.argv) > 2:
        print(json.dumps(score(Path(sys.argv[2])), ensure_ascii=False, indent=2))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
