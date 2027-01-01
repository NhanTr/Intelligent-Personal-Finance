"""Owner-isolated categorization decisions and explicit human feedback."""
import csv
import hashlib
import io
import json
import logging
import re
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
    custom_category_id: str | None = None
    custom_category_name: str | None = None


class ClassificationResult(StrictModel):
    category: CategoryCode
    source: Literal['rule', 'memory', 'svm', 'default']
    needs_review: bool
    model_version: str | None = None
    dataset_kind: str | None = None
    reason: str
    custom_category_id: str | None = None
    custom_category_name: str | None = None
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

    Returns (exact, choices, refused), newest choice first; `refused` holds the personal categories that
    were filed for the same key and that the owner then replaced. The last three answers for the same key must agree
    before one is reused, so a changed mind wins after three transactions, not immediately. Text that
    does not say what it is for ("chuyen tien") has no key: it only gets the usual answers as suggestions.
    Something the owner typed is never filed as their own moved money because a bank line once was.
    """
    rows = conn.execute('''SELECT COALESCE(CASE WHEN d.source='sepay' THEN d.provider_content ELSE t.note END,'') AS content,
        COALESCE(d.source,'') AS source,f.category,c.custom_category_id,
        json_extract(p.result_json,'$.custom_category_id') AS filed FROM classification_feedback f
        LEFT JOIN classification_predictions p USING(user_id,transaction_id)
        JOIN transactions t USING(user_id,transaction_id) LEFT JOIN transaction_details d USING(user_id,transaction_id)
        LEFT JOIN transaction_categories c USING(user_id,transaction_id)
        LEFT JOIN custom_categories m ON m.user_id=f.user_id AND m.category_id=c.custom_category_id
        WHERE f.user_id=? AND f.type=? AND f.transaction_id IS NOT ? AND t.category=f.category AND t.type=f.type
        AND d.transfer_id IS NULL AND COALESCE(m.archived,0)=0 ORDER BY f.confirmed_at DESC,f.transaction_id''',
        (owner,kind,exclude)).fetchall()
    exact, near, usual, refused, tokens = [], [], Counter(), set(), set((meaning.party if meaning.shop else meaning.words).split())
    for row in rows:
        past = understand(row['content'], kind, names or () if row['source']=='sepay' else None)
        choice = (row['category'],row['custom_category_id'])
        if names is None and choice[0] == 'transfer':
            continue
        if meaning.key and past.key == meaning.key:
            exact.append(choice)
            if row['filed'] and row['filed'] != choice[1]:
                refused.add(row['filed'])
            continue
        other = set((past.party if past.shop else past.words).split())
        if len(tokens & other) >= 2 and len(tokens & other) / len(tokens | other) >= .6:
            near.append(choice)
        if not past.model_text and past.form not in OWN_MONEY + BANK_ITEMS and choice[0] != 'transfer':
            usual[choice] += 1
    if exact:
        return True, exact[:3], refused
    return False, near[:3] or ([choice for choice, _ in usual.most_common(3)] if not meaning.model_text else []), refused


# Words that say money moved but not what for. A category named only with these proves nothing.
VAGUE = frozenset('tien khoan chi thu mua tra chuyen gui nhan phi cho cac va khac hang ngay thang'.split())


def label_words(text):
    words = normalize_content(re.sub(r'\b(?:chuyen tien|chuyen khoan|ck|thanh toan)\b', ' ', normalize_content(text)))
    return [w for w in re.sub(r'\b(?:cafe|coffee)\b', 'ca phe', words).split() if not any(c.isdigit() for c in w)]


def own_labels(conn, owner, text, kind):
    """The owner's own categories that the text names: (certain, named, similar).

    The shared model only knows the built-in groups, so a category added later is matched by its name.
    Certain: a name of two words or more stands in the text as a whole, or the text is nothing but the name.
    """
    said = label_words(text)
    if not said:
        return [], [], []
    line, named, similar = f" {' '.join(said)} ", [], []
    for row in conn.execute('''SELECT category_id,name,category FROM custom_categories
            WHERE user_id=? AND type=? AND archived=0 ORDER BY name,category_id''', (owner,kind)):
        words = label_words(row['name'])
        telling = [w for w in words if w not in VAGUE]
        if not telling:
            continue
        label = (row['category'],row['category_id'])
        if f" {' '.join(words)} " in line:
            named.append((words,label))
            continue
        shared = [w for w in telling if w in said and len(w) >= 3]
        if 2*len(shared) >= len(telling) or all(w in said for w in telling):
            similar.append(label)
    # "Trả nợ ngân hàng" says more than "Trả nợ" when both stand in the text.
    named = [(words,label) for words,label in named
             if not any(len(other) > len(words) and f" {' '.join(words)} " in f" {' '.join(other)} " for other,_ in named)]
    certain = [label for words,label in named if len(words) >= 2 or words == said]
    return certain, [label for _,label in named], similar


def choices_first(choices, candidates=()):
    """Suggestions without repeats, the owner's own (category, custom id) pairs before the model's."""
    rows = {(category,custom_id): dict(category=category,score=0.0,custom_category_id=custom_id) for category,custom_id in choices}
    for c in candidates:
        rows.setdefault((c['category'],c.get('custom_category_id')), c)
    return list(rows.values())[:3]


def decide(conn, owner, content, kind, model_result=None, exclude=None, names=None):
    """`names` marks a bank line and carries the account owner's names; see `understand`."""
    result = _decide(conn, owner, content, kind, model_result, exclude, names)
    labels = {row['category_id']: row['name'] for row in conn.execute(
        'SELECT category_id,name FROM custom_categories WHERE user_id=?', (owner,))}
    return result | dict(custom_category_name=labels.get(result['custom_category_id']), candidates=[
        c | dict(custom_category_name=labels.get(c.get('custom_category_id'))) for c in result['candidates']])


