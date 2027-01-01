"""Real trained model and HTTP integration; never contacts a bank."""
import csv
import json
import sqlite3
from pathlib import Path

import pytest
from test_sepay import env, setup, tx
from finance_ml.models.categorization import load_categorizer, normalize_content, LABELS

ROOT = Path(__file__).resolve().parents[1]


def preview(env, content='khám bệnh tại phòng khám', kind='expense'):
    r=env[5].post('/classification/preview',headers=env[6],json={'content':content,'type':kind})
    assert r.status_code==200,r.text
    assert r.headers['cache-control']=='no-store'
    return r.json()


def create_auto(env, tid='auto', note='khám bệnh tại phòng khám', **changes):
    body={'transaction_id':tid,'timestamp':'2026-12-01T10:00:00+07:00','type':'expense',
          'amount_vnd':100000,'is_internal_transfer':False,'classification_mode':'auto','note':note} | changes
    r=env[5].post('/transactions',headers=env[6],json=body)
    assert r.status_code==201,r.text
    return r.json()


def test_corpus_groups_normalization_and_direction():
    with (ROOT/'data/classification/demo.csv').open(encoding='utf-8',newline='') as f: rows=list(csv.DictReader(f))
    assert len(rows)==2220
    groups={}
    for r in rows:
        key=(r['type'],normalize_content(r['content']))
        assert key not in groups or groups[key]==r['split']
        groups[key]=r['split']
    model=load_categorizer()
    assert model is not None
    for kind in LABELS:
        for text in ['','123456789','Nguyen Van A chuyen tien','khám bệnh tại phòng khám','nhận lương tháng này']:
            result=model.predict(text,kind)
            assert result['category'] in LABELS[kind]
            assert all(c['category'] in LABELS[kind] for c in result['candidates'])
        assert model.predict('',kind)['needs_review']
    for head in model.bundle['heads'].values():
        assert all(t['validation_support']>=20 and t['validation_precision']>=.95 for t in head['thresholds'].values())


def test_auto_manual_filter_and_feedback(env):
    result=preview(env)
    assert result['category']=='health' and not result['needs_review']
    row=create_auto(env)
    assert row['classification_source']=='svm' and row['classification_model_version']=='svm-demo-v2'
    assert env[5].get('/transactions',headers=env[6],params={'review_state':'automatic'}).json()['total']==1
    export=lambda:env[5].get('/classification/feedback/export',headers=env[6]).text
    assert len(export().splitlines())==1  # predictions are not ground truth
    suggestion=env[5].get('/transactions/auto/classification',headers=env[6]).json()
    patch={'category':'health','classification_fingerprint':suggestion['fingerprint']}
    assert env[5].patch('/transactions/auto',headers=env[6],json=patch).status_code==200
    assert 'user_confirmed' in export()
    assert env[5].patch('/transactions/auto',headers=env[6],json={'note':'nội dung mới'}).status_code==200
    assert len(export().splitlines())==1
    assert env[5].patch('/transactions/auto',headers=env[6],json=patch).status_code==409
    manual=create_auto(env,'manual',classification_mode='manual',category='shopping')
    assert manual['category']=='shopping' and manual['classification_source']=='manual'
    uncertain=create_auto(env,'unknown','Nguyen Van A chuyen tien')
    assert uncertain['needs_review'] and uncertain['category']=='other'


@pytest.mark.parametrize('content,kind,category',[('lương','income','salary'),('Cafe 30k','expense','food')])
def test_one_clear_word_is_filed_when_model_and_keyword_agree(env,content,kind,category):
    result=preview(env,content,kind)
    assert (result['category'],result['source'],result['needs_review'])==(category,'svm',False)


@pytest.mark.parametrize('content,kind,first',[('thuốc','expense','health'),('khoa','expense',None),('Thương','income','bonus')])
def test_one_word_without_a_keyword_only_gets_suggestions(env,content,kind,first):
    """"Khoa" and "Thương" are also names, so the model alone must not decide."""
    result=preview(env,content,kind)
    assert result['category']=='other' and result['needs_review'] and len(result['candidates'])==3
    assert first is None or result['candidates'][0]['category']==first
    assert preview(env,'123456',kind)['candidates']==[]


def test_bank_line_with_a_reference_code_is_labelled(env):
    setup(env)
    env[1].rows=[tx(content='MBCT giai tri S2AAAAA5/123456')]
    env[4].state.banking.tick()
    row=env[5].get('/transactions',headers=env[6]).json()['items'][0]
    assert (row['category'],row['classification_source'],row['needs_review'])==('entertainment','svm',False)


