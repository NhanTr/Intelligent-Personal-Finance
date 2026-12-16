"""Browser sessions and Google OIDC. No provider tokens are persisted."""
from datetime import datetime, timedelta
import hmac
import secrets
from typing import Annotated
from uuid import uuid4
from urllib.parse import urlsplit

from authlib.integrations.httpx_client import OAuth2Client
from authlib.jose import JsonWebToken
from authlib.oidc.core import CodeIDToken
import httpx
from fastapi import Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field

from .models import StrictModel, LoginInput, ErrorResponse
from .security import hash_password, token_hash, verify_password
from .repository import public_user

jwt = JsonWebToken(["RS256"])

COOKIE = "somay_session"
FLOW_COOKIE = "somay_oauth"

class PasswordConfirmation(StrictModel):
    password: str = Field(min_length=1, max_length=256, repr=False)

class GoogleProvider:
    """Fixed Google endpoints; Authlib verifies signatures and OIDC claims."""
    def __init__(self, settings):
        self.settings = settings

    def client(self):
        return OAuth2Client(self.settings.google_client_id, self.settings.google_client_secret,
                            redirect_uri=self.settings.app_origin + "/auth/google/callback",
                            scope="openid email profile", code_challenge_method="S256",
                            timeout=15, trust_env=False)

    def authorize(self, state, nonce, verifier):
        with self.client() as client:
            url, _ = client.create_authorization_url(
                "https://accounts.google.com/o/oauth2/v2/auth", state=state,
                nonce=nonce, code_verifier=verifier, prompt="select_account")
            return url

    def exchange(self, code, nonce, verifier):
        with self.client() as client:
            token = client.fetch_token("https://oauth2.googleapis.com/token", code=code,
                                       code_verifier=verifier, grant_type="authorization_code")
        with httpx.Client(timeout=15, trust_env=False) as client:
            response = client.get("https://www.googleapis.com/oauth2/v3/certs")
            response.raise_for_status()
            keys = response.json()
        claims = jwt.decode(token["id_token"], keys, claims_cls=CodeIDToken,
                            claims_options={
                                "iss": {"essential": True, "values": ["https://accounts.google.com", "accounts.google.com"]},
                                "aud": {"essential": True, "value": self.settings.google_client_id},
                                "exp": {"essential": True}, "sub": {"essential": True}},
                            claims_params={"nonce": nonce, "client_id": self.settings.google_client_id,
                                           "access_token": token.get("access_token")})
        claims.validate(leeway=30)
        if claims.get("email_verified") is not True or not claims.get("email") or not claims.get("sub"):
            raise ValueError("Verified Google identity required")
        return dict(claims)


def check_origin(request):
    from .app import ApiError
    if request.headers.get("origin") != request.app.state.settings.app_origin:
        raise ApiError(403, "INVALID_ORIGIN", "Nguồn yêu cầu không hợp lệ.")


def browser_session(request, digest):
    from .app import ApiError
    with request.app.state.db.connect() as conn:
        row = conn.execute("SELECT csrf_token FROM web_sessions WHERE token_hash=?", (digest,)).fetchone()
    if row is None:
        raise ApiError(401, "UNAUTHENTICATED", "Phiên đăng nhập không hợp lệ.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_origin(request)
        if not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""), row[0]):
            raise ApiError(403, "CSRF_INVALID", "Phiên thao tác không hợp lệ. Vui lòng tải lại trang.")
    return row[0]