def _decide(conn, owner, content, kind, model_result, exclude, names):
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
    exact, choices, refused = recall(conn, owner, meaning, kind, exclude, names)
    certain, named, similar = own_labels(conn, owner, content if names is None else meaning.model_text, kind)
    same = len(set(choices)) == 1
    # A category added later says more than its group or "other" chosen earlier, unless the owner already undid it.
    sharper = (exact and same and choices[0][1] is None and len(certain) == 1
               and certain[0][1] not in refused and choices[0][0] in ('other',certain[0][0]))
    if exact and not sharper:
        category, custom_id = choices[0] if same else ('other', None)
        return dict(category=category, custom_category_id=custom_id, source='memory' if same else 'default',
                    needs_review=not same, model_version=None, dataset_kind=None,
                    reason=('past_choice_party' if meaning.party else 'past_choice') if same else 'different_past_choices',
                    candidates=[] if same else choices_first(choices))
    if meaning.form in OWN_MONEY + BANK_ITEMS:
        # Topping up a wallet or taking out cash moves the owner's money; it is not spending yet.
        return dict(category='transfer' if meaning.form in OWN_MONEY else 'other', custom_category_id=None, source='rule',
                    needs_review=False, model_version=None, dataset_kind=None, reason=meaning.form, candidates=[])
    if certain:
        one = len(certain) == 1
        return dict(category=certain[0][0] if one else 'other', custom_category_id=certain[0][1] if one else None,
                    source='rule' if one else 'default', needs_review=not one, model_version=None, dataset_kind=None,
                    reason='category_name' if one else 'several_category_names', candidates=[] if one else choices_first(certain))
    result = general(conn, owner, content if names is None else meaning.model_text, kind, model_result, rules)
    if not result['needs_review']:
        # The model and a one-word name ("Xăng") agree on the group: file it under the more precise one.
        inside = [label for label in named if label[0] == result['category']]
        if result['source'] == 'svm' and len(inside) == 1:
            return result | dict(custom_category_id=inside[0][1], source='rule', reason='category_name', candidates=[])
        if result['source'] == 'svm':
            return result | dict(candidates=choices_first([(result['category'],None),*named,*similar], result['candidates']))
        return result
    if meaning.own:
        # The same name is a hint, not proof, that both accounts belong to the owner.
        return result | dict(reason='own_name', candidates=[dict(category='transfer', score=0.0)])
    if not meaning.model_text:
        return result | dict(reason='unclear_purpose', candidates=choices_first(choices))
    mine = [*choices,*named,*similar]
    if mine:
        result = result | dict(reason='similar_past_choice' if choices else 'similar_category_name',
                               candidates=choices_first(mine, result['candidates']))
    return result


