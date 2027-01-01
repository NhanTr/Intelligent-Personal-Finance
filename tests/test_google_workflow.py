"""Google workflow, cookie sessions and onboarding use real SQLite."""
from datetime import datetime, timezone
from fastapi.testclient import TestClient
import pytest
from finance_api.app import create_app
from finance_api.db import Database, SCHEMA_VERSION
from finance_api.security import hash_password

@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FINANCE_APP_ORIGIN", "http://testserver")
    db = Database(tmp_path / "personal.sqlite3")
    db.initialize()
    with db.connect() as c, c:
        c.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)", ("alice", hash_password("test-password"), datetime.now(timezone.utc).isoformat()))
    with TestClient(create_app(db.path, start_worker=False)) as client:
        yield db, client

def test_google_missing_configuration_is_explicit(env):
    _, c = env
    assert c.get("/auth/config").json()["google_enabled"] is False
    assert c.get("/auth/google/start", follow_redirects=False).status_code == 503

def test_web_cookie_restores_and_csrf_protects_writes(env):
    _, c = env
    r=c.post("/auth/web/login",json={"user_id":"alice","password":"test-password"},headers={"Origin":"http://testserver"})
    assert r.status_code==200
    assert "access_token" not in r.json()
    assert "httponly" in r.headers["set-cookie"].lower()
    s=c.get("/auth/session").json()
    assert s["user"]["user_id"]=="alice"
    assert c.post("/wallets",json={"name":"Cash"}).status_code==403
    headers={"Origin":"http://testserver","X-CSRF-Token":s["csrf_token"]}
    assert c.post("/wallets",json={"name":"Cash"},headers=headers).status_code==200
    assert c.get("/auth/me",headers={"Authorization":"Bearer wrong"}).status_code==401
    assert c.post("/auth/logout",headers=headers).status_code==204
    assert c.get("/auth/session").status_code==401

def test_onboarding_is_owned_and_resumable(env):
    _, c=env
    t=c.post("/auth/login",json={"user_id":"alice","password":"test-password"}).json()["access_token"]
    h={"Authorization":"Bearer "+t}
    r=c.put("/onboarding",json={"tracking_mode":"bank","dismissed":True},headers=h)
    assert r.status_code==200
    s=c.get("/onboarding",headers=h).json()
    assert s["tracking_mode"]=="bank" and s["dismissed"]
    assert not s["complete"]
    assert c.get("/balances",headers=h).json()["total_vnd"] is None

class FakeGoogle:
    def authorize(self,state,nonce,verifier):
        self.state,self.nonce,self.verifier=state,nonce,verifier
        return "https://accounts.google.com/o/oauth2/v2/auth?state="+state
    def exchange(self,code,nonce,verifier):
        assert nonce==self.nonce and verifier==self.verifier
        return {"sub":code,"email":"person@example.com","email_verified":True,"name":"Test Person"}

@pytest.fixture
def google(tmp_path,monkeypatch):
    monkeypatch.setenv("FINANCE_APP_ORIGIN","http://testserver")
    monkeypatch.setenv("FINANCE_GOOGLE_CLIENT_ID","test-client")
    monkeypatch.setenv("FINANCE_GOOGLE_CLIENT_SECRET","test-secret")
    db=Database(tmp_path/"google.sqlite3");db.initialize()
    with TestClient(create_app(db.path,start_worker=False)) as c:
        provider=FakeGoogle();c.app.state.google_provider=provider
        yield db,c,provider

def google_login(c,provider,subject="subject-a"):
    assert c.get("/auth/google/start",follow_redirects=False).status_code==303
    return c.get("/auth/google/callback",params={"state":provider.state,"code":subject},follow_redirects=False)

