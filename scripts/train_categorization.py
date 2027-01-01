"""Train/version an authored-demo SVM; private confirmed feedback is train-only."""
from __future__ import annotations
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from finance_ml.models.categorization import LABELS, Categorizer, normalize_content, score_rows


def make_pipeline(c):
    return Pipeline([
        ('text', FeatureUnion([
            ('words', TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, max_features=20000)),
            ('chars', TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), sublinear_tf=True, max_features=30000)),
        ])),
        ('svm', LinearSVC(C=c, class_weight='balanced', random_state=42, max_iter=10000)),
    ])


def unseen_scores(model, c, train, x, y):
    """Scores for training rows from models that never saw their semantic group."""
    scores = np.zeros((len(x), len(model.classes_)))
    for fit, held in GroupKFold(5).split(x, y, [r['group_id'] for r in train]):
        part = make_pipeline(c).fit([x[i] for i in fit], [y[i] for i in fit])
        if list(part.classes_) != list(model.classes_):
            raise ValueError('A fold is missing a category')
        scores[held] = score_rows(part, [x[i] for i in held])
    return scores


def thresholds_for(classes, scores, y, groups):
    order = np.argsort(-scores, axis=1, kind='stable')
    labels, y, groups = np.asarray(classes), np.asarray(y), np.asarray(groups)
    predicted = labels[order[:, 0]]
    first = scores[np.arange(len(y)), order[:, 0]]
    gap = first - scores[np.arange(len(y)), order[:, 1]]
    steps = np.linspace(0, 1, 61)
    thresholds = {}
    for label in labels:
        if label == 'other':
            continue
        eligible = predicted == label
        if eligible.sum() < 20:
            continue
        best = None
        # Below zero no category claims the text as its own, as with wording the model never met: always ask.
        for margin in np.unique(np.maximum(0, np.quantile(first[eligible], steps))):
            for delta in np.unique(np.quantile(gap[eligible], steps)):
                mask = eligible & (first >= margin) & (gap >= delta)
                n = int(mask.sum())
                precision = float(np.mean(y[mask] == label)) if n else 0
                # Variants of one phrase are nearly the same evidence, so distinct phrases are counted too.
                if n >= 20 and precision >= .95 and len(set(groups[mask])) >= 8:
                    candidate = (n, precision, float(margin), float(delta))
                    if best is None or candidate > best:
                        best = candidate
        if best:
            thresholds[str(label)] = dict(margin=best[2], gap=best[3], validation_support=best[0], validation_precision=best[1])
    return thresholds