def test_personal_rules_conflict_and_model_fallback(env):
    client,headers=env[5:]
    rule={'keyword':'khám bệnh','category':'other','type':'expense'}
    assert client.post('/category-rules',headers=headers,json=rule).status_code==201
    assert preview(env)['reason']=='personal_rule'
    assert preview(env)['category']=='other'
    assert client.post('/category-rules',headers=headers,json=rule | {'keyword':'phòng khám','category':'health'}).status_code==201
    assert preview(env)['reason']=='conflicting_rules'
    assert create_auto(env)['needs_review']
    env[4].state.db.classifier=None
    assert preview(env,'ăn uống')['source']=='rule'
    assert create_auto(env,'fallback','ăn uống')['category']=='food'


def test_new_bank_only_keeps_facts_and_manual_confirmation(env):
    setup(env)
    db,provider,clock,key,app,client,headers=env
    provider.rows=[tx(content='khám bệnh tại phòng khám')]
    app.state.banking.tick()
    original=client.get('/transactions',headers=headers).json()['items'][0]
    assert original['classification_source']=='svm' and original['category']=='health'
    tid=original['transaction_id']
    assert client.patch('/transactions/'+tid,headers=headers,json={'category':'other'}).status_code==200
    app.state.banking.tick(startup=True)
    updated=client.get('/transactions/'+tid,headers=headers).json()
    assert updated['category']=='other' and updated['classification_source']=='manual'
    for field in ('timestamp','amount_vnd','type','provider_content'):
        assert updated[field]==original[field]


def test_owner_csrf_input_and_missing_model(env):
    client,headers=env[5:]
    assert client.post('/classification/preview',json={'type':'expense','content':'abc'}).status_code==401
    assert client.post('/classification/preview',headers=headers,json={'type':'transfer','content':'abc'}).status_code==422
    assert client.post('/classification/preview',headers=headers,json={'type':'income','content':'x'*2001}).status_code==422
    create_auto(env)
    token=client.post('/auth/login',json={'user_id':'bob','password':'test-password'}).json()['access_token']
    assert client.get('/transactions/auto/classification',headers={'Authorization':'Bearer '+token}).status_code==404
    origin=env[4].state.settings.app_origin
    client.post('/auth/web/login',json={'user_id':'alice','password':'test-password'},headers={'Origin':origin})
    assert client.post('/classification/preview',json={'type':'expense','content':'abc'},headers={'Origin':origin}).status_code==403
    assert load_categorizer(str(ROOT/'.cache/nonexistent-classifier.json')) is None


def test_v4_backup_preserves_history(tmp_path):
    from finance_api.db import Database,MIGRATION_1,MIGRATION_2,MIGRATION_3,MIGRATION_4,SCHEMA_VERSION
    path=tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as c:
        for statement in (*MIGRATION_1,*MIGRATION_2,*MIGRATION_3,*MIGRATION_4):c.execute(statement)
        c.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('a','unchanged','now')")
        c.execute("INSERT INTO transactions VALUES ('a','t','2026-12-01T00:00:00+07:00','expense',123,'food',0,'note')")
        c.execute('PRAGMA user_version=4')
    Database(path).initialize()
    with Database(path).connect() as c:
        assert c.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert tuple(c.execute('SELECT amount_vnd,category,note FROM transactions').fetchone())==(123,'food','note')
        assert c.execute('SELECT COUNT(*) FROM classification_predictions').fetchone()[0]==0
    assert list(tmp_path.glob('*.v4-*.bak'))


def test_learns_from_the_owners_own_choices(env):
    client,headers=env[5:]
    note='Zuka Lam Vy Tay HD00123 ngày 05/12'
    assert preview(env,note)['needs_review']
    create_auto(env,'first',note)
    # A prediction alone teaches nothing.
    assert preview(env,note)['source']!='memory'
    assert client.patch('/transactions/first',headers=headers,json={'category':'food'}).status_code==200
    again=preview(env,'ZUKA LAM VY TAY HD00999 ngay 06/12')
    assert (again['category'],again['source'],again['needs_review'],again['reason'])==('food','memory',False,'past_choice')
    row=create_auto(env,'second','Zuka lam vy tay HD00999')
    assert row['category']=='food' and row['classification_source']=='memory' and not row['needs_review']
    assert client.get('/transactions',headers=headers,params={'review_state':'automatic'}).json()['total']==1
    # Its own answer is not evidence when the same transaction is opened again.
    assert client.get('/transactions/first/classification',headers=headers).json()['source']!='memory'
    # Other wording is not assumed; close wording is only suggested first.
    close=preview(env,'zuka nguyen hue')
    assert close['source']!='memory'
    near=preview(env,'zuka lam vy hue')
    assert near['needs_review'] and near['reason']=='similar_past_choice' and near['candidates'][0]['category']=='food'
    # Income and other people are separate.
    assert preview(env,note,'income')['source']!='memory'
    token=client.post('/auth/login',json={'user_id':'bob','password':'test-password'}).json()['access_token']
    other=client.post('/classification/preview',headers={'Authorization':'Bearer '+token},json={'content':note,'type':'expense'})
    assert other.json()['source']!='memory'
    # A rule the owner wrote still wins.
    client.post('/category-rules',headers=headers,json={'keyword':'zuka lam','category':'entertainment','type':'expense'})
    assert preview(env,note)['source']=='rule'