def register_web_auth(app, current_user, bearer, legacy_login):
    from .app import ApiError
    settings, db = app.state.settings, app.state.db
    secure = settings.app_origin.startswith("https://")
    parsed = urlsplit(settings.app_origin)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
        raise ValueError("FINANCE_APP_ORIGIN must be an HTTP(S) origin")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "testserver"):
        raise ValueError("Public application origin requires HTTPS")
    app.state.google_provider = GoogleProvider(settings)

    def enabled():
        return bool(settings.google_client_id and settings.google_client_secret)

    def personal():
        with db.connect() as conn:
            return conn.execute("SELECT 1 FROM users WHERE demo_dataset_id IS NOT NULL LIMIT 1").fetchone() is None

    def need_google():
        if not enabled():
            raise ApiError(503, "GOOGLE_NOT_CONFIGURED", "Google Login chưa được cấu hình trên máy chủ.")
        if not personal():
            raise ApiError(409, "DEMO_DATABASE", "Dùng bản cá nhân để đăng nhập Google.")

    def set_cookie(response, name, token, age):
        response.set_cookie(name, token, max_age=age, httponly=True, secure=secure, samesite="lax", path="/")
        response.headers["Cache-Control"] = "no-store"

    def issue(user_id, response):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires = app.state.clock.now() + timedelta(hours=8)
        with db.connect() as conn, conn:
            conn.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash(token), user_id, expires.isoformat()))
            conn.execute("INSERT INTO web_sessions VALUES (?,?)", (token_hash(token), csrf))
        set_cookie(response, COOKIE, token, 8*3600)

    def profile(user_id):
        with db.connect() as conn:
            row = conn.execute("SELECT display_name,email,password_enabled FROM user_profiles WHERE user_id=?", (user_id,)).fetchone()
            google = conn.execute("SELECT 1 FROM oauth_identities WHERE provider='google' AND user_id=?", (user_id,)).fetchone()
        return {"display_name": row[0] if row else None, "email": row[1] if row else None,
                "password_enabled": bool(row[2]) if row else True, "google_linked": bool(google)}

    @app.get("/auth/config", operation_id="getAuthConfig", responses={500:{"model":ErrorResponse}})
    def config():
        return {"google_enabled": enabled() and personal(), "mode": "personal" if personal() else "demo"}

    @app.post("/auth/web/login", operation_id="webLogin", responses={401:{"model":ErrorResponse},403:{"model":ErrorResponse},429:{"model":ErrorResponse}})
    def web_login(payload: LoginInput, request: Request, response: Response):
        check_origin(request)
        result = legacy_login(payload, request, Response())
        # Retain only the browser credential, never expose the intermediate bearer.
        with db.connect() as conn, conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(result.access_token),))
        old = request.cookies.get(COOKIE)
        if old:
            with db.connect() as conn, conn:
                conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(old),))
        issue(result.user.user_id, response)
        return {"user": result.user}

    @app.get("/auth/session", operation_id="getWebSession", dependencies=[Depends(bearer)], responses={401:{"model":ErrorResponse}})
    def session(request: Request, owner=Depends(current_user)):
        with db.connect() as conn:
            row=conn.execute("SELECT expires_at FROM sessions WHERE token_hash=?", (owner.session_hash,)).fetchone()
            web=conn.execute("SELECT csrf_token FROM web_sessions WHERE token_hash=?", (owner.session_hash,)).fetchone()
        return {"user":owner.user, "profile":profile(owner.user_id), "expires_at":row[0], "csrf_token":web[0] if web else None}

    def begin(request, user_id=None, session_hash=None):
        need_google()
        origin=request.headers.get("origin")
        if (origin and origin != settings.app_origin) or request.headers.get("sec-fetch-site") == "cross-site":
            raise ApiError(403,"INVALID_ORIGIN","Nguồn yêu cầu không hợp lệ.")
        retry=app.state.login_limiter.admit("google-start",request.client.host if request.client else "unknown")
        if retry:
            raise ApiError(429,"RATE_LIMITED","Vui lòng thử lại sau.",headers={"Retry-After":str(retry)})
        state, browser, nonce, verifier = [secrets.token_urlsafe(32) for _ in range(4)]
        url=app.state.google_provider.authorize(state,nonce,verifier)
        with db.connect() as conn, conn:
            conn.execute("DELETE FROM oauth_flows WHERE expires_at<=?", (app.state.clock.now().isoformat(),))
            conn.execute("INSERT INTO oauth_flows VALUES (?,?,?,?,?,?,?)",(token_hash(state),token_hash(browser),nonce,verifier,
                         (app.state.clock.now()+timedelta(minutes=10)).isoformat(),user_id,session_hash))
        response=RedirectResponse(url,status_code=303)
        set_cookie(response,FLOW_COOKIE,browser,600)
        return response

    @app.get("/auth/google/start",operation_id="startGoogleLogin", responses={503:{"model":ErrorResponse}})
    def start(request:Request):
        return begin(request)

    @app.post("/auth/google/link",operation_id="linkGoogleIdentity",dependencies=[Depends(bearer)],responses={401:{"model":ErrorResponse},409:{"model":ErrorResponse}})
    def link(payload:PasswordConfirmation,request:Request,owner=Depends(current_user)):
        need_google()
        retry=app.state.login_limiter.admit(owner.user_id,request.client.host if request.client else "unknown")
        if retry:
            raise ApiError(429,"RATE_LIMITED","Vui lòng thử lại sau.",headers={"Retry-After":str(retry)})
        with db.connect() as conn:
            row=conn.execute("SELECT password_hash FROM users WHERE user_id=?",(owner.user_id,)).fetchone()
        if not profile(owner.user_id)["password_enabled"] or not verify_password(payload.password,row[0]):
            raise ApiError(401,"INVALID_CREDENTIALS","Thông tin đăng nhập không hợp lệ.")
        redirect=begin(request,owner.user_id,owner.session_hash)
        # Fetch callers receive a URL, avoiding cross-origin fetch to Google.
        from fastapi.responses import JSONResponse
        response=JSONResponse({"authorization_url":redirect.headers["location"]})
        response.headers["set-cookie"]=redirect.headers["set-cookie"]
        return response

    @app.get("/auth/google/callback",operation_id="completeGoogleLogin", responses={400:{"model":ErrorResponse}})
    def callback(request:Request):
        need_google()
        state=request.query_params.get("state","")
        browser=request.cookies.get(FLOW_COOKIE,"")
        with db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            flow=conn.execute("SELECT * FROM oauth_flows WHERE state_hash=?",(token_hash(state),)).fetchone()
            if not flow or not browser or not hmac.compare_digest(flow["browser_hash"],token_hash(browser)) or datetime.fromisoformat(flow["expires_at"])<=app.state.clock.now():
                raise ApiError(400,"OAUTH_STATE_INVALID","Phiên Google đã hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại.")
            conn.execute("DELETE FROM oauth_flows WHERE state_hash=?",(flow["state_hash"],))
        result="failed"
        uid=None
        if not request.query_params.get("error") and request.query_params.get("code"):
            try:
                claims=app.state.google_provider.exchange(request.query_params["code"],flow["nonce"],flow["verifier"])
                if claims.get("email_verified") is not True or not claims.get("sub") or not claims.get("email"):
                    raise ValueError("Invalid identity")
                with db.connect() as conn, conn:
                    conn.execute("BEGIN IMMEDIATE")
                    existing=conn.execute("SELECT user_id FROM oauth_identities WHERE provider='google' AND subject=?",(claims["sub"],)).fetchone()
                    if flow["user_id"]:
                        session=conn.execute("SELECT * FROM sessions WHERE token_hash=? AND user_id=?",(flow["session_hash"],flow["user_id"])).fetchone()
                        if not session or datetime.fromisoformat(session["expires_at"])<=app.state.clock.now():
                            raise ValueError("Link session expired")
                        if token_hash(request.cookies.get(COOKIE,"")) != flow["session_hash"]:
                            raise ValueError("Link browser changed")
                        if existing and existing[0]!=flow["user_id"]:
                            raise ValueError("Identity already linked")
                        uid=flow["user_id"]
                    elif existing:
                        uid=existing[0]
                    else:
                        uid="google-"+uuid4().hex
                        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",(uid,hash_password(secrets.token_urlsafe(48)),app.state.clock.now().isoformat()))
                        conn.execute("INSERT INTO user_profiles(user_id,password_enabled) VALUES (?,0)",(uid,))
                    conn.execute("INSERT INTO oauth_identities(provider,subject,user_id) VALUES ('google',?,?) ON CONFLICT(provider,subject) DO NOTHING",(claims["sub"],uid))
                    conn.execute("INSERT INTO user_profiles(user_id,display_name,email) VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name,email=excluded.email",(uid,str(claims.get("name") or "")[:200],claims["email"]))
                result="linked" if flow["user_id"] else "ok"
            except Exception:
                # OAuth codes, tokens and upstream bodies must never reach logs/UI.
                uid=None
        else:
            result="cancelled"
        response=RedirectResponse(settings.app_origin+"/?auth="+result,status_code=303)
        response.delete_cookie(FLOW_COOKIE,path="/")
        if uid:
            old=request.cookies.get(COOKIE)
            if old:
                with db.connect() as conn, conn:
                    conn.execute("DELETE FROM sessions WHERE token_hash=?",(token_hash(old),))
            issue(uid,response)
        return response