def evaluate(categorizer, rows, kind):
    head = categorizer.bundle['heads'][kind]
    labels = list(LABELS[kind])
    x, y = [normalize_content(r['content']) for r in rows], [r['category'] for r in rows]
    scores = score_rows(head['pipeline'], x)
    predicted = head['pipeline'].predict(x)
    output = categorizer.predict_many([r['content'] for r in rows], kind)
    accepted = [i for i, r in enumerate(output) if not r['needs_review']]
    from finance_api.wallets import DEFAULT_RULES
    baseline = []
    for text in x:
        matched = {label for label, words in DEFAULT_RULES.items() if label in labels and any(w in text for w in words)}
        baseline.append(next(iter(matched)) if len(matched) == 1 else 'other')
    top3 = np.asarray(head['pipeline'].classes_)[np.argsort(-scores, axis=1)[:, :3]]
    return {
        'rows': len(rows), 'semantic_groups': len({r['group_id'] for r in rows}),
        'macro_f1': f1_score(y, predicted, labels=labels, average='macro', zero_division=0),
        'rules_macro_f1': f1_score(y, baseline, labels=labels, average='macro', zero_division=0),
        'top3_accuracy': float(np.mean([label in candidates for label, candidates in zip(y, top3)])),
        'automatic_count': len(accepted), 'automatic_coverage': len(accepted) / len(rows),
        'automatic_precision': float(np.mean([output[i]['category'] == y[i] for i in accepted])) if accepted else None,
        'review_rate': 1 - len(accepted) / len(rows),
        'classification_report': classification_report(y, predicted, labels=labels, output_dict=True, zero_division=0),
        'labels': labels, 'confusion_matrix': confusion_matrix(y, predicted, labels=labels).tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=ROOT / 'data/classification/demo.csv')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts/categorization')
    parser.add_argument('--version', default='svm-demo-v2')
    parser.add_argument('--feedback-csv', type=Path)
    parser.add_argument('--evaluate-test', action='store_true')
    parser.add_argument('--promote', action='store_true')
    args = parser.parse_args()
    if not args.version.replace('-', '').replace('.', '').replace('_', '').isalnum():
        parser.error('Use a simple unique version name')
    dest = args.output / args.version
    if dest.exists():
        parser.error('Version already exists; preserve earlier versions')
    with args.data.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    groups, texts = {}, {}
    for r in rows:
        if r['category'] not in LABELS[r['type']] or r['split'] not in ('train','validation','test'):
            raise ValueError('Invalid corpus label or split')
        for index, key in ((groups, r['group_id']), (texts, (r['type'], normalize_content(r['content'])))):
            if key in index and index[key] != r['split']:
                raise ValueError('Group or normalized-text leakage across splits')
            index[key] = r['split']
    feedback_count = 0
    if args.feedback_csv:
        with args.feedback_csv.open(encoding='utf-8-sig', newline='') as f:
            feedback = list(csv.DictReader(f))
        for i, r in enumerate(feedback):
            if r.get('label_source') != 'user_confirmed' or r['category'] not in LABELS[r['type']]:
                raise ValueError('Only confirmed, compatible labels can be used')
            if texts.get((r['type'], normalize_content(r['content']))) in ('validation','test'):
                raise ValueError('Feedback overlaps held-out text')
            rows.append(dict(r, split='train', group_id=f'private-feedback-{i}'))
            feedback_count += 1
    bundle = {'version': args.version, 'dataset_kind': 'authored_demo', 'heads': {}}
    report = {'version': args.version, 'dataset_kind': 'authored_demo', 'feedback_rows': feedback_count,
              'limitations': 'Authored synthetic text, six correlated variants per semantic seed. No independently human-labelled bank holdout. Scores are not probabilities.', 'selection': {}, 'validation': {}}
    for kind in LABELS:
        parts = {s: [r for r in rows if r['type'] == kind and r['split'] == s] for s in ('train','validation','test')}
        train, val = parts['train'], parts['validation']
        x, y = [normalize_content(r['content']) for r in train], [r['category'] for r in train]
        vx, vy = [normalize_content(r['content']) for r in val], [r['category'] for r in val]
        choices = []
        for c in (.1, 1., 10.):
            model = make_pipeline(c).fit(x, y)
            score = f1_score(vy, model.predict(vx), labels=LABELS[kind], average='macro', zero_division=0)
            choices.append((score, -c, model))
        score, negative_c, model = max(choices, key=lambda entry: entry[:2])
        scores = np.vstack([unseen_scores(model, -negative_c, train, x, y), score_rows(model, vx)])
        limits = thresholds_for(model.classes_, scores, y + vy, [r['group_id'] for r in train + val])
        bundle['heads'][kind] = {'pipeline': model, 'thresholds': limits}
        report['selection'][kind] = {'C': -negative_c, 'macro_f1': score, 'thresholds': limits}
    classifier = Categorizer(bundle)
    for kind in LABELS:
        report['validation'][kind] = evaluate(classifier, [r for r in rows if r['type']==kind and r['split']=='validation'], kind)
    promote = args.promote
    pointer = args.output / 'active.json'
    if promote and pointer.exists():
        prior = json.loads(pointer.read_text(encoding='utf-8'))
        old = Categorizer(joblib.load(args.output / prior['bundle']))
        promote = all(report['validation'][kind]['macro_f1'] >= evaluate(old, [r for r in rows if r['type']==kind and r['split']=='validation'], kind)['macro_f1'] for kind in LABELS)
    if args.evaluate_test:
        report['test'] = {kind: evaluate(classifier, [r for r in rows if r['type']==kind and r['split']=='test'], kind) for kind in LABELS}
    dest.mkdir(parents=True)
    joblib.dump(bundle, dest / 'model.joblib', compress=3)
    report['promoted'] = promote
    (dest / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if promote:
        temporary = pointer.with_suffix('.tmp')
        temporary.write_text(json.dumps({'version': args.version, 'bundle': f'{args.version}/model.joblib'}), encoding='utf-8')
        temporary.replace(pointer)
    print(json.dumps({'version': args.version, 'promoted': promote, 'validation': {k: {m:v for m,v in r.items() if m in ('macro_f1','automatic_coverage','automatic_precision')} for k,r in report['validation'].items()}}, indent=2))


if __name__ == '__main__':
    main()
