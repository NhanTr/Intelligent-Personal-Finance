"""Owner-isolated categorization decisions and explicit human feedback."""
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, Response
from pydantic import Field

from finance_ml.models.categorization import normalize_content
from finance_ml.bank_text import BANK_ITEMS, OWN_MONEY, read_bank_text, read_note, sender_name
from .models import StrictModel, CategoryCode, TransactionId, ErrorResponse
from .sepay_client import BankingError


class ClassificationPreview(StrictModel):
    type: Literal['income', 'expense']
    content: str = Field(max_length=2000)


class Candidate(StrictModel):
    category: CategoryCode
    score: float


class ClassificationResult(StrictModel):
    category: CategoryCode
    source: Literal['rule', 'memory', 'svm', 'default']
    needs_review: bool
    model_version: str | None = None
    dataset_kind: str | None = None
    reason: str
    custom_category_id: str | None = None
    candidates: list[Candidate] = Field(default_factory=list, max_length=3)
    fingerprint: str | None = None


def predict(db, content, kind):
    try:
        return db.classifier.predict(content, kind) if db.classifier else None
    except Exception:
        # A text model failure must never prevent bookkeeping or bank sync.
        return None


def owner_names(conn, owner):
    """Names on the owner's bank accounts, and the name their own outgoing transfers keep carrying."""
    names = {row[0] for row in conn.execute('SELECT a.name FROM bank_accounts a JOIN sepay_connections USING(connection_id) WHERE user_id=?', (owner,))}
    sent = Counter(sender_name(row[0] or '') for row in conn.execute('''SELECT d.provider_content FROM transaction_details d
        JOIN transactions t USING(user_id,transaction_id) WHERE t.user_id=? AND d.source='sepay' AND t.type='expense'
        ORDER BY t.timestamp DESC LIMIT 200''', (owner,)))
    return tuple(sorted(names | {name for name, times in sent.items() if name and times >= 3}))


def understand(content, kind, names=None):
    """Bank lines are read by their fixed wording; `names` is None for something the owner typed."""
    return read_note(content) if names is None else read_bank_text(content, kind, names)


def recall(conn, owner, meaning, kind, exclude=None, names=None):
    """What the owner chose for the same payee or wording before, or for the closest thing to it.

    Returns (exact, choices), newest choice first. The last three answers for the same key must agree
    before one is reused, so a changed mind wins after three transactions, not immediately. Text that
    does not say what it is for ("chuyen tien") has no key: it only gets the usual answers as suggestions.
    Something the owner typed is never filed as their own moved money because a bank line once was.
    """
    rows = conn.execute('''SELECT COALESCE(CASE WHEN d.source='sepay' THEN d.provider_content ELSE t.note END,'') AS content,
        COALESCE(d.source,'') AS source,f.category,c.custom_category_id FROM classification_feedback f
        JOIN transactions t USING(user_id,transaction_id) LEFT JOIN transaction_details d USING(user_id,transaction_id)
        LEFT JOIN transaction_categories c USING(user_id,transaction_id)
        LEFT JOIN custom_categories m ON m.user_id=f.user_id AND m.category_id=c.custom_category_id
        WHERE f.user_id=? AND f.type=? AND f.transaction_id IS NOT ? AND t.category=f.category AND t.type=f.type
        AND d.transfer_id IS NULL AND COALESCE(m.archived,0)=0 ORDER BY f.confirmed_at DESC,f.transaction_id''',
        (owner,kind,exclude)).fetchall()
    exact, near, usual, tokens = [], [], Counter(), set((meaning.party if meaning.shop else meaning.words).split())
    for row in rows:
        past = understand(row['content'], kind, names or () if row['source']=='sepay' else None)
        choice = (row['category'],row['custom_category_id'])
        if names is None and choice[0] == 'transfer':
            continue
        if meaning.key and past.key == meaning.key:
            exact.append(choice)
            continue
        other = set((past.party if past.shop else past.words).split())
        if len(tokens & other) >= 2 and len(tokens & other) / len(tokens | other) >= .6:
            near.append(choice)
        if not past.model_text and past.form not in OWN_MONEY + BANK_ITEMS and choice[0] != 'transfer':
            usual[choice] += 1
    if exact:
        return True, exact[:3]
    return False, near[:3] or ([choice for choice, _ in usual.most_common(3)] if not meaning.model_text else [])


