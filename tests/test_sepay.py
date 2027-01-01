"""Real SQLite/HTTP boundary tests with a read-only provider double; never calls live banks."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import httpx
import pytest

from finance_api.app import create_app
from finance_api.db import Database, MIGRATION_1, SCHEMA_VERSION
from finance_api.security import hash_password
from finance_api.sepay_client import BankingError, SePayClient, SecretStore
from finance_api.webhook_gateway import create_gateway


AID = '00000000-0000-4000-8000-000000000001'
BID = '00000000-0000-4000-8000-000000000002'
TOKEN = 'test-only-provider-token'
START = '2026-12-01T00:00:00+07:00'


def test_refresh_accounts_preserves_wallets_secret_and_transactions(env, monkeypatch):
    db, provider, clock, key, app, client, headers = env
    cid, secret, wallets, _ = setup(env)
    provider.rows = [tx()]
    app.state.banking.tick()
    original = provider.accounts(TOKEN)
    extra = {'id': str(UUID(int=77)), 'bank_code': 'MB', 'account_number': '333', 'account_holder_name': 'NEW HOLDER', 'active': True}
    monkeypatch.setattr(provider, 'accounts', lambda token: original + [extra])
    result = client.post('/integrations/sepay/refresh-accounts', headers=headers)
    assert result.status_code == 200
    assert 'webhook_secret' not in result.json() and TOKEN not in result.text
    accounts = result.json()['connection']['accounts']
    assert {a['id']: a['wallet_id'] for a in accounts if a['selected']} == wallets
    assert next(a for a in accounts if a['id'] == extra['id'])['name'] == 'NEW HOLDER'
    assert client.get('/transactions', headers=headers).json()['total'] == 1
    with db.connect() as c:
        row = c.execute('SELECT * FROM sepay_connections WHERE connection_id=?', (cid,)).fetchone()
        assert SecretStore(key).decrypt(row['secret_cipher']) == secret
        assert SecretStore(key).decrypt(row['token_cipher']) == TOKEN
    # A malformed response must not hide existing accounts or replace the saved token.
    monkeypatch.setattr(provider, 'accounts', lambda token: [{'id': 'invalid'}])
    assert client.post('/integrations/sepay/refresh-accounts', headers=headers).status_code == 502
    assert client.get('/integrations/sepay', headers=headers).json()['connection']['accounts'] == accounts


def test_refresh_requires_owner_session_csrf_and_active_connection(env):
    db, provider, clock, key, app, client, headers = env
    setup(env)
    path = '/integrations/sepay/refresh-accounts'
    assert client.post(path).status_code == 401
    other = client.post('/auth/login', json={'user_id': 'bob', 'password': 'test-password'}).json()['access_token']
    assert client.post(path, headers={'Authorization': 'Bearer ' + other}).status_code == 409
    origin = app.state.settings.app_origin
    assert client.post('/auth/web/login', json={'user_id': 'alice', 'password': 'test-password'}, headers={'Origin': origin}).status_code == 200
    assert client.post(path, headers={'Origin': origin}).status_code == 403
    csrf = client.get('/auth/session').json()['csrf_token']
    cookie_headers = {'Origin': origin, 'X-CSRF-Token': csrf}
    assert client.post(path, headers=cookie_headers).status_code == 200
    assert client.delete('/integrations/sepay', headers=cookie_headers).status_code == 204
    assert client.post(path, headers=cookie_headers).status_code == 409


@pytest.mark.parametrize('metadata', [{'active': False}, {'active': 0}, {'va_only': True}])
def test_inactive_or_va_only_accounts_cannot_start_full_tracking(env, monkeypatch, metadata):
    db, provider, clock, key, app, client, headers = env
    rows = provider.accounts(TOKEN)
    rows[0].update(metadata)
    monkeypatch.setattr(provider, 'accounts', lambda token: rows)
    assert client.put('/integrations/sepay', headers=headers, json={'api_token': TOKEN}).status_code == 200
    r = client.post('/integrations/sepay/accounts', headers=headers, json={'account_ids': [BID, AID]})
    assert r.status_code == 409 and r.json()['error']['code'] == 'BANK_ACCOUNT_NOT_READY'
    assert client.get('/wallets', headers=headers).json()['items'] == []


def test_refresh_exposes_retry_after_without_destroying_connection(env, monkeypatch):
    db, provider, clock, key, app, client, headers = env
    setup(env)
    def limited(token):
        raise BankingError(503, 'SEPAY_RATE_LIMITED', 'Try later', retry_after=42)
    monkeypatch.setattr(provider, 'accounts', limited)
    r = client.post('/integrations/sepay/refresh-accounts', headers=headers)
    assert r.status_code == 503 and r.headers['Retry-After'] == '42'
    assert client.get('/integrations/sepay', headers=headers).json()['connection']['status'] == 'active'


class Clock:
    value = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)

    def now(self):
        return self.value

    def monotonic(self):
        return 10.0


class Provider:
    environment = 'live'

    def __init__(self):
        self.rows = []
        self.fail = None

    def accounts(self, token):
        if token != TOKEN:
            raise BankingError(409, 'SEPAY_TOKEN_INVALID', 'Token không hợp lệ.')
        return [{'id': AID, 'bank_code': 'MBBank', 'account_number': '111', 'account_name': 'MB'},
                {'id': BID, 'bank_code': 'VCB', 'account_number': '222', 'account_name': 'VCB'}]

    def transactions(self, token, account_id, start, end):
        for row in self.rows:
            if row['bank_account_id'] == account_id:
                yield row
        if self.fail:
            raise self.fail


def tx(i=10, account=AID, direction='out', amount=100000, content='CAFE'):
    return {'id': str(UUID(int=i)), 'bank_account_id': account, 'transfer_type': direction,
            'amount_in': amount if direction == 'in' else 0,
            'amount_out': amount if direction == 'out' else 0,
            'transaction_date': '2026-12-10T10:00:00+07:00', 'transaction_content': content,
            'accumulated': 0, 'reference_number': None}


@pytest.fixture
def env(tmp_path):
    db = Database(tmp_path / 'live.sqlite3')
    db.initialize()
    with db.connect() as conn, conn:
        for uid in ('alice', 'bob'):
            conn.execute('INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)',
                         (uid, hash_password('test-password'), START))
    provider, clock, key = Provider(), Clock(), Fernet.generate_key().decode()
    app = create_app(db.path, clock=clock, sepay_client=provider, sepay_key=key, start_worker=False)
    with TestClient(app) as client:
        def headers(uid='alice'):
            r = client.post('/auth/login', json={'user_id': uid, 'password': 'test-password'})
            assert r.status_code == 200, r.text
            return {'Authorization': 'Bearer ' + r.json()['access_token']}
        yield db, provider, clock, key, app, client, headers()


def setup(env):
    db, provider, clock, key, app, client, headers = env
    r = client.put('/integrations/sepay', headers=headers, json={'api_token': TOKEN})
    assert r.status_code == 200, r.text
    secret, cid = r.json()['webhook_secret'], r.json()['connection']['connection_id']
    r = client.post('/integrations/sepay/accounts', headers=headers, json={'account_ids': [AID, BID]})
    assert r.status_code == 200, r.text
    wallets = {a['id']: a['wallet_id'] for a in r.json()['connection']['accounts']}
    for wid in wallets.values():
        r = client.put(f'/wallets/{wid}/opening-balance', headers=headers, json={'amount_vnd': 1000000, 'as_of': START})
        assert r.status_code == 200, r.text
    cash = client.post('/wallets', headers=headers, json={'name': 'Tiền mặt'}).json()['wallet_id']
    assert client.put(f'/wallets/{cash}/opening-balance', headers=headers, json={'amount_vnd': 500000, 'as_of': START}).status_code == 200
    return cid, secret, wallets, cash


def event(env, cid, secret, **changes):
    clock = env[2]
    body = {'id': 92704, 'gateway': 'MBBank', 'transactionDate': '2026-12-10 10:00:00',
            'accountNumber': '111', 'transferType': 'out', 'transferAmount': 100000, **changes}
    raw = json.dumps(body).encode()
    ts = str(int(clock.now().timestamp()))
    sig = 'sha256=' + hmac.new(secret.encode(), ts.encode() + b'.' + raw, hashlib.sha256).hexdigest()
    return raw, {'X-SePay-Signature': sig, 'X-SePay-Timestamp': ts, 'Content-Type': 'application/json'}


def test_cash_and_bank_balances_transfer_and_category_survive_resync(env):
    cid, secret, wallets, cash = setup(env)
    db, provider, clock, key, app, client, headers = env
    # This legacy balance test exercises the keyword fallback; SVM import has its own test.
    app.state.db.classifier = None
    provider.rows = [tx(), tx(11, BID, 'in', content='tu chuyen')]
    app.state.banking.tick()
    rows = client.get('/transactions', headers=headers).json()['items']
    assert len(rows) == 2 and rows[0]['category'] == 'food'
    outgoing = next(r['transaction_id'] for r in rows if r['type'] == 'expense')
    incoming = next(r['transaction_id'] for r in rows if r['type'] == 'income')
    assert client.patch(f'/transactions/{outgoing}', headers=headers, json={'amount_vnd': 1}).status_code == 409
    assert client.delete(f'/transactions/{outgoing}', headers=headers).status_code == 409
    assert client.patch(f'/transactions/{outgoing}', headers=headers, json={'category': 'shopping'}).status_code == 200
    app.state.banking.queue(type('Owner', (), {'user_id':'alice'})())
    app.state.banking.tick()
    assert client.get(f'/transactions/{outgoing}', headers=headers).json()['category'] == 'shopping'
    assert len(client.get('/transfers/suggestions', headers=headers).json()['items']) == 1
    linked = client.post('/transfers', headers=headers, json={'outgoing_id': outgoing, 'incoming_id': incoming})
    assert linked.status_code == 200, linked.text
    assert client.post('/transfers', headers=headers, json={'outgoing_id': outgoing, 'incoming_id': incoming}).json() == linked.json()
    report = client.get('/stats', headers=headers, params={'start_date':'2026-12-01','end_date':'2026-12-12'}).json()
    assert report['totals']['income_vnd'] == report['totals']['expense_vnd'] == 0
    balance = client.get('/balances', headers=headers).json()
    assert balance['total_vnd'] == 2500000 and balance['complete'] is True
    amount_by_id = {w['wallet_id']: w['balance_vnd'] for w in balance['items']}
    assert amount_by_id[wallets[AID]] == 900000 and amount_by_id[wallets[BID]] == 1100000
    assert client.delete('/transfers/' + linked.json()['transfer_id'], headers=headers).status_code == 204
    body = {'transaction_id':'cash-expense','timestamp':'2026-12-11T11:00:00+07:00','type':'expense',
            'amount_vnd':50000,'category':'food','is_internal_transfer':False}
    assert client.post('/transactions', headers=headers, json=body).status_code == 201
    assert client.get('/balances', headers=headers).json()['cash_vnd'] == 450000


def test_webhook_durable_duplicate_concurrent_hmac_and_v2_only_writer(env):
    cid, secret, *_ = setup(env)
    db, provider, clock, key, app, client, headers = env
    raw, signed = event(env, cid, secret)
    path = '/webhooks/sepay/' + cid
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post(path, content=raw, headers=signed), range(8)))
    assert all(r.status_code == 200 and r.json() == {'success': True} for r in responses)
    assert client.get('/transactions', headers=headers).json()['total'] == 0
    with db.connect() as conn:
        assert conn.execute('SELECT count(*) FROM webhook_inbox').fetchone()[0] == 1
    assert client.post(path, content=raw+b' ', headers=signed).status_code == 401
    assert client.post(path, content=raw, headers={**signed,'X-SePay-Timestamp':'1'}).status_code == 401
    bad, badsig = event(env, cid, secret, accountNumber='999')
    assert client.post(path, content=bad, headers=badsig).status_code == 422
    provider.rows = [tx()]
    app.state.banking.tick()
    assert client.get('/transactions', headers=headers).json()['total'] == 1
    app.state.banking.tick(startup=True)
    assert client.get('/transactions', headers=headers).json()['total'] == 1


def test_new_transactions_are_looked_for_every_15_seconds_and_less_often_when_scans_are_slow(env):
    cid, *_ = setup(env)
    db, provider, clock, key, app, client, headers = env
    banking = app.state.banking
    total = lambda: client.get('/transactions', headers=headers).json()['total']
    banking.tick()
    provider.rows = [tx(1)]
    clock.value += timedelta(seconds=14)
    banking.tick()
    assert total() == 0
    clock.value += timedelta(seconds=2)
    banking.tick()
    assert total() == 1
    banking.scan_seconds[cid] = 4
    provider.rows.append(tx(2))
    clock.value += timedelta(seconds=39)
    banking.tick()
    assert total() == 1
    clock.value += timedelta(seconds=2)
    banking.tick()
    assert total() == 2
    banking.scan_seconds[cid] = 30
    assert banking._interval(cid) == timedelta(seconds=60)


def test_failure_does_not_publish_partial_and_restart_catches_up(env):
    cid, *_ = setup(env)
    db, provider, clock, key, app, client, headers = env
    provider.rows = [tx(i) for i in range(1, 122)]
    provider.fail = BankingError(503, 'SEPAY_RATE_LIMITED', 'Try later', retry_after=60)
    app.state.banking.tick()
    assert client.get('/transactions', headers=headers).json()['total'] == 0
    assert client.get('/balances', headers=headers).json()['complete'] is False
    with db.connect() as conn:
        assert conn.execute('SELECT completed FROM sync_jobs').fetchone()[0] == 0
    provider.fail = None
    clock.value += timedelta(seconds=61)
    # New service instance models process restart, reusing only durable DB/key/provider.
    from finance_api.banking import Banking
    restart = Banking(db, provider, key, clock.now)
    restart.tick(startup=True)
    first = client.get('/transactions', headers=headers, params={'limit':100}).json()
    assert first['total'] == 121 and len(first['items']) == 100
    second = client.get('/transactions', headers=headers, params={'limit':100,'cursor':first['next_cursor'],'revision':first['revision']}).json()
    assert len(second['items']) == 21
    assert not ({r['transaction_id'] for r in first['items']} & {r['transaction_id'] for r in second['items']})
    provider.rows.append(tx(999))
    restart.tick(startup=True)
    changed = client.get('/transactions', headers=headers, params={'cursor':first['next_cursor'],'revision':first['revision']})
    assert changed.status_code == 409


def test_isolation_secret_encryption_reconnect_disconnect_and_csv_removed(env):
    cid, secret, wallets, cash = setup(env)
    db, provider, clock, key, app, client, headers = env
    other = {'Authorization':'Bearer ' + client.post('/auth/login', json={'user_id':'bob','password':'test-password'}).json()['access_token']}
    assert client.get('/wallets', headers=other).json()['items'] == []
    assert client.put(f'/wallets/{cash}/opening-balance', headers=other, json={'amount_vnd':0,'as_of':START}).status_code == 404
    assert client.put('/integrations/sepay', headers=other, json={'api_token':TOKEN}).status_code == 409
    with db.connect() as conn:
        row = conn.execute('SELECT * FROM sepay_connections').fetchone()
        assert TOKEN not in row['token_cipher'] and secret not in row['secret_cipher']
        assert SecretStore(key).decrypt(row['token_cipher']) == TOKEN
    status = client.get('/integrations/sepay', headers=headers)
    assert TOKEN not in status.text and secret not in status.text and 'cipher' not in status.text
    assert client.post('/integrations/sepay/webhook-url', headers=headers, json={'url':'http://invalid'}).status_code == 422
    assert client.post('/integrations/sepay/webhook-url', headers=headers, json={'url':'https://example.test'}).json()['connection']['webhook_url'].endswith(cid)
    assert client.delete('/integrations/sepay', headers=headers).status_code == 204
    raw, signed = event(env, cid, secret)
    assert client.post('/webhooks/sepay/'+cid, content=raw, headers=signed).status_code == 401
    reconnect = client.put('/integrations/sepay', headers=headers, json={'api_token':TOKEN}).json()
    assert reconnect['connection']['connection_id'] == cid
    assert {a['wallet_id'] for a in reconnect['connection']['accounts']} == set(wallets.values())
    assert '/transactions/import' not in client.get('/openapi.json').json()['paths']
    assert client.post('/transactions/import', headers=headers, content=b'a,b').status_code in (404,405)


def test_rules_ambiguity_opening_boundary_tracking_and_bank_projection(env):
    cid, secret, wallets, cash = setup(env)
    db, provider, clock, key, app, client, headers = env
    r = client.post('/category-rules', headers=headers, json={'keyword':'Ca phe','category':'food','type':'expense'})
    assert r.status_code == 201
    provider.rows = [tx(content='CA PHE voi ban'), tx(11, content='unknown')]
    app.state.banking.tick()
    rows = client.get('/transactions', headers=headers).json()['items']
    assert next(r for r in rows if r['provider_transaction_id']==str(UUID(int=10)))['category'] == 'food'
    assert next(r for r in rows if r['provider_transaction_id']==str(UUID(int=11)))['needs_review'] is True
    # Synced payments count in this month's sums; no month has been tracked in full yet.
    assert client.get('/advice/savings', headers=headers).json()['status'] == 'short_history'
    assert client.put('/tracking-window', headers=headers,json={'start_date':'2026-12-01','end_date':'2026-12-12','confirmed':True}).status_code == 200
    assert client.get('/advice/today', headers=headers).json()['room']['spent_vnd'] == 200000
    for amount in (True, -1, 9007199254740992):
        assert client.put(f'/wallets/{cash}/opening-balance',headers=headers,json={'amount_vnd':amount,'as_of':START}).status_code == 422


def test_migration_v1_backup_and_legacy_preservation(tmp_path):
    import sqlite3
    path = tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as conn:
        for statement in MIGRATION_1:
            conn.execute(statement)
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('old','hash',?)", (START,))
        conn.execute("INSERT INTO transactions VALUES ('old','one',?,'expense',100,'food',0,NULL)", (START,))
        conn.execute('PRAGMA user_version=1')
    db = Database(path)
    db.initialize()
    db.validate()
    with db.connect() as conn:
        assert conn.execute('SELECT amount_vnd FROM transactions').fetchone()[0] == 100
        assert conn.execute('SELECT count(*) FROM wallets').fetchone()[0] == 0
        assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
    backup = next(tmp_path.glob('*.bak'))
    with sqlite3.connect(backup) as conn:
        assert conn.execute('PRAGMA user_version').fetchone()[0] == 1
        assert conn.execute('SELECT amount_vnd FROM transactions').fetchone()[0] == 100


def test_provider_pagination_429_and_invalid_token():
    class NoWait:
        def wait(self): pass
    calls=[]
    def respond(request):
        calls.append(request)
        page=int(request.url.params['page'])
        return httpx.Response(200,json={'data':[tx(page)],'meta':{'pagination':{'has_more':page==1}}})
    p = SePayClient(transport=httpx.MockTransport(respond),limiter=NoWait())
    assert len(list(p.transactions(TOKEN,AID,START,START))) == 2
    assert all(r.method=='GET' and r.headers['Authorization']=='Bearer '+TOKEN for r in calls)
    p.close()
    for status, code in ((401,'SEPAY_TOKEN_INVALID'),(429,'SEPAY_RATE_LIMITED')):
        p=SePayClient(transport=httpx.MockTransport(lambda r: httpx.Response(status,headers={'Retry-After':'17'})),limiter=NoWait())
        with pytest.raises(BankingError) as err: p.accounts(TOKEN)
        assert err.value.code == code
        if status==429: assert err.value.retry_after==17
        p.close()


def test_gateway_only_webhooks_and_missing_wrong_key(env,monkeypatch):
    cid, secret, *_ = setup(env)
    db, provider, clock, key, app, client, headers = env
    monkeypatch.setenv('FINANCE_SEPAY_KEY',key)
    gateway = create_gateway(db.path)
    with TestClient(gateway) as public:
        for path in ('/auth/login','/transactions','/openapi.json','/docs','/'):
            assert public.get(path).status_code==404
    for k in (None,Fernet.generate_key().decode()):
        with pytest.raises(BankingError): SecretStore(k).decrypt(SecretStore(key).encrypt(TOKEN))


def test_environment_change_never_sends_stored_token(env):
    cid, *_ = setup(env)
    db, provider, clock, key, app, client, headers = env
    from finance_api.banking import Banking
    class WrongEnvironment(Provider):
        environment = 'sandbox'
        calls = 0
        def accounts(self, token):
            self.calls += 1
            return super().accounts(token)
        def transactions(self, *args):
            self.calls += 1
            return []
    wrong = WrongEnvironment()
    service = Banking(db,wrong,key,clock.now)
    with pytest.raises(BankingError,match='Môi trường'):
        service.sync(cid)
    owner = type('Owner',(),{'user_id':'alice','user':type('User',(),{'demo_context':None})()})()
    with pytest.raises(BankingError,match='Môi trường'):
        service.save(owner,TOKEN)
    assert wrong.calls == 0


@pytest.mark.parametrize('change',['missing','before_boundary','money'])
def test_provider_mutations_require_reconciliation_and_preserve_ledger(env,change):
    cid, *_ = setup(env)
    db, provider, clock, key, app, client, headers = env
    provider.rows=[tx()]
    app.state.banking.tick()
    assert client.get('/balances',headers=headers).json()['complete'] is True
    if change=='missing': provider.rows=[]
    elif change=='before_boundary': provider.rows[0]['transaction_date']='2026-11-30T10:00:00+07:00'
    else: provider.rows[0]['amount_out']=200000
    assert client.post('/integrations/sepay/sync',headers=headers).status_code==200
    app.state.banking.tick()
    assert client.get('/balances',headers=headers).json()['complete'] is False
    connection=client.get('/integrations/sepay',headers=headers).json()['connection']
    assert connection['last_error']
    assert client.get('/transactions',headers=headers).json()['items'][0]['amount_vnd']==100000


def test_manual_webhook_and_checkpoint_cannot_bypass_retry_after(env):
    cid, secret, wallets, cash = setup(env)
    db, provider, clock, key, app, client, headers = env
    provider.fail=BankingError(503,'SEPAY_RATE_LIMITED','Try later',retry_after=60)
    app.state.banking.tick()
    with db.connect() as conn:
        deadline=conn.execute('SELECT next_attempt FROM sync_jobs').fetchone()[0]
    assert deadline==clock.now().timestamp()+60
    client.post('/integrations/sepay/sync',headers=headers)
    raw,signed=event(env,cid,secret)
    client.post('/webhooks/sepay/'+cid,content=raw,headers=signed)
    client.put(f'/wallets/{wallets[AID]}/opening-balance',headers=headers,json={'amount_vnd':1000000,'as_of':START})
    with db.connect() as conn:
        assert conn.execute('SELECT next_attempt FROM sync_jobs').fetchone()[0]==deadline


def test_global_provider_limiter_honors_retry_after():
    from finance_api.sepay_client import ReadLimiter
    limiter=ReadLimiter()
    calls=[]
    def respond(request):
        calls.append(request)
        return httpx.Response(429,headers={'Retry-After':'60'})
    adapter=SePayClient(transport=httpx.MockTransport(respond),limiter=limiter)
    for _ in range(2):
        with pytest.raises(BankingError) as error: adapter.accounts(TOKEN)
        assert error.value.retry_after>=59
    assert len(calls)==1
    adapter.close()


def test_setup_does_not_claim_transaction_sync(env):
    db,provider,clock,key,app,client,headers=env
    client.put('/integrations/sepay',headers=headers,json={'api_token':TOKEN})
    app.state.banking.tick()
    c=client.get('/integrations/sepay',headers=headers).json()['connection']
    assert c['last_sync_at'] is None and c['setup_status']=='select_accounts'
    assert client.post('/integrations/sepay/sync',headers=headers).status_code==409
    client.post('/integrations/sepay/accounts',headers=headers,json={'account_ids':[AID]})
    app.state.banking.tick()
    c=client.get('/integrations/sepay',headers=headers).json()['connection']
    assert c['last_sync_at'] is None and c['setup_status']=='opening_balance'
    assert c['accounts'][0]['needs_opening_balance']