def test_google_new_returning_user_and_replay(google):
    db,c,p=google
    assert google_login(c,p).status_code==303
    session=c.get("/auth/session").json()
    uid=session["user"]["user_id"]
    assert uid.startswith("google-") and session["profile"]["google_linked"]
    assert session["profile"]["password_enabled"] is False
    assert c.get("/auth/google/callback",params={"state":p.state,"code":"subject-a"}).status_code==400
    assert google_login(c,p).status_code==303
    assert c.get("/auth/session").json()["user"]["user_id"]==uid
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM users").fetchone()[0]==1
        assert conn.execute("SELECT count(*) FROM oauth_flows").fetchone()[0]==0

def test_google_cancel_bad_state_browser_and_expiry(google):
    db,c,p=google
    c.get("/auth/google/start",follow_redirects=False)
    assert c.get("/auth/google/callback",params={"state":"wrong","code":"a"}).status_code==400
    saved=c.cookies.get("somay_oauth");c.cookies.clear()
    assert c.get("/auth/google/callback",params={"state":p.state,"code":"a"}).status_code==400
    c.cookies.set("somay_oauth",saved)
    r=c.get("/auth/google/callback",params={"state":p.state,"error":"access_denied"},follow_redirects=False)
    assert r.headers["location"].endswith("auth=cancelled")
    c.get("/auth/google/start",follow_redirects=False)
    with db.connect() as conn,conn:
        conn.execute("UPDATE oauth_flows SET expires_at='2000-01-01T00:00:00+00:00'")
    assert c.get("/auth/google/callback",params={"state":p.state,"code":"a"}).status_code==400
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM users").fetchone()[0]==0

def test_link_google_keeps_owner_and_rejects_other_owner(google):
    db,c,p=google
    with db.connect() as conn,conn:
        for uid in ['old','other']:
            conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",(uid,hash_password('test-password'),datetime.now(timezone.utc).isoformat()))
    for uid in ['old','other']:
        c.post('/auth/web/login',json={'user_id':uid,'password':'test-password'},headers={'Origin':'http://testserver'})
        session=c.get('/auth/session').json()
        h={'Origin':'http://testserver','X-CSRF-Token':session['csrf_token']}
        if uid=='old':
            wallet=c.post('/wallets',json={'name':'Existing'},headers=h).json()['wallet_id']
        r=c.post('/auth/google/link',json={'password':'test-password'},headers=h)
        assert r.status_code==200
        r=c.get('/auth/google/callback',params={'state':p.state,'code':'same-sub'},follow_redirects=False)
        assert r.headers['location'].endswith('auth=linked' if uid=='old' else 'auth=failed')
        assert c.get('/auth/session').json()['user']['user_id']==uid
    google_login(c,p,'same-sub')
    assert c.get('/auth/session').json()['user']['user_id']=='old'
    assert c.get('/wallets').json()['items'][0]['wallet_id']==wallet

def test_same_email_never_merges_google_subjects(google):
    db,c,p=google
    google_login(c,p,'one');one=c.get('/auth/session').json()['user']['user_id']
    google_login(c,p,'two');two=c.get('/auth/session').json()['user']['user_id']
    assert one!=two

def test_bank_only_total_and_setup_sync_state(env):
    db,c=env
    from finance_api.repository import CurrentUser,public_user
    from finance_api.wallets import OwnedWallets
    with db.connect() as conn,conn:
        user=public_user(conn.execute("SELECT * FROM users WHERE user_id='alice'").fetchone())
        conn.execute("INSERT INTO wallets(wallet_id,user_id,name,kind,created_at,opening_balance_vnd,opening_at) VALUES ('bank-test','alice','Bank','bank','2026-01-01',1000,'2026-01-01T00:00:00+07:00')")
        conn.execute("INSERT INTO balance_checkpoints VALUES ('check','bank-test',1000,'2026-01-01T00:00:00+07:00','start','2026-01-01')")
    result=OwnedWallets(db,CurrentUser(user,'unused')).balances()
    assert result['total_vnd']==1000 and result['cash_vnd'] is None


