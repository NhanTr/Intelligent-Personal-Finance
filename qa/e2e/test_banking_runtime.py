"""Real HTTP, worker and durable gateway with a simulated read-only SePay transport."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import threading
import time
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi.staticfiles import StaticFiles
import httpx
import pytest

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.security import hash_password
from finance_api.sepay_client import SePayClient
from finance_api.webhook_gateway import create_gateway
from scripts.ci.run_sepay_acceptance import serve

ACCOUNT = str(UUID(int=1))
PASSWORD = "local-runtime-password"
TOKEN = "runtime-provider-token"


class Provider:
    def __init__(self):
        self.rows, self.observed = [], []
        self.failure = None
        self.lock = threading.Lock()

    def __call__(self, request):
        with self.lock:
            page = int(request.url.params.get("page", "1"))
            self.observed.append((request.method, request.url.path, page, time.monotonic()))
            if request.headers["Authorization"] != "Bearer " + TOKEN:
                return httpx.Response(401)
            if request.url.path.endswith("/bank-accounts"):
                rows = [{"id": ACCOUNT, "bank_code": "MBBank", "account_number": "111", "account_name": "MB QA"}]
            else:
                if self.failure and page == self.failure[0]:
                    return httpx.Response(self.failure[1], headers={"Retry-After": "1"})
                rows = list(self.rows)
            return httpx.Response(200, json={"data": rows[(page-1)*100:page*100],
                "meta": {"pagination": {"has_more": page*100 < len(rows)}}})


def movement(number, *, amount=1000, content="CAFE", kind="out"):
    return {"id": str(UUID(int=number)), "bank_account_id": ACCOUNT, "transfer_type": kind,
            "amount_in": amount if kind == "in" else 0, "amount_out": amount if kind == "out" else 0,
            "transaction_date": (datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat(),
            "transaction_content": content, "reference_number": None, "accumulated": 0}


def eventually(check, *, timeout=20):
    until = time.monotonic()+timeout
    while time.monotonic() < until:
        result = check()
        if result:
            return result
        time.sleep(.1)
    raise AssertionError("Background observation did not arrive before deadline")


@pytest.fixture
def banking(tmp_path, monkeypatch):
    db = Database(tmp_path / "banking.sqlite3")
    db.initialize()
    with db.connect() as conn, conn:
        for user in ("owner", "other"):
            conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                         (user, hash_password(PASSWORD), datetime.now(timezone.utc).isoformat()))
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("FINANCE_SEPAY_KEY", key)
    provider = Provider()

    @contextmanager
    def running():
        adapter = SePayClient(transport=httpx.MockTransport(provider))
        app = create_app(db.path, sepay_key=key, sepay_client=adapter)
        try:
            with serve(app) as base:
                with httpx.Client(base_url=base, timeout=20, trust_env=False) as client:
                    session = client.post("/auth/login", json={"user_id":"owner", "password":PASSWORD})
                    client.headers["Authorization"] = "Bearer " + session.json()["access_token"]
                    yield client
        finally:
            adapter.close()

    with serve(create_gateway(db.path)) as gateway:
        yield db, provider, running, gateway
    assert all(method == "GET" for method, *_ in provider.observed)


def connect(client):
    saved = client.put("/integrations/sepay", json={"api_token": TOKEN})
    assert saved.status_code == 200
    value = saved.json()
    selected = client.post("/integrations/sepay/accounts", json={"account_ids":[ACCOUNT]}).json()
    wallet = selected["connection"]["accounts"][0]["wallet_id"]
    assert client.put("/wallets/"+wallet+"/opening-balance", json={"amount_vnd":1000000,
        "as_of":(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()}).status_code == 200
    return value["connection"]["connection_id"], value["webhook_secret"], wallet


def webhook(gateway, cid, secret, event=1):
    body = json.dumps({"id":event,"gateway":"MBBank","transactionDate":datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                       "accountNumber":"111","transferType":"out","transferAmount":1000}).encode()
    ts = str(int(time.time()))
    signature = "sha256=" + hmac.new(secret.encode(), ts.encode()+b"."+body, hashlib.sha256).hexdigest()
    return httpx.post(gateway+"/webhooks/sepay/"+cid, content=body,
                      headers={"X-SePay-Signature":signature,"X-SePay-Timestamp":ts}, timeout=10)


def test_pagination_failure_is_atomic_then_process_restart_catches_up(banking):
    db, provider, running, gateway = banking
    with running() as client:
        cid, secret, wallet = connect(client)
        eventually(lambda: client.get('/integrations/sepay').json()['connection']['last_sync_at'])
        provider.rows = [movement(i) for i in range(10,131)]
        provider.failure = (2, 503)
        assert webhook(gateway,cid,secret).status_code == 200
        eventually(lambda: client.get('/integrations/sepay').json()['connection']['last_error'])
        assert client.get('/transactions').json()['total'] == 0
        assert client.get('/wallets').json()['items'][0]['balance_status'] == 'stale'
    # Gateway stays alive while the main application process is stopped.
    assert webhook(gateway,cid,secret,2).status_code == 200
    provider.failure = None
    with running() as restarted:
        eventually(lambda: restarted.get('/transactions').json()['total'] == 121)
        first = restarted.get('/transactions',params={'limit':100}).json()
        second = restarted.get('/transactions',params={'limit':100,'cursor':first['next_cursor'],'revision':first['revision']}).json()
        assert len(first['items']) == 100 and len(second['items']) == 21
        assert len({r['transaction_id'] for r in first['items']+second['items']}) == 121
        assert eventually(lambda: restarted.get('/wallets').json()['items'][0]['balance_status'] == 'calculated')
        assert restarted.get('/wallets').json()['items'][0]['balance_vnd'] == 879000


def test_retry_after_cannot_be_bypassed_by_manual_sync_and_webhooks(banking):
    db, provider, running, gateway = banking
    with running() as client:
        cid,secret,wallet=connect(client)
        eventually(lambda: client.get('/integrations/sepay').json()['connection']['last_sync_at'])
        provider.rows=[movement(10)]
        provider.failure=(1,429)
        assert webhook(gateway,cid,secret).status_code == 200
        eventually(lambda: client.get('/integrations/sepay').json()['connection']['last_error'])
        with db.connect() as conn:
            due=conn.execute('SELECT next_attempt FROM sync_jobs').fetchone()[0]
        client.post('/integrations/sepay/sync')
        assert webhook(gateway,cid,secret,2).status_code == 200
        with db.connect() as conn:
            # On a busy computer the wait may already be over and a new one started; it must never get shorter.
            assert conn.execute('SELECT next_attempt FROM sync_jobs').fetchone()[0] >= due
        provider.failure=None
        eventually(lambda: client.get('/transactions').json()['total']==1)
        reads=[row[3] for row in provider.observed if row[1].endswith('/transactions')]
        # The first read belongs to connecting the bank; every later one waits for the provider's limit.
        assert len(reads) >= 3 and all(after-before >= .9 for before,after in zip(reads[1:],reads[2:]))


def test_reconciliation_preserves_rows_and_manual_category_on_resync(banking):
    db,provider,running,gateway=banking
    provider.rows=[movement(10)]
    with running() as client:
        cid,secret,wallet=connect(client)
        eventually(lambda: client.get('/transactions').json()['total']==1)
        row=client.get('/transactions').json()['items'][0]
        path='/transactions/'+row['transaction_id']
        assert client.patch(path,json={'category':'shopping','note':'User classification'}).status_code == 200
        assert client.patch(path,json={'amount_vnd':1}).status_code == 409
        assert client.delete(path).status_code == 409
        client.post('/integrations/sepay/sync')
        eventually(lambda: client.get('/integrations/sepay').json()['connection']['last_error'] is None)
        assert client.get(path).json()['category']=='shopping'
        provider.rows=[]
        assert webhook(gateway,cid,secret).status_code == 200
        eventually(lambda: client.get('/integrations/sepay').json()['connection']['last_error'])
        assert client.get(path).json()['note']=='User classification'
        assert client.get('/wallets').json()['items'][0]['balance_status']=='stale'


def test_one_bank_internal_transfer_and_other_owner_cannot_access(banking):
    db,provider,running,gateway=banking
    provider.rows=[movement(10,amount=10000)]
    with running() as client:
        cid,secret,wallet=connect(client)
        eventually(lambda: client.get('/transactions').json()['total']==1)
        row=client.get('/transactions').json()['items'][0]
        assert client.get('/transfers/suggestions').json()['items']==[]
        assert client.patch('/transactions/'+row['transaction_id'],json={'category':'transfer','is_internal_transfer':True}).status_code==200
        assert client.get('/stats').json()['totals']['expense_vnd']==0
        assert len(client.get('/wallets').json()['items'])==1
        assert client.get('/wallets').json()['items'][0]['balance_vnd']==990000
        with httpx.Client(base_url=str(client.base_url),trust_env=False) as other:
            token=other.post('/auth/login',json={'user_id':'other','password':PASSWORD}).json()['access_token']
            other.headers['Authorization']='Bearer '+token
            assert other.get('/wallets').json()['items']==[]
            assert other.get('/transactions/'+row['transaction_id']).status_code==404
            assert other.put('/wallets/'+wallet+'/opening-balance',json={'amount_vnd':0,'as_of':datetime.now(timezone.utc).isoformat()}).status_code==404