def test_changed_mind_asks_first_then_follows_and_deleted_history_is_forgotten(env):
    client,headers=env[5:]
    def choose(tid,category,day):
        row=create_auto(env,tid,'Circle K',timestamp=f'2026-12-{day:02}T10:00:00+07:00')
        assert client.patch('/transactions/'+tid,headers=headers,json={'category':category}).status_code==200
        return row
    choose('a','shopping',1)
    assert preview(env,'circle k')['category']=='shopping'
    choose('b','food',2)
    mixed=preview(env,'circle k')
    assert mixed['needs_review'] and mixed['reason']=='different_past_choices'
    assert {c['category'] for c in mixed['candidates']}=={'food','shopping'}
    choose('c','food',3); choose('d','food',4)
    assert (preview(env,'circle k')['category'],preview(env,'circle k')['source'])==('food','memory')
    for tid in 'abcd':
        assert client.delete('/transactions/'+tid,headers=headers).status_code==204
    assert preview(env,'circle k')['source']!='memory'


def test_memory_keeps_the_personal_category(env):
    client,headers=env[5:]
    from test_ledger_categories import category
    cid=category(client,headers)
    create_auto(env,'one','The Coffee House')
    assert client.patch('/transactions/one',headers=headers,json={'category':'food','custom_category_id':cid}).status_code==200
    assert preview(env,'the coffee house')['custom_category_id']==cid
    assert client.patch('/custom-categories/'+cid,headers=headers,json={'archived':True}).status_code==200
    assert preview(env,'the coffee house')['source']!='memory'


def bank_rows(env, *lines):
    """Adds bank lines (made-up names), newest last, and returns the stored rows in that order."""
    db,provider,clock,key,app,client,headers=env
    for content,direction,amount in lines:
        i=len(provider.rows)+50
        provider.rows.append(tx(i,direction=direction,amount=amount,content=content) | {'transaction_date':f'2026-12-{i//24:02}T{i%24:02}:00:00+07:00'})
    app.state.banking.tick(startup=True)
    items={r['provider_transaction_id']:r for r in client.get('/transactions',headers=headers,params={'limit':100}).json()['items']}
    return [items[r['id']] for r in provider.rows[-len(lines):]]


def choose(env, row, category):
    reply=env[5].patch('/transactions/'+row['transaction_id'],headers=env[6],json={'category':category,'is_internal_transfer':category=='transfer'})
    assert reply.status_code==200,reply.text


def test_one_answer_for_a_bare_transfer_never_spreads_to_others(env):
    setup(env)
    first,=bank_rows(env,('LE VAN MAU chuyen tien','out',35000))
    assert first['needs_review']
    choose(env,first,'food')
    rows=bank_rows(env,('LE VAN MAU chuyen tien','out',1000000),('MBCT LE VAN MAU chuyen tien D 2AAAAAA/123456','out',90000))
    assert all(r['needs_review'] and r['category']=='other' for r in rows)
    again=env[5].get(f"/transactions/{rows[0]['transaction_id']}/classification",headers=env[6]).json()
    assert again['reason']=='unclear_purpose' and [c['category'] for c in again['candidates']]==['food']


def test_bank_memory_follows_the_payee(env):
    setup(env)
    a,b=bank_rows(env,('LE VAN MAU chuyen tien. DEN: TRAN THI BICH','out',35000),('LE VAN MAU chuyen tien. DEN: PHAM VAN CUONG','out',35000))
    choose(env,a,'food'); choose(env,b,'transport')
    rows=bank_rows(env,('MBCT LE VAN MAU chuyen tien D 2AAAAAA/123456. DEN: TRAN THI BICH','out',40000),
                   ('LE VAN MAU chuyen tien. DEN: PHAM VAN CUONG','out',20000),('LE VAN MAU chuyen tien. DEN: VO THI DUNG','out',20000),
                   ('TRAN THI BICH chuyen tien','in',20000))
    assert [(r['category'],r['classification_source'],r['needs_review']) for r in rows]==[
        ('food','memory',False),('transport','memory',False),('other','svm',True),('other','svm',True)]


