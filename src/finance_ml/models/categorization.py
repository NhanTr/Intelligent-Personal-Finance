"""Local, abstaining text classifier. Scores are margins, not probabilities."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_POINTER = ROOT / 'artifacts/categorization/active.json'
LABELS = {
    'expense': ('food', 'transport', 'housing', 'utilities', 'shopping', 'entertainment', 'health', 'education', 'other'),
    'income': ('salary', 'bonus', 'other'),
}


def normalize_content(text: str) -> str:
    text = unicodedata.normalize('NFD', text.lower().replace('đ', 'd'))
    text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
    text = re.sub(r'\b\w*\d{6,}\w*\b', ' ', text)
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def score_rows(pipeline, texts):
    scores = np.asarray(pipeline.decision_function(texts))
    if scores.ndim == 1:
        scores = np.column_stack((-scores, scores))
    return scores


class Categorizer:
    def __init__(self, bundle: dict):
        self.bundle = bundle
        self.version = bundle['version']

    def predict_many(self, contents: list[str], kind: str) -> list[dict]:
        head = self.bundle['heads'][kind]
        pipeline = head['pipeline']
        normalized = [normalize_content(t) for t in contents]
        if not normalized:
            return []
        scores = score_rows(pipeline, normalized)
        labels = list(pipeline.classes_)
        output = []
        for text, row in zip(normalized, scores):
            order = np.argsort(-row, kind='stable')
            label = labels[order[0]]
            margin, gap = float(row[order[0]]), float(row[order[0]] - row[order[1]])
            threshold = head['thresholds'].get(label)
            # The thresholds were checked on phrases, so one word alone is only ever a suggestion here.
            words = len(re.findall(r'[a-z]{2,}', text))
            accepted = bool(words >= 2 and label != 'other' and threshold
                            and margin >= threshold['margin'] and gap >= threshold['gap'])
            output.append({
                'category': label if accepted else 'other', 'source': 'svm',
                'needs_review': not accepted, 'model_version': self.version,
                'dataset_kind': self.bundle.get('dataset_kind', 'authored_demo'),
                'reason': 'confident' if accepted else 'insufficient_evidence',
                'custom_category_id': None,
                'candidates': [{'category': labels[i], 'score': round(float(row[i]), 6)} for i in order[:3]] if words else [],
            })
        return output

    def predict(self, content: str, kind: str) -> dict:
        return self.predict_many([content], kind)[0]


@lru_cache(maxsize=8)
def load_categorizer(pointer: str = str(DEFAULT_POINTER)) -> Categorizer | None:
    """Load only a trusted operator-owned local artifact; never a user upload."""
    try:
        path = Path(pointer)
        config = json.loads(path.read_text(encoding='utf-8'))
        bundle = joblib.load((path.parent / config['bundle']).resolve())
        if bundle['version'] != config['version']:
            return None
        for kind, expected in LABELS.items():
            head = bundle['heads'][kind]
            if set(head['pipeline'].classes_) != set(expected):
                return None
            for limit in head['thresholds'].values():
                if not np.isfinite([limit['margin'], limit['gap']]).all():
                    return None
        result = Categorizer(bundle)
        result.predict('noi dung chua ro', 'expense')
        return result
    except Exception:
        return None