def decide(conn, owner, content, kind, model_result=None, exclude=None, names=None):
    """`names` marks a bank line and carries the account owner's names; see `understand`."""
    from .wallets import normalize
    rules = conn.execute('''SELECT r.category,r.custom_category_id,r.keyword FROM category_rules r
        LEFT JOIN custom_categories c ON c.user_id=r.user_id AND c.category_id=r.custom_category_id
        WHERE r.user_id=? AND (r.type IS NULL OR r.type=?)
        AND (r.custom_category_id IS NULL OR (c.archived=0 AND c.type=?))''', (owner,kind,kind)).fetchall()
    text = normalize(content)
    # An explicit rule always wins; after that, the owner's own past answers; the shared model comes last.
    if any(r['keyword'] in text for r in rules):
        return general(conn, owner, content, kind, model_result, rules)
    meaning = understand(content, kind, names)
    exact, choices = recall(conn, owner, meaning, kind, exclude, names)
    if exact:
        same = len(set(choices)) == 1
        category, custom_id = choices[0] if same else ('other', None)
        return dict(category=category, custom_category_id=custom_id, source='memory' if same else 'default',
                    needs_review=not same, model_version=None, dataset_kind=None,
                    reason=('past_choice_party' if meaning.party else 'past_choice') if same else 'different_past_choices',
                    candidates=[] if same else [dict(category=c, score=0.0) for c in dict.fromkeys(c for c, _ in choices)])
    if meaning.form in OWN_MONEY + BANK_ITEMS:
        # Topping up a wallet or taking out cash moves the owner's money; it is not spending yet.
        return dict(category='transfer' if meaning.form in OWN_MONEY else 'other', custom_category_id=None, source='rule',
                    needs_review=False, model_version=None, dataset_kind=None, reason=meaning.form, candidates=[])
    result = general(conn, owner, content if names is None else meaning.model_text, kind, model_result, rules)
    if result['needs_review'] and meaning.own:
        # The same name is a hint, not proof, that both accounts belong to the owner.
        return result | dict(reason='own_name', candidates=[dict(category='transfer', score=0.0)])
    if result['needs_review'] and not meaning.model_text:
        return result | dict(reason='unclear_purpose', candidates=[dict(category=c, score=0.0) for c in dict.fromkeys(c for c, _ in choices)])
    if choices and result['needs_review']:
        first = list(dict.fromkeys(c for c, _ in choices))
        rest = [c for c in result['candidates'] if c['category'] not in first]
        result = result | dict(reason='similar_past_choice',
                               candidates=([dict(category=c, score=0.0) for c in first] + rest)[:3])
    return result


def general(conn, owner, content, kind, model_result, rules):
    from .wallets import classify_with_custom, normalize
    if model_result is None:
        category, source, review, custom_id = classify_with_custom(conn, owner, content, kind)
        return dict(category=category, source=source, needs_review=review, custom_category_id=custom_id,
                    model_version=None, dataset_kind=None, reason='rules_fallback', candidates=[])
    text = normalize(content)
    matches = {(r['category'], r['custom_category_id']) for r in rules if r['keyword'] in text}
    if matches:
        category, custom_id = next(iter(matches)) if len(matches)==1 else ('other', None)
        return dict(category=category, custom_category_id=custom_id, source='rule' if len(matches)==1 else 'default',
                    needs_review=len(matches)!=1, model_version=None, dataset_kind=None, candidates=[],
                    reason='personal_rule' if len(matches)==1 else 'conflicting_rules')
    return model_result


def fingerprint(row):
    keys = ('type','category','note','provider_content','custom_category_id','is_internal_transfer','transfer_id')
    values = dict(row)
    return hashlib.sha256(json.dumps([values.get(k) for k in keys], ensure_ascii=False).encode()).hexdigest()


def save_prediction(conn, owner, tid, content, kind, result):
    conn.execute('''INSERT INTO classification_predictions(user_id,transaction_id,input_text,type,result_json)
        VALUES (?,?,?,?,?) ON CONFLICT(user_id,transaction_id) DO UPDATE SET
        input_text=excluded.input_text,type=excluded.type,result_json=excluded.result_json''',
        (owner,tid,normalize_content(content),kind,json.dumps(result,ensure_ascii=False)))