def general(conn, owner, content, kind, model_result, rules):
    from .wallets import DEFAULT_RULES, classify_with_custom, normalize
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
    words = re.findall(r'\b[a-z]{2,}\b', normalize_content(content))
    if model_result['needs_review'] and len(words) == 1 and model_result['candidates']:
        # One word ("luong", "cafe") is too little for the model alone; a built-in keyword has to agree.
        first = str(model_result['candidates'][0]['category'])
        if words[0] in DEFAULT_RULES.get(first, ()):
            return model_result | dict(category=first, needs_review=False, reason='confident')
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


def settle_pending(db, owner):
    """File transactions still waiting for an answer that became certain: a new category, rule or choice.

    Only rows nobody has answered are touched. It never fails the request that made the answer certain.
    """
    from .wallets import audit
    try:
        with db.connect() as conn:
            rows = conn.execute('''SELECT t.transaction_id,t.type,d.source,
                COALESCE(CASE WHEN d.source='sepay' THEN d.provider_content ELSE t.note END,'') AS content
                FROM transactions t JOIN transaction_details d USING(user_id,transaction_id)
                WHERE t.user_id=? AND d.needs_review=1 AND d.transfer_id IS NULL
                ORDER BY t.timestamp DESC LIMIT 300''', (owner,)).fetchall()
            if not rows:
                return 0
            names, ready = owner_names(conn, owner), []
            for row in rows:
                bank = names if row['source']=='sepay' else None
                text = row['content'] if bank is None else understand(row['content'],row['type'],bank).model_text
                result = decide(conn,owner,row['content'],row['type'],predict(db,text,row['type']),row['transaction_id'],bank)
                if not result['needs_review']:
                    ready.append((row,result))
        if not ready:
            return 0
        with db.connect() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            done = 0
            for row, result in ready:
                key, custom_id = (owner,row['transaction_id']), result['custom_category_id']
                if custom_id and not conn.execute('SELECT 1 FROM custom_categories WHERE user_id=? AND category_id=? AND archived=0',(owner,custom_id)).fetchone():
                    continue
                # The owner may have answered since the rows were read.
                if not conn.execute('''UPDATE transaction_details SET classification_source=?,needs_review=0
                        WHERE user_id=? AND transaction_id=? AND needs_review=1''', (result['source'],*key)).rowcount:
                    continue
                before = conn.execute('SELECT category FROM transactions WHERE user_id=? AND transaction_id=?', key).fetchone()[0]
                conn.execute('UPDATE transactions SET category=?,is_internal_transfer=? WHERE user_id=? AND transaction_id=?',
                             (result['category'],int(result['category']=='transfer'),*key))
                conn.execute('DELETE FROM transaction_categories WHERE user_id=? AND transaction_id=?', key)
                if custom_id:
                    conn.execute('INSERT INTO transaction_categories VALUES (?,?,?)', (*key,custom_id))
                if before != result['category']:
                    conn.execute('DELETE FROM anomaly_feedback WHERE user_id=? AND transaction_id=?', key)
                save_prediction(conn,owner,row['transaction_id'],row['content'],row['type'],result)
                audit(conn,owner,row['transaction_id'],{'category':before,'needs_review':True},
                      {'category':result['category'],'custom_category_id':custom_id,'classification_source':result['source'],'needs_review':False})
                done += 1
            return done
    except Exception:
        logging.getLogger(__name__).exception('Could not file waiting transactions')
        return 0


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
