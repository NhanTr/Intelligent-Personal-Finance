"""Health, authentication, descriptive statistics and savings assumptions API."""

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import secrets
import time
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from finance_ml.schema import VN_TZ

from . import CONTRACT_VERSION
from .config import Settings
from .db import Database
from .models import ErrorResponse, Health, LoginInput, LoginResult, User
from .rate_limit import LoginLimiter
from .reporting import InvalidStatsPeriod, OwnedReports
from .reporting_models import BudgetInput, BudgetResult, StatsFilters, StatsResult
from .repository import CurrentUser, public_user
from .security import hash_password, token_hash, verify_password


class Clock(Protocol):
    def now(self) -> datetime: ...
    def monotonic(self) -> float: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def monotonic(self) -> float:
        return time.monotonic()


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *, headers: dict | None = None,
                 details: list | None = None):
        self.status, self.code, self.message, self.headers = status, code, message, headers
        self.details = details


def error_body(code: str, message: str, details: list | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or []}}


def unauthenticated() -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", "Phiên đăng nhập không hợp lệ.",
                    headers={"WWW-Authenticate": "Bearer"})


def current_user(request: Request) -> CurrentUser:
    authorization = request.headers.get("Authorization", "")
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{32,256})", authorization, flags=re.IGNORECASE)
    if not match:
        raise unauthenticated()
    digest = token_hash(match[1])
    with request.app.state.db.connect() as conn:
        row = conn.execute("""SELECT u.*, s.expires_at FROM sessions s JOIN users u ON u.user_id=s.user_id
                            WHERE s.token_hash=?""", (digest,)).fetchone()
    if row is None or datetime.fromisoformat(row["expires_at"]) <= request.app.state.clock.now():
        raise unauthenticated()
    return CurrentUser(public_user(row), digest)


def create_app(db_path: Path | None = None, *, clock: Clock | None = None) -> FastAPI:
    db = Database(db_path if db_path is not None else Settings.from_env().db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.validate()
        # Prepared once, never generated in the unknown-ID login path.
        app.state.dummy_password_hash = hash_password(secrets.token_urlsafe(32))
        yield

    app = FastAPI(title="Intelligent Personal Finance — implemented API", version=CONTRACT_VERSION,
                  lifespan=lifespan, responses={500: {"model": ErrorResponse}})
    app.state.db = db
    app.state.clock = clock or SystemClock()
    app.state.login_limiter = LoginLimiter(app.state.clock.monotonic)

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        return JSONResponse(error_body(exc.code, exc.message, exc.details), status_code=exc.status, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        # Do not serialize Pydantic's input/ctx; they can contain passwords.
        details = [{"field": ".".join(str(v) for v in e["loc"] if v != "body") or "body",
                    "message": "Trường không hợp lệ."} for e in exc.errors()]
        return JSONResponse(error_body("VALIDATION_ERROR", "Dữ liệu không hợp lệ.", details), status_code=422)

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        return JSONResponse(error_body("NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR",
                                       "Không tìm thấy." if exc.status_code == 404 else "Yêu cầu không hợp lệ."),
                            status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception):
        return JSONResponse(error_body("INTERNAL_ERROR", "Lỗi nội bộ dịch vụ."), status_code=500)

    @app.get("/health", response_model=Health, operation_id="getHealth", tags=["Health"])
    def health() -> Health:
        return Health()

    @app.post("/auth/login", response_model=LoginResult, operation_id="login", tags=["Auth"],
              responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse},
                         429: {"model": ErrorResponse, "headers": {"Retry-After": {"schema": {"type": "integer", "minimum": 1}}}}})
    def login(payload: LoginInput, request: Request, response: Response) -> LoginResult:
        ip = request.client.host if request.client else "unknown-peer"
        retry_after = app.state.login_limiter.admit(payload.user_id, ip)
        if retry_after is not None:
            raise ApiError(429, "RATE_LIMITED", "Quá nhiều lượt đăng nhập. Vui lòng thử lại sau.",
                           headers={"Retry-After": str(retry_after)})
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id=?", (payload.user_id,)).fetchone()
        encoded = row["password_hash"] if row else app.state.dummy_password_hash
        valid = verify_password(payload.password, encoded)
        if row is None or not valid:
            raise ApiError(401, "INVALID_CREDENTIALS", "Thông tin đăng nhập không hợp lệ.")
        token = secrets.token_urlsafe(32)
        expires_at = app.state.clock.now() + timedelta(hours=8)
        with db.connect() as conn, conn:
            conn.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash(token), row["user_id"], expires_at.isoformat()))
        response.headers["Cache-Control"] = "no-store"
        return LoginResult(access_token=token, expires_at=expires_at.astimezone(VN_TZ), user=public_user(row))

    # HTTPBearer contributes the security scheme to runtime OpenAPI, while the
    # dependency above owns validation so all failures use the K1 401 envelope.
    from fastapi.security import HTTPBearer
    bearer = HTTPBearer(auto_error=False)

    @app.get("/auth/me", response_model=User, operation_id="getCurrentUser", tags=["Auth"],
             responses={401: {"model": ErrorResponse, "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}}}},
             dependencies=[Depends(bearer)])
    def me(owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> User:
        response.headers["Cache-Control"] = "no-store"
        return owner.user

    @app.post("/auth/logout", status_code=204, operation_id="logout", tags=["Auth"],
              responses={401: {"model": ErrorResponse}}, dependencies=[Depends(bearer)])
    def logout(owner: Annotated[CurrentUser, Depends(current_user)]) -> Response:
        with db.connect() as conn, conn:
            conn.execute("DELETE FROM sessions WHERE token_hash=? AND user_id=?", (owner.session_hash, owner.user_id))
        return Response(status_code=204)

    report_auth_errors = {401: {"model": ErrorResponse, "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}}}}
    report_input_errors = {**report_auth_errors, 422: {"model": ErrorResponse}}

    @app.get("/stats", response_model=StatsResult, operation_id="getStats", tags=["Statistics"],
             responses=report_input_errors, dependencies=[Depends(bearer)])
    def stats(owner: Annotated[CurrentUser, Depends(current_user)],
              filters: Annotated[StatsFilters, Query()], response: Response) -> dict:
        try:
            result = OwnedReports(db, owner).statistics(filters)
        except InvalidStatsPeriod as exc:
            raise ApiError(422, "VALIDATION_ERROR", "Dữ liệu không hợp lệ.",
                           details=[{"field": "start_date", "message": str(exc)}]) from None
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.get("/budget", response_model=BudgetResult, operation_id="getBudget", tags=["Budget"],
             responses=report_auth_errors, dependencies=[Depends(bearer)])
    def get_budget(owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return OwnedReports(db, owner).get_budget()

    @app.put("/budget", response_model=BudgetResult, operation_id="setBudget", tags=["Budget"],
             responses=report_input_errors, dependencies=[Depends(bearer)])
    def set_budget(payload: BudgetInput, owner: Annotated[CurrentUser, Depends(current_user)],
                   response: Response) -> dict:
        result = OwnedReports(db, owner).set_budget(payload, app.state.clock.now())
        response.headers["Cache-Control"] = "no-store"
        return result

    return app