def save_confirmation(conn, owner, tid, row):
    values = dict(row)
    content = values.get('provider_content') if values.get('source')=='sepay' else values.get('note')
    content = normalize_content(content or '')
    # One side of a transfer is an answer worth remembering; a linked pair is settled by the link itself.
    if not content or values['is_internal_transfer'] and (values.get('source')!='sepay' or values.get('transfer_id')):
        conn.execute('DELETE FROM classification_feedback WHERE user_id=? AND transaction_id=?',(owner,tid))
        return
    pred = conn.execute('SELECT * FROM classification_predictions WHERE user_id=? AND transaction_id=?',(owner,tid)).fetchone()
    version = json.loads(pred['result_json']).get('model_version') if pred and pred['input_text']==content and pred['type']==values['type'] else None
    conn.execute('''INSERT INTO classification_feedback(user_id,transaction_id,content,type,category,model_version,confirmed_at)
        VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,transaction_id) DO UPDATE SET content=excluded.content,
        type=excluded.type,category=excluded.category,model_version=excluded.model_version,confirmed_at=excluded.confirmed_at''',
        (owner,tid,content,values['type'],values['category'],version,datetime.now(timezone.utc).isoformat()))


def register_classification(app, current_user, bearer):
    dependencies = [Depends(bearer)]
    errors = {status: {"model": ErrorResponse} for status in (401, 403, 422)}

    @app.post('/classification/preview', response_model=ClassificationResult, dependencies=dependencies, responses=errors, tags=['Classification'])
    def preview(payload: ClassificationPreview, response: Response, owner=Depends(current_user)):
        response.headers['Cache-Control']='no-store'
        result = predict(app.state.db, payload.content, payload.type)
        with app.state.db.connect() as conn:
            return decide(conn,owner.user_id,payload.content,payload.type,result)

    @app.get('/transactions/{transaction_id}/classification', response_model=ClassificationResult, dependencies=dependencies, responses={**errors, 404: {'model': ErrorResponse}, 409: {'model': ErrorResponse}}, tags=['Classification'])
    def transaction_prediction(transaction_id: TransactionId, response: Response, owner=Depends(current_user)):
        from .repository import OwnedTransactions
        row = OwnedTransactions(app.state.db,owner).get(transaction_id)
        if row is None:
            raise BankingError(404,'NOT_FOUND','Không tìm thấy giao dịch.')
        if row['transfer_id'] or row['is_internal_transfer'] and row['source']!='sepay':
            raise BankingError(409,'LINKED_TRANSFER','Hủy liên kết chuyển nội bộ trước khi sửa phân loại.')
        content = row['provider_content'] if row['source']=='sepay' else row['note']
        content = content or ''
        response.headers['Cache-Control']='no-store'
        with app.state.db.connect() as conn:
            names = owner_names(conn,owner.user_id) if row['source']=='sepay' else None
            text = content if names is None else understand(content,row['type'],names).model_text
            result = predict(app.state.db,text,row['type'])
            return decide(conn,owner.user_id,content,row['type'],result,transaction_id,names) | {'fingerprint':fingerprint(row)}

    @app.get('/classification/feedback/export', response_class=Response, dependencies=dependencies, responses={**errors, 200: {'content': {'text/csv': {'schema': {'type': 'string'}}}}}, tags=['Classification'])
    def export(owner=Depends(current_user)):
        with app.state.db.connect() as conn:
            rows = conn.execute('''SELECT f.* FROM classification_feedback f JOIN transactions t
                USING(user_id,transaction_id) LEFT JOIN transaction_details d USING(user_id,transaction_id)
                WHERE f.user_id=? AND t.is_internal_transfer=0 AND t.category=f.category AND t.type=f.type
                AND normalize_text(CASE WHEN d.source='sepay' THEN d.provider_content ELSE t.note END) IS NOT NULL''',(owner.user_id,)).fetchall()
            valid = []
            for row in rows:
                current = conn.execute('''SELECT t.note,d.provider_content,d.source FROM transactions t
                    LEFT JOIN transaction_details d USING(user_id,transaction_id) WHERE t.user_id=? AND t.transaction_id=?''',
                    (owner.user_id,row['transaction_id'])).fetchone()
                text = current['provider_content'] if current['source']=='sepay' else current['note']
                if normalize_content(text or '')==row['content']:
                    valid.append(row)
        output=io.StringIO(newline='')
        writer=csv.DictWriter(output,fieldnames=['content','type','category','model_version','label_source'])
        writer.writeheader()
        for row in valid:
            writer.writerow({k:row[k] for k in ('content','type','category','model_version')} | {'label_source':'user_confirmed'})
        return Response(output.getvalue(),media_type='text/csv',headers={'Cache-Control':'no-store','Content-Disposition':'attachment; filename="classification-feedback.csv"'})
