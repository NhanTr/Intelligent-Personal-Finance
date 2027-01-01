"""Personal categorization, bank preservation and complete filtered totals."""
from test_sepay import env, setup, tx, AID


def category(client, headers, **changes):
    payload = {'name': 'Cà phê', 'category': 'food', 'type': 'expense', 'icon': 'coffee', 'color': 'teal'} | changes
    response = client.post('/custom-categories', headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()['category_id']


def cash(client, headers, identity, amount=50000, **changes):
    body = {'transaction_id': identity, 'timestamp': '2026-12-01T10:00:00+07:00',
            'type': 'expense', 'amount_vnd': amount, 'category': 'food', 'is_internal_transfer': False,
            'note': 'Cà phê sáng'} | changes
    response = client.post('/transactions', headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_filtered_pagination_complete_totals_and_vietnam_search(env):
    db, provider, clock, key, app, client, headers = env
    cid = category(client, headers)
    for i in range(105):
        cash(client, headers, f'coffee-{i:03}', custom_category_id=cid)
    cash(client, headers, 'salary', 1000000, type='income', category='salary', note='Lương')
    cash(client, headers, 'internal', 900000, category='transfer', is_internal_transfer=True)
    query = {'q': 'ca phe', 'kind': 'expense', 'custom_category_ids': [cid],
             'start_date': '2026-12-01', 'end_date': '2026-12-01', 'min_amount': 50000, 'max_amount': 50000, 'limit': 30}
    page = client.get('/transactions', headers=headers, params=query).json()
    assert page['total'] == 105 and len(page['items']) == 30
    assert page['summary']['expense_vnd'] == '5250000'
    ids = [r['transaction_id'] for r in page['items']]
    while page['next_cursor']:
        page = client.get('/transactions', headers=headers, params=query | {'cursor': page['next_cursor'], 'revision': page['revision']}).json()
        ids.extend(r['transaction_id'] for r in page['items'])
    assert len(set(ids)) == len(ids) == 105
    all_rows = client.get('/transactions', headers=headers).json()
    assert all_rows['summary'] == {'income_vnd':'1000000','expense_vnd':'5250000','net_vnd':'-4250000'}
    assert client.get('/transactions', headers=headers, params={'kind':'transfer'}).json()['total'] == 1
    assert client.get('/transactions', headers=headers, params={'min_amount':2,'max_amount':1}).status_code == 422
    # Multi-select category OR, other filter groups AND; local UTC+7 date boundary.
    cash(client, headers, 'edge', 1, timestamp='2026-11-30T17:00:00Z', category='shopping')
    page = client.get('/transactions', headers=headers, params=[('category_codes','shopping'),('custom_category_ids',cid),('start_date','2026-12-01'),('end_date','2026-12-01')]).json()
    assert page['total'] == 106
    assert client.get('/transactions', headers=headers, params={'source':'sepay'}).json()['total'] == 0


def test_custom_category_ownership_archive_and_revision(env):
    db, provider, clock, key, app, client, headers = env
    cid = category(client, headers)
    row = cash(client, headers, 'a', custom_category_id=cid)
    other_token = client.post('/auth/login',json={'user_id':'bob','password':'test-password'}).json()['access_token']
    other = {'Authorization':'Bearer '+other_token}
    assert client.get('/custom-categories',headers=other).json()['items'] == []
    assert client.patch('/custom-categories/'+cid,headers=other,json={'name':'No'}).status_code == 404
    denied = client.post('/transactions',headers=other,json={k:v for k,v in row.items() if k in {'transaction_id','timestamp','type','amount_vnd','category','is_internal_transfer','custom_category_id'}})
    assert denied.status_code == 422
    old = client.get('/transactions',headers=headers).json()
    assert client.patch('/custom-categories/'+cid,headers=headers,json={'name':'Cà phê sáng','archived':True}).status_code == 200
    saved = client.get('/transactions/a',headers=headers).json()
    assert saved['custom_category_name'] == 'Cà phê sáng'
    assert client.patch('/transactions/a',headers=headers,json={'note':'Giữ danh mục'}).json()['custom_category_id'] == cid
    assert client.get('/transactions',headers=headers,params={'revision':old['revision']}).status_code == 409
    result = client.post('/transactions',headers=headers,json={'transaction_id':'new','timestamp':'2026-12-01T00:00:00+07:00','type':'expense','amount_vnd':1,'category':'food','is_internal_transfer':False,'custom_category_id':cid})
    assert result.status_code == 422
    assert client.get('/transactions',headers=headers,params={'custom_category_ids':cid}).json()['total'] == 1
    assert client.post('/custom-categories',headers=headers,json={'name':' ca phe sang ','category':'food','type':'expense'}).status_code == 409
    assert client.patch('/custom-categories/'+cid,headers=headers,json={'category':'shopping'}).status_code == 422


def test_bank_rule_future_only_conflict_archive_and_manual_preservation(env):
    db, provider, clock, key, app, client, headers = env
    setup(env)
    provider.rows = [tx(content='HIGHLANDS ORDER')]
    app.state.banking.tick()
    original = client.get('/transactions',headers=headers).json()['items'][0]
    cid = category(client,headers)
    rule = {'keyword':'highlands','category':'food','type':'expense','custom_category_id':cid}
    created = client.post('/category-rules',headers=headers,json=rule)
    assert created.status_code == 201, created.text
    # Existing records are not reclassified by a new rule.
    unchanged = client.get('/transactions/'+original['transaction_id'],headers=headers).json()
    assert unchanged['custom_category_id'] is None
    from finance_api.wallets import classify_with_custom
    with db.connect() as conn:
        assert classify_with_custom(conn,'alice','HIGHLANDS ORDER','expense') == ('food','rule',False,cid)
    saved = client.patch('/transactions/'+original['transaction_id'],headers=headers,json={'custom_category_id':cid})
    assert saved.status_code == 200, saved.text
    assert saved.json()['classification_source'] == 'manual' and not saved.json()['needs_review']
    assert saved.json()['amount_vnd'] == original['amount_vnd']
    assert client.patch('/transactions/'+original['transaction_id'],headers=headers,json={'amount_vnd':1}).status_code == 409
    second = category(client,headers,name='Mua đồ',category='shopping')
    assert client.post('/category-rules',headers=headers,json=rule | {'keyword':'order','category':'shopping','custom_category_id':second}).status_code == 201
    with db.connect() as conn:
        assert classify_with_custom(conn,'alice','HIGHLANDS ORDER','expense') == ('other','default',True,None)
    assert client.patch('/custom-categories/'+cid,headers=headers,json={'archived':True}).status_code == 200
    with db.connect() as conn:
        assert classify_with_custom(conn,'alice','HIGHLANDS ORDER','expense') == ('shopping','rule',False,second)
    assert client.patch('/category-rules/'+created.json()['rule_id'],headers=headers,json=rule).status_code == 422
    # Reconcile the same bank records: never overwrite manual assignment.
    client.post('/integrations/sepay/sync',headers=headers)
    app.state.banking.tick()
    assert client.get('/transactions/'+original['transaction_id'],headers=headers).json()['custom_category_id'] == cid


def test_deleting_a_category_keeps_transactions_and_drops_its_rules(env):
    db, provider, clock, key, app, client, headers = env
    cid = category(client, headers)
    keep = category(client, headers, name='Trà sữa')
    cash(client, headers, 'a', custom_category_id=cid)
    cash(client, headers, 'b', custom_category_id=keep)
    for word, target in (('highlands', cid), ('gongcha', keep)):
        assert client.post('/category-rules', headers=headers, json={'keyword': word, 'category': 'food',
            'type': 'expense', 'custom_category_id': target}).status_code == 201
    listed = {c['category_id']: c for c in client.get('/custom-categories', headers=headers).json()['items']}
    assert (listed[cid]['transaction_count'], listed[cid]['rule_count']) == (1, 1)
    other = {'Authorization': 'Bearer ' + client.post('/auth/login', json={'user_id': 'bob', 'password': 'test-password'}).json()['access_token']}
    assert client.delete('/custom-categories/' + cid, headers=other).status_code == 404
    before = client.get('/transactions', headers=headers).json()
    assert client.delete('/custom-categories/' + cid, headers=headers).status_code == 204
    after = client.get('/transactions', headers=headers).json()
    assert after['revision'] != before['revision'] and after['summary'] == before['summary']
    rows = {r['transaction_id']: r for r in after['items']}
    assert rows['a']['custom_category_id'] is None and rows['a']['category'] == 'food'
    assert rows['b']['custom_category_id'] == keep
    assert [r['keyword'] for r in client.get('/category-rules', headers=headers).json()['items']] == ['gongcha']
    assert [c['category_id'] for c in client.get('/custom-categories', headers=headers).json()['items']] == [keep]
    assert client.delete('/custom-categories/' + cid, headers=headers).status_code == 404
    # The name is free again.
    category(client, headers)


def test_a_deleted_category_in_other_is_not_remembered_as_other(env):
    db, provider, clock, key, app, client, headers = env
    cid = category(client, headers, name='Cho vay', category='other')
    cash(client, headers, 'a', category='other', custom_category_id=cid, note='Zuka Lam Vy')
    ask = lambda: client.post('/classification/preview', headers=headers, json={'type': 'expense', 'content': 'Zuka Lam Vy'}).json()
    assert (ask()['source'], ask()['custom_category_id']) == ('memory', cid)
    assert client.delete('/custom-categories/' + cid, headers=headers).status_code == 204
    assert ask()['source'] != 'memory' and ask()['needs_review']


def test_manual_other_is_reviewed_and_note_only_does_not_classify(env):
    db, provider, clock, key, app, client, headers = env
    setup(env)
    provider.rows=[tx(content='UNKNOWN')]
    app.state.banking.tick()
    item=client.get('/transactions',headers=headers).json()['items'][0]
    assert item['needs_review']
    path='/transactions/'+item['transaction_id']
    assert client.patch(path,headers=headers,json={'note':'Ghi chú'}).json()['needs_review']
    assert not client.patch(path,headers=headers,json={'category':'other'}).json()['needs_review']
    assert client.get('/transactions',headers=headers,params={'review_state':'needs_review'}).json()['total'] == 0


def test_custom_mutations_require_csrf(env):
    db, provider, clock, key, app, client, headers = env
    origin=app.state.settings.app_origin
    assert client.post('/auth/web/login',json={'user_id':'alice','password':'test-password'},headers={'Origin':origin}).status_code == 200
    payload={'name':'Coffee','category':'food','type':'expense'}
    assert client.post('/custom-categories',json=payload,headers={'Origin':origin}).status_code == 403
    csrf=client.get('/auth/session').json()['csrf_token']
    assert client.post('/custom-categories',json=payload,headers={'Origin':origin,'X-CSRF-Token':csrf}).status_code == 201


def test_v3_migration_keeps_owner_bank_secrets_and_history(tmp_path):
    import sqlite3
    from finance_api.db import Database, MIGRATION_1, MIGRATION_2, MIGRATION_3
    path=tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as c:
        for statement in (*MIGRATION_1,*MIGRATION_2,*MIGRATION_3): c.execute(statement)
        c.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('owner','unchanged-password-hash','now')")
        c.execute("INSERT INTO sepay_connections(connection_id,user_id,environment,status,token_cipher,secret_cipher,created_at,updated_at) VALUES ('connection','owner','live','active','encrypted-token','encrypted-secret','now','now')")
        c.execute("INSERT INTO transactions VALUES ('owner','old','2026-12-01T10:00:00.000000+07:00','expense',123456,'food',0,'keep')")
        c.execute("INSERT INTO category_rules VALUES ('r','owner','coffee','food','expense')")
        c.execute('PRAGMA user_version=3')
        before={table:c.execute('SELECT * FROM '+table).fetchall() for table in ('users','transactions','sepay_connections')}
    db=Database(path);db.initialize();db.initialize();db.validate()
    with db.connect() as c:
        for table, rows in before.items(): assert [tuple(r) for r in c.execute('SELECT * FROM '+table)] == rows
        assert c.execute('SELECT custom_category_id FROM category_rules').fetchone()[0] is None
    assert len(list(tmp_path.glob('old.sqlite3.v3-*.bak')))==1


def test_new_bank_transaction_uses_personal_rule(env):
    db, provider, clock, key, app, client, headers = env
    setup(env)
    cid=category(client,headers)
    assert client.post('/category-rules',headers=headers,json={'keyword':'highlands','category':'food','type':'expense','custom_category_id':cid}).status_code==201
    provider.rows=[tx(content='HIGHLANDS',direction='out')]
    app.state.banking.tick()
    row=client.get('/transactions',headers=headers).json()['items'][0]
    assert row['custom_category_id']==cid and row['classification_source']=='rule' and not row['needs_review']
    assert client.get('/transactions',headers=headers,params={'review_state':'automatic','wallet_id':row['wallet_id']}).json()['total']==1