def test_own_money_is_not_spending_and_can_be_corrected(env):
    setup(env)
    client,headers=env[5:]
    rows=bank_rows(env,('MOMO-CASHIN-0900000001-OQCIabCDefGh-100000000001','out',50000),('Chuyen tien cashbycode mobileretail','out',500000),
                   ('MOMO-CASHOUT-0900000001-OQCOabCDefGh-100000000002','in',700000),
                   ('HT PHI-THE-gd thu phi thuong nien 20','out',66000))
    assert [(r['category'],r['is_internal_transfer'],r['needs_review']) for r in rows]==[('transfer',True,False)]*3+[('other',False,False)]
    summary=client.get('/transactions',headers=headers).json()['summary']
    assert (summary['income_vnd'],summary['expense_vnd'])==('0','66000')
    sorting=client.get('/learning',headers=headers).json()['sorting']
    assert sorting['months'][0]['automatic']==sorting['months'][0]['total']==4 and sorting['from_your_choices']==0
    # The owner may see it differently; from then on their answer wins for that wallet only.
    assert client.get(f"/transactions/{rows[0]['transaction_id']}/classification",headers=headers).json()['reason']=='wallet_topup'
    choose(env,rows[0],'shopping')
    momo,shopee=bank_rows(env,('MOMO-CASHIN-0900000001-OQCIzzzzzzzz-100000000009','out',10000),('AP-CASHIN-0900000001-O4CI00aaaa00-bank2wallet','out',10000))
    assert momo['category']=='shopping' and momo['classification_source']=='memory' and shopee['category']=='transfer'


def test_the_owners_own_name_is_asked_once(env):
    setup(env)
    bank_rows(env,*[('LE VAN MAU chuyen tien','out',10000)]*3)  # the owner's name is learned from their own transfers
    first,=bank_rows(env,('LE VAN MAU chuyen tien','in',900000))
    assert first['needs_review'] and first['category']=='other'
    hint=env[5].get(f"/transactions/{first['transaction_id']}/classification",headers=env[6]).json()
    assert hint['reason']=='own_name' and [c['category'] for c in hint['candidates']]==['transfer']
    choose(env,first,'transfer')
    second,=bank_rows(env,('LE VAN MAU chuyen tien','in',800000))
    assert second['category']=='transfer' and second['is_internal_transfer'] and second['classification_source']=='memory'


def test_a_typed_note_is_never_filed_as_moved_money(env):
    setup(env)
    row,=bank_rows(env,('gui tiet kiem online','out',500000))
    choose(env,row,'transfer')
    again,=bank_rows(env,('gui tiet kiem online','out',700000))
    assert again['category']=='transfer' and again['classification_source']=='memory'
    # The form for typing an expense has no such category, and its wording is the owner's own description.
    note=create_auto(env,note='Gửi tiết kiệm online')
    assert note['category']!='transfer' and not note['is_internal_transfer'] and note['classification_source']!='memory'


def label(env, name, group='other', **changes):
    from test_ledger_categories import category
    return category(env[5],env[6],name=name,category=group,**changes)


def test_a_category_added_later_is_suggested_and_files_what_was_waiting(env):
    setup(env)
    client,headers=env[5:]
    first,second=bank_rows(env,('MBCT tra no S2AAAA9A/112244','out',10000),('MBCT tra no tien an S2AAAT7F/112255','out',20000))
    assert first['needs_review'] and second['needs_review']
    cid=label(env,'Trả nợ')
    rows={r['transaction_id']:r for r in client.get('/transactions',headers=headers).json()['items']}
    for row in (first,second):
        row=rows[row['transaction_id']]
        assert (row['custom_category_name'],row['classification_source'],row['needs_review'])==('Trả nợ','rule',False)
    new,=bank_rows(env,('MBCT tra no S2AAAA8B/112233','out',30000))
    assert new['custom_category_id']==cid and not new['needs_review']
    answer=client.get(f"/transactions/{new['transaction_id']}/classification",headers=headers).json()
    assert (answer['reason'],answer['custom_category_name'])==('category_name','Trả nợ')
    # Confirming by hand makes it the owner's own choice.
    saved=client.patch('/transactions/'+new['transaction_id'],headers=headers,json={'category':'other','custom_category_id':cid}).json()
    assert saved['classification_source']=='manual'


