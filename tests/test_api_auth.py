"""Runtime auth/owner checks against real SQLite and the merged K1 contract."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import sys
from unittest.mock import Mock

from fastapi.testclient import TestClient
import jsonschema
import pytest
import yaml

from finance_api.app import create_app
from finance_api.db import Database
from finance_api.rate_limit import LoginLimiter
from finance_api.repository import CurrentUser, OwnedTransactions, public_user
from finance_api.security import hash_password, token_hash, verify_password
from finance_api.seed import seed_demo


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/demo/k1_demo_manifest.json"
CONTRACT = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))


class FakeClock:
    def __init__(self):
        self.instant = datetime(2026, 12, 2, 5, tzinfo=timezone.utc)
        self.ticks = 1000.0

    def now(self):
        return self.instant

    def monotonic(self):
        return self.ticks

    def advance(self, seconds):
        self.instant += timedelta(seconds=seconds)
        self.ticks += seconds


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("auth-template") / "template.sqlite3")
    db.initialize()
    assert seed_demo(db, MANIFEST) == 1191
    return db


@pytest.fixture
def db(tmp_path, template_db):
    path = tmp_path / "finance.sqlite3"
    shutil.copyfile(template_db.path, path)
    return Database(path)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def client(db, clock):
    with TestClient(create_app(db.path, clock=clock)) as client:
        yield client


def login(client, user_id="user_001", password="demo", **kwargs):
    return client.post("/auth/login", json={"user_id": user_id, "password": password}, **kwargs)


def bearer(result):
    return {"Authorization": "Bearer " + result.json()["access_token"]}


def assert_schema(response, schema):
    jsonschema.Draft202012Validator({"$ref": f"#/components/schemas/{schema}", **CONTRACT},
                                  format_checker=jsonschema.FormatChecker()).validate(response.json())


def test_health_and_only_implemented_operations(client):
    response = client.get("/health")
    assert response.json() == {"status": "ok", "contract_version": "0.18.0"}
    assert_schema(response, "Health")
    spec = client.get("/openapi.json").json()
    assert set(spec["paths"]) == set(CONTRACT["paths"])
    assert "/transactions/import" not in spec["paths"]
    assert client.post("/assistant/ask", json={}).status_code == 404
    for document in (spec, CONTRACT):
        assert document["info"]["version"] == "0.18.0"
        assert "/assistant/ask" not in document["paths"]
        assert not {"Ask", "AssistantReply", "QuestionReport", "QuestionMonth"} & document["components"]["schemas"].keys()
    for path in spec["paths"]:
        for method, operation in spec["paths"][path].items():
            assert operation["operationId"] == CONTRACT["paths"][path][method]["operationId"]
            if path not in ("/health", "/auth/login", "/auth/config", "/auth/web/login", "/auth/google/start", "/auth/google/callback") and not path.startswith("/webhooks/"):
                assert operation["security"]
    assert spec["paths"]["/auth/me"]["get"]["security"]
    assert spec["paths"]["/auth/logout"]["post"]["security"]
    assert not spec["paths"]["/auth/login"]["post"].get("security")


def test_serve_web_preserves_api_routing(db, tmp_path, monkeypatch):
    from finance_api.__main__ import main

    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("Flutter app", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", [
        "finance_api", "--db-path", str(db.path), "serve", "--web-dir", str(web),
    ])

    run = Mock()
    monkeypatch.setattr("uvicorn.run", run)
    assert main() == 0
    run.assert_called_once()
    app = run.call_args.args[0]
    with TestClient(app) as client:
        assert client.get("/").text == "Flutter app"
        assert client.head("/index.html").status_code == 200
        assert client.get("/missing.js").status_code == 404
        assert client.post("/assistant/ask", json={}).status_code == 404
        assert client.post("/health").status_code == 405
        assert client.get("/health").status_code == 200
        assert login(client).status_code == 200


@pytest.mark.parametrize("uid", ["user_001", "user_002", "user_003"])
def test_login_me_and_verified_demo_metadata(client, clock, uid):
    response = login(client, uid)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert_schema(response, "LoginResult")
    assert datetime.fromisoformat(response.json()["expires_at"]) == clock.now() + timedelta(hours=8)
    me = client.get("/auth/me", headers=bearer(response))
    assert me.status_code == 200
    assert_schema(me, "User")
    assert me.json() == response.json()["user"] == {
        "user_id": uid,
        "tracking_window": {"start_date": "2026-01-01", "end_date": "2026-08-21"},
        "demo_context": {"dataset_id": "k1_synthetic_three_users", "dataset_version": "1.0.0",
                         "forecast_as_of_date": "2026-08-21"},
    }


def test_password_and_token_storage(db, client):
    response = login(client)
    token = response.json()["access_token"]
    with db.connect() as conn:
        passwords = [r[0] for r in conn.execute("SELECT password_hash FROM users")]
        hashes = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
    assert len(set(passwords)) == 3
    assert all(p.startswith("scrypt$16384$8$1$") and verify_password("demo", p) for p in passwords)
    assert hashes == [token_hash(token)]
    assert token.encode() not in db.path.read_bytes()
    assert hash_password("demo") != passwords[0]


def test_wrong_password_unknown_id_equal_body_and_work(client, monkeypatch):
    import finance_api.app as module
    calls = []
    real = module.verify_password

    def spy(password, encoded):
        calls.append(encoded)
        return real(password, encoded)

    monkeypatch.setattr(module, "verify_password", spy)
    wrong = login(client, password="wrong")
    missing = login(client, user_id="missing", password="wrong")
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json() == {"error": {"code": "INVALID_CREDENTIALS",
        "message": "Thông tin đăng nhập không hợp lệ.", "details": []}}
    assert_schema(wrong, "ErrorResponse")
    assert len(calls) == 2
    assert all(v.split("$")[:4] == ["scrypt", "16384", "8", "1"] for v in calls)
    assert calls[1] == client.app.state.dummy_password_hash


@pytest.mark.parametrize("payload", [
    {}, {"user_id": "user_001"}, {"user_id": "user_001", "password": 123},
    {"user_id": True, "password": "demo"}, {"user_id": "bad id", "password": "demo"},
    {"user_id": "a" * 129, "password": "demo"}, {"user_id": "user_001", "password": ""},
    {"user_id": "user_001", "password": "p" * 257},
    {"user_id": "user_001", "password": "demo", "owner": "user_002"},
])
def test_invalid_login_schema(client, payload):
    response = client.post("/auth/login", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert_schema(response, "ErrorResponse")
    assert "input" not in response.text


def test_validation_never_echoes_secret_or_counts_bad_requests(client):
    for _ in range(7):
        response = client.post("/auth/login", json={"user_id": "user_001", "password": "secret-value", "extra": "private"})
        assert response.status_code == 422
        assert "secret-value" not in response.text and "private" not in response.text
    assert login(client).status_code == 200
    assert client.post("/auth/login", content="{broken", headers={"Content-Type": "application/json"}).status_code == 422


def test_invalid_unicode_password_is_validation_error(client):
    response = client.post("/auth/login", content=b'{"user_id":"user_001","password":"\\ud800"}',
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("authorization", [None, "", "Basic bad", "Bearer invalid", "Bearer " + "x" * 43, "Bearer " + "x" * 300])
@pytest.mark.parametrize("path", ["/auth/me", "/auth/logout"])
def test_invalid_token_uses_auth_401(client, authorization, path):
    headers = {} if authorization is None else {"Authorization": authorization}
    response = client.request("GET" if path.endswith("me") else "POST", path, headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert_schema(response, "ErrorResponse")


def test_expiry_exact_boundary_and_logout_only_current_session(client, clock):
    first, second = login(client), login(client)
    assert client.post("/auth/logout", headers=bearer(first)).content == b""
    assert client.post("/auth/logout", headers=bearer(first)).status_code == 401
    assert client.get("/auth/me", headers=bearer(first)).status_code == 401
    clock.advance(8 * 3600 - 0.001)
    assert client.get("/auth/me", headers=bearer(second)).status_code == 200
    clock.advance(0.001)
    assert client.get("/auth/me", headers=bearer(second)).status_code == 401


def test_sessions_persist_and_owner_cannot_be_selected(client, db, clock):
    first, second = login(client), login(client, "user_002")
    headers = {**bearer(first), "X-User-ID": "user_002"}
    assert client.get("/auth/me?user_id=user_002", headers=headers).json()["user_id"] == "user_001"
    assert client.post("/auth/logout", headers=headers).status_code == 204
    with TestClient(create_app(db.path, clock=clock)) as restarted:
        assert restarted.get("/auth/me", headers=bearer(second)).json()["user_id"] == "user_002"
        assert restarted.get("/auth/me", headers=bearer(first)).status_code == 401
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM transactions").fetchone()[0] == 1191


def test_non_demo_user_null_metadata(db, client, clock):
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                     ("plain", hash_password("pw"), clock.now().isoformat()))
    response = login(client, "plain", "pw")
    assert response.status_code == 200
    assert response.json()["user"] == {"user_id": "plain", "tracking_window": None, "demo_context": None}
    assert_schema(response, "LoginResult")


def test_rate_limit_success_counts_forwarding_ignored_and_block_does_not_extend(client, clock, monkeypatch):
    for _ in range(5):
        assert login(client).status_code == 200
    import finance_api.app as module
    monkeypatch.setattr(module, "verify_password", lambda *a: pytest.fail("blocked login must not hash"))
    blocked = login(client, headers={"X-Forwarded-For": "203.0.113.10", "Forwarded": "for=203.0.113.11"})
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "60"
    assert_schema(blocked, "ErrorResponse")
    clock.advance(59.1)
    assert login(client).headers["retry-after"] == "1"
    clock.advance(0.9)
    monkeypatch.undo()
    assert login(client).status_code == 200


def test_ip_limit_and_unknown_id_same_pair_policy(client, clock):
    for uid in range(6):
        for _ in range(5):
            assert login(client, f"missing_{uid}").status_code == 401
    assert login(client, "fresh_id").status_code == 429
    clock.advance(60)
    assert login(client, "fresh_id").status_code == 401


def test_peer_ip_is_independent(db, clock):
    app = create_app(db.path, clock=clock)
    with TestClient(app, client=("192.0.2.1", 1234)) as first:
        for _ in range(5):
            assert login(first).status_code == 200
        assert login(first).status_code == 429
        with TestClient(app, client=("192.0.2.2", 1234)) as second:
            assert login(second).status_code == 200


def test_atomic_limiter_concurrency_and_later_of_both_windows():
    limiter = LoginLimiter()
    with ThreadPoolExecutor(max_workers=16) as pool:
        replies = list(pool.map(lambda _: limiter.admit("same", "peer", 100.0), range(50)))
    assert replies.count(None) == 5
    assert all(r in (None, 60) for r in replies)
    # Fill the pair later than the IP: Retry-After must respect both limits.
    limiter = LoginLimiter()
    for i in range(25):
        assert limiter.admit(f"other_{i}", "peer", 100.0) is None
    for _ in range(5):
        assert limiter.admit("same", "peer", 110.0) is None
    assert limiter.admit("same", "peer", 120.1) == 50
    assert limiter.admit("new", "peer", 160.0) is None
    assert limiter.admit("same", "peer", 170.0) is None


def test_concurrent_http_login_limits(client):
    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(lambda _: login(client, password="wrong").status_code, range(12)))
    assert replies.count(401) == 5 and replies.count(429) == 7


def test_owner_scoped_storage_same_ids_and_cascade(db, client):
    contexts = []
    for uid in ("user_001", "user_002"):
        result = login(client, uid)
        with db.connect() as conn, conn:
            user = public_user(conn.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone())
            conn.execute("INSERT INTO transactions VALUES (?, 'shared', '2026-01-01T12:00:00.000000+07:00', 'expense', 100, 'food', 0, ?)", (uid, uid))
            conn.execute("INSERT INTO anomaly_feedback VALUES (?, 'shared', 'v1.0.0', 1, '2026-01-01T12:00:00+07:00')", (uid,))
        contexts.append(CurrentUser(user, token_hash(result.json()["access_token"])))
    first, second = [OwnedTransactions(db, context) for context in contexts]
    assert first.get("shared")["note"] == "user_001"
    assert second.get("shared")["note"] == "user_002"
    assert first.update_note("shared", "changed")
    assert second.get("shared")["note"] == "user_002"
    with db.connect() as conn:
        foreign_id = conn.execute("SELECT transaction_id FROM transactions WHERE user_id='user_002' AND transaction_id!='shared' LIMIT 1").fetchone()[0]
    assert first.get(foreign_id) is None
    assert not first.update_note(foreign_id, "attack") and not first.delete(foreign_id)
    assert second.get(foreign_id) is not None
    assert first.delete("shared") and first.get("shared") is None
    assert second.get("shared") is not None
    with db.connect() as conn:
        assert [r[0] for r in conn.execute("SELECT user_id FROM anomaly_feedback")] == ["user_002"]


def test_internal_errors_redacted(db, clock, monkeypatch):
    import finance_api.app as module
    app = create_app(db.path, clock=clock)
    with TestClient(app, raise_server_exceptions=False) as client:
        def broken(row):
            raise RuntimeError("password-private token-private C:/private/db.sqlite3")
        monkeypatch.setattr(module, "public_user", broken)
        response = login(client)
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "private" not in response.text and "Traceback" not in response.text
        assert_schema(response, "ErrorResponse")


def test_startup_requires_initialized_supported_database(tmp_path):
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(ValueError, match="init-db"):
        with TestClient(create_app(missing)):
            pass
    assert not missing.exists()
    db = Database(tmp_path / "new.sqlite3")
    db.initialize()
    with db.connect() as conn:
        conn.execute("PRAGMA user_version=999")
    with pytest.raises(ValueError, match="Unsupported"):
        with TestClient(create_app(db.path)):
            pass
    with pytest.raises(ValueError, match="newer"):
        db.initialize()