def test_google_provider_verifies_signed_claims(monkeypatch):
    import time
    from types import SimpleNamespace
    from authlib.jose import JsonWebKey
    from finance_api.web_auth import GoogleProvider,jwt
    private=JsonWebKey.generate_key('RSA',2048,{'kid':'test'},is_private=True)
    public=private.as_dict(is_private=False)
    values={'iss':'https://accounts.google.com','aud':'client','sub':'subject','iat':int(time.time()),'exp':int(time.time())+300,'nonce':'nonce','email':'a@example.com','email_verified':True}
    class FakeOAuth:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def fetch_token(self,*args,**kwargs):return {'id_token':jwt.encode({'alg':'RS256','kid':'test'},values,private).decode()}
    class FakeHttp:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def get(self,*args):return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'keys':[public]})
    provider=GoogleProvider(SimpleNamespace(google_client_id='client'))
    monkeypatch.setattr(provider,'client',lambda:FakeOAuth())
    monkeypatch.setattr('finance_api.web_auth.httpx.Client',FakeHttp)
    assert provider.exchange('code','nonce','verifier')['sub']=='subject'
    for key,bad in [('aud','other'),('iss','https://evil.example'),('nonce','wrong'),('exp',1),('email_verified',False)]:
        old=values[key];values[key]=bad
        with pytest.raises(Exception):provider.exchange('code','nonce','verifier')
        values[key]=old


def test_v2_migration_preserves_rows_and_backups(tmp_path):
    import sqlite3
    from finance_api.db import MIGRATION_1,MIGRATION_2
    path=tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as c:
        for statement in (*MIGRATION_1,*MIGRATION_2):c.execute(statement)
        c.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('old','keep','now')")
        c.execute('PRAGMA user_version=2')
    db=Database(path);db.initialize();db.initialize();db.validate()
    with db.connect() as c:
        assert c.execute('SELECT password_hash FROM users').fetchone()[0]=='keep'
        assert c.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
    assert len(list(tmp_path.glob('old.sqlite3.v2-*.bak')))==1


def test_cookie_relogin_revokes_old_session_and_origin(env):
    _, c = env
    payload = {"user_id": "alice", "password": "test-password"}
    headers = {"Origin": "http://testserver"}
    assert c.post("/auth/web/login", json=payload, headers=headers).status_code == 200
    old = c.cookies.get("somay_session")
    session = c.get("/auth/session")
    assert session.headers["cache-control"] == "no-store"
    csrf = session.json()["csrf_token"]
    assert c.post("/wallets", json={"name": "No"}, headers={"Origin": "https://evil.example", "X-CSRF-Token": csrf}).status_code == 403
    assert c.post("/auth/web/login", json=payload, headers=headers).status_code == 200
    assert c.get("/auth/me", headers={"Authorization": "Bearer " + old}).status_code == 401


def test_google_link_rejects_changed_browser_session(google):
    db, c, provider = google
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)", ("old", hash_password("test-password"), datetime.now(timezone.utc).isoformat()))
    origin = {"Origin": "http://testserver"}
    assert c.post("/auth/web/login", json={"user_id": "old", "password": "test-password"}, headers=origin).status_code == 200
    csrf = c.get("/auth/session").json()["csrf_token"]
    assert c.post("/auth/google/link", json={"password": "test-password"}, headers=origin | {"X-CSRF-Token": csrf}).status_code == 200
    c.cookies.delete("somay_session")
    r = c.get("/auth/google/callback", params={"state": provider.state, "code": "foreign"}, follow_redirects=False)
    assert r.headers["location"].endswith("auth=failed")
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM oauth_identities").fetchone()[0] == 0


def test_skip_before_choosing_mode_does_not_choose_for_user(env):
    _, c = env
    token = c.post('/auth/login', json={'user_id':'alice','password':'test-password'}).json()['access_token']
    headers = {'Authorization':'Bearer '+token}
    r = c.put('/onboarding', json={'dismissed':True}, headers=headers)
    assert r.status_code == 200
    assert r.json()['tracking_mode'] is None
    assert r.json()['dismissed'] and not r.json()['complete']
    assert not r.json()['has_wallets']
    assert r.json()['steps'][0] == {'id':'choose_mode','complete':False}