def test_deleting_a_category_asks_again_only_about_what_it_filed_by_itself(env):
    setup(env)
    client,headers=env[5:]
    cid=label(env,'Trả nợ')
    filed,chosen=bank_rows(env,('MBCT tra no S2AAAA9A/112244','out',10000),('BOXO NARI','out',20000))
    assert client.patch('/transactions/'+chosen['transaction_id'],headers=headers,json={'custom_category_id':cid}).status_code==200
    get=lambda row: client.get('/transactions/'+row['transaction_id'],headers=headers).json()
    assert get(filed)['classification_source']=='rule'
    assert client.delete('/custom-categories/'+cid,headers=headers).status_code==204
    assert (get(filed)['category'],get(filed)['needs_review'],get(filed)['classification_source'])==('other',True,'default')
    assert (get(chosen)['category'],get(chosen)['needs_review'],get(chosen)['classification_source'])==('other',False,'manual')
    # Making it again files the waiting one again.
    again=label(env,'Trả nợ')
    assert get(filed)['custom_category_id']==again and get(chosen)['custom_category_id'] is None


def test_waiting_rows_follow_a_choice_or_rule_but_answered_rows_stay(env):
    setup(env)
    client,headers=env[5:]
    a,b,c=bank_rows(env,('ZUKA LAM VY','out',10000),('ZUKA LAM VY','out',20000),('BOXO NARI','out',30000))
    assert a['needs_review'] and b['needs_review'] and c['needs_review']
    choose(env,a,'food')
    get=lambda row: client.get('/transactions/'+row['transaction_id'],headers=headers).json()
    assert (get(b)['category'],get(b)['classification_source'])==('food','memory') and get(c)['needs_review']
    for word in ('boxo','zuka'):
        assert client.post('/category-rules',headers=headers,json={'keyword':word,'category':'shopping','type':'expense'}).status_code==201
    assert (get(c)['category'],get(c)['classification_source'])==('shopping','rule')
    assert (get(a)['category'],get(a)['classification_source'],get(b)['category'])==('food','manual','food')
    # Another person's rows are never touched.
    from finance_api.classification import settle_pending
    assert settle_pending(env[0],'bob')==0


@pytest.mark.parametrize('name,content,kind',[('Chi tiền','chi tiền cho bạn','expense'),('Nợ','nợ lan','expense'),
                                              ('Trả nợ','tranh noi bat','expense'),('Thu nợ','thu nợ lan','income')])
def test_a_vague_short_or_other_direction_name_does_not_decide(env,name,content,kind):
    cid=label(env,name)
    assert preview(env,content,kind)['custom_category_id']!=cid


def test_partial_or_competing_names_are_only_suggested(env):
    electric=label(env,'Tiền điện nước','utilities')
    partial=preview(env,'nuoc lavie')
    assert electric in [c['custom_category_id'] for c in partial['candidates']] and partial['custom_category_id'] is None
    debt,bank=label(env,'Trả nợ'),label(env,'Trả nợ ngân hàng')
    assert preview(env,'trả nợ ngân hàng tháng 5')['custom_category_id']==bank
    label(env,'Ăn trưa','food')
    both=preview(env,'trả nợ ăn trưa')
    assert both['needs_review'] and {c['custom_category_name'] for c in both['candidates']}=={'Trả nợ','Ăn trưa'}
    assert client_archive(env,debt)==200
    assert preview(env,'trả nợ lan')['custom_category_id']!=debt


def client_archive(env, cid):
    return env[5].patch('/custom-categories/'+cid,headers=env[6],json={'archived':True}).status_code


def test_a_new_category_beats_an_older_plain_choice_until_it_is_undone(env):
    client,headers=env[5:]
    create_auto(env,'old','trả nợ lan')
    assert client.patch('/transactions/old',headers=headers,json={'category':'other'}).status_code==200
    assert preview(env,'trả nợ lan')['source']=='memory'
    cid=label(env,'Trả nợ')
    row=create_auto(env,'new','trả nợ lan')
    assert row['custom_category_id']==cid
    assert client.patch('/transactions/new',headers=headers,json={'category':'other'}).status_code==200
    again=preview(env,'trả nợ lan')
    assert (again['source'],again['custom_category_id'])==('memory',None)


def test_close_wording_suggests_the_personal_category(env):
    client,headers=env[5:]
    cid=label(env,'Quỹ lớp')
    create_auto(env,'one','Zuka Lam Vy Tay')
    assert client.patch('/transactions/one',headers=headers,json={'category':'other','custom_category_id':cid}).status_code==200
    near=preview(env,'zuka lam vy hue')
    assert near['needs_review'] and near['candidates'][0]['custom_category_name']=='Quỹ lớp'
