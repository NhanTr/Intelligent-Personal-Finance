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
    assert len(rows)==1440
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
    assert row['classification_source']=='svm' and row['classification_model_version']=='svm-demo-v1'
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
    note='Highlands Coffee HD00123 ngày 05/12'
    assert preview(env,note)['needs_review']
    create_auto(env,'first',note)
    # A prediction alone teaches nothing.
    assert preview(env,note)['source']!='memory'
    assert client.patch('/transactions/first',headers=headers,json={'category':'food'}).status_code==200
    again=preview(env,'HIGHLANDS COFFEE HD00999 ngay 06/12')
    assert (again['category'],again['source'],again['needs_review'],again['reason'])==('food','memory',False,'past_choice')
    row=create_auto(env,'second','Highlands coffee HD00999')
    assert row['category']=='food' and row['classification_source']=='memory' and not row['needs_review']
    assert client.get('/transactions',headers=headers,params={'review_state':'automatic'}).json()['total']==1
    # Its own answer is not evidence when the same transaction is opened again.
    assert client.get('/transactions/first/classification',headers=headers).json()['source']!='memory'
    # Other wording is not assumed; close wording is only suggested first.
    close=preview(env,'highlands nguyen hue')
    assert close['source']!='memory'
    near=preview(env,'highlands coffee hue')
    assert near['needs_review'] and near['reason']=='similar_past_choice' and near['candidates'][0]['category']=='food'
    # Income and other people are separate.
    assert preview(env,note,'income')['source']!='memory'
    token=client.post('/auth/login',json={'user_id':'bob','password':'test-password'}).json()['access_token']
    other=client.post('/classification/preview',headers={'Authorization':'Bearer '+token},json={'content':note,'type':'expense'})
    assert other.json()['source']!='memory'
    # A rule the owner wrote still wins.
    client.post('/category-rules',headers=headers,json={'keyword':'highlands','category':'entertainment','type':'expense'})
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
