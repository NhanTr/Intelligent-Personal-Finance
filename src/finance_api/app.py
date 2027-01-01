"""Authenticated finance HTTP API with persistent ML feedback and safe model fallback."""

from contextlib import asynccontextmanager
import asyncio
from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import re
import secrets
import time
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, Path as PathParameter, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError

from finance_ml.schema import (AnomalyBatchResult, FeedbackRecord, ForecastFeedback, ForecastResult,
                               CANONICAL_CATEGORIES, ESSENTIAL_CATEGORIES, VN_TZ)

from . import CONTRACT_VERSION
from .config import Settings
from .db import Database
from .banking import Banking
from .banking_routes import register_banking
from .sepay_client import BankingError, SePayClient
from .models import (Category, CategoryList, ErrorResponse, Health, ID_PATTERN, LoginInput,
                     LoginResult, Transaction, TransactionCreate, TransactionFilters,
                     TransactionPage, TransactionPatch, User)
from .rate_limit import LoginLimiter
from .reporting import InvalidStatsPeriod, OwnedReports
from .reporting_models import BudgetInput, BudgetResult, StatsFilters, StatsResult
from .repository import CurrentUser, DuplicateTransaction, OwnedTransactions, public_user
from .security import hash_password, token_hash, verify_password
from .ml_models import FeedbackInput, ForecastFeedbackInput, ForecastFilters
from .ml_runtime import load_bundle
from .ml_service import InvalidForecastDate, MlError, OwnedMl, record_daily_forecasts
from .models import TransactionId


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


def validation_details(errors: list[dict]) -> list[dict]:
    # Do not serialize Pydantic input/ctx; they can contain passwords or user data.
    return [{"field": ".".join(str(v) for v in e["loc"] if v != "body") or "body",
             "message": "Trường không hợp lệ."} for e in errors]


CATEGORY_LABELS = {
    "food": "Ăn uống", "transport": "Di chuyển", "housing": "Nhà ở",
    "utilities": "Điện nước", "shopping": "Mua sắm", "entertainment": "Giải trí",
    "health": "Sức khỏe", "education": "Giáo dục", "salary": "Lương",
    "bonus": "Thưởng", "transfer": "Chuyển nội bộ", "other": "Khác",
}


def current_user(request: Request) -> CurrentUser:
    from .web_auth import COOKIE, browser_session
    authorization = request.headers.get("Authorization", "")
    cookie_auth = "Authorization" not in request.headers
    if cookie_auth:
        authorization = "Bearer " + request.cookies.get(COOKIE, "")
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{32,256})", authorization, flags=re.IGNORECASE)
    if not match:
        raise unauthenticated()
    digest = token_hash(match[1])
    with request.app.state.db.connect() as conn:
        row = conn.execute("""SELECT u.*, s.expires_at FROM sessions s JOIN users u ON u.user_id=s.user_id
                            WHERE s.token_hash=?""", (digest,)).fetchone()
    if row is None or datetime.fromisoformat(row["expires_at"]) <= request.app.state.clock.now():
        raise unauthenticated()
    if cookie_auth:
        browser_session(request, digest)
    return CurrentUser(public_user(row), digest)


def create_app(db_path: Path | None = None, *, clock: Clock | None = None,
               model_pointer: Path | None = None, sepay_client=None, sepay_key: str | None = None,
               start_worker: bool = True) -> FastAPI:
    settings = Settings.from_env()
    db = Database(db_path if db_path is not None else settings.db_path)
    pointer = Path(model_pointer) if model_pointer is not None else settings.model_pointer

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.validate()
        from finance_ml.models.categorization import load_categorizer, DEFAULT_POINTER
        if os.environ.get('FINANCE_CLASSIFIER_ENABLED', '1') != '0':
            db.classifier = await run_in_threadpool(load_categorizer, os.environ.get('FINANCE_CLASSIFIER_POINTER', str(DEFAULT_POINTER)))
        # Prepared once, never generated in the unknown-ID login path.
        app.state.dummy_password_hash = hash_password(secrets.token_urlsafe(32))
        app.state.ml_bundle = await run_in_threadpool(load_bundle, pointer)
        from finance_ml.models.personal_forecast import load_personal_forecaster, DEFAULT_POINTER as FORECAST_POINTER
        app.state.forecaster = await run_in_threadpool(
            load_personal_forecaster, os.environ.get('FINANCE_FORECAST_POINTER', str(FORECAST_POINTER)))
        from finance_ml.models.month_outlook import load_month_forecaster, DEFAULT_POINTER as MONTH_POINTER
        app.state.month_forecaster = await run_in_threadpool(
            load_month_forecaster, os.environ.get('FINANCE_MONTH_POINTER', str(MONTH_POINTER)))
        from finance_ml.models.assistant import load_assistant, DEFAULT_POINTER as ASSISTANT_POINTER
        app.state.assistant = await run_in_threadpool(
            load_assistant, os.environ.get('FINANCE_ASSISTANT_POINTER', str(ASSISTANT_POINTER)))
        stop = asyncio.Event()

        async def daily_forecasts():
            while not stop.is_set():
                await run_in_threadpool(record_daily_forecasts, db, app.state.ml_bundle, app.state.forecaster,
                                        app.state.clock.now(), app.state.month_forecaster)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=1800)
                except TimeoutError:
                    pass

        workers = [asyncio.create_task(app.state.banking.run(stop)), asyncio.create_task(daily_forecasts()),
                   asyncio.create_task(app.state.risk.run(stop, settings.risk_alerts))] if start_worker else []
        try:
            yield
        finally:
            stop.set()
            if workers:
                await asyncio.gather(*workers)
            if sepay_client is None:
                app.state.banking.client.close()

    app = FastAPI(title="Intelligent Personal Finance — implemented API", version=CONTRACT_VERSION,
                  lifespan=lifespan, responses={500: {"model": ErrorResponse}})
    original_openapi = app.openapi
    def session_openapi():
        schema = original_openapi()
        schema.setdefault("components", {}).setdefault("securitySchemes", {})["cookieAuth"] = {
            "type": "apiKey", "in": "cookie", "name": "somay_session"}
        for item in schema["paths"].values():
            for operation in item.values():
                if isinstance(operation, dict) and operation.get("security"):
                    operation["security"] = [{"HTTPBearer": []}, {"cookieAuth": []}]
        return schema
    app.openapi = session_openapi
    app.state.settings = settings
    app.state.db = db
    app.state.clock = clock or SystemClock()
    app.state.banking = Banking(db, sepay_client or SePayClient(settings.sepay_environment),
                                sepay_key or settings.sepay_key, app.state.clock.now,
                                settings.sepay_public_url)
    from .risk.notify import provider_from_env
    from .risk.policy import load_policy
    from .risk.service import RiskWorker
    db.risk_enabled = settings.risk_alerts
    app.state.risk = RiskWorker(db, lambda: app.state.ml_bundle, app.state.clock.now,
                                load_policy(settings.risk_policy), provider_from_env())
    app.state.login_limiter = LoginLimiter(app.state.clock.monotonic)

    @app.middleware("http")
    async def private_auth_responses(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/auth/") or request.url.path == "/onboarding":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        return JSONResponse(error_body(exc.code, exc.message, exc.details), status_code=exc.status, headers=exc.headers)

    @app.exception_handler(MlError)
    async def ml_error_handler(request: Request, exc: MlError):
        return JSONResponse(error_body(exc.code, exc.message), status_code=exc.status,
                            headers={"Cache-Control": "no-store"})

    @app.exception_handler(BankingError)
    async def banking_error_handler(request: Request, exc: BankingError):
        return JSONResponse(error_body(exc.code, exc.message), status_code=exc.status,
                            headers={"Cache-Control": "no-store", **(
                                {"Retry-After": str(exc.retry_after)} if exc.retry_after else {})})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(error_body("VALIDATION_ERROR", "Dữ liệu không hợp lệ.",
                                       validation_details(exc.errors())), status_code=422)

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        return JSONResponse(error_body("NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR",
                                       "Không tìm thấy." if exc.status_code == 404 else "Yêu cầu không hợp lệ."),
                            status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception):
        logging.getLogger(__name__).exception("Request failed: %s %s", request.method, request.url.path)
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
        with db.connect() as conn:
            profile = conn.execute("SELECT password_enabled FROM user_profiles WHERE user_id=?", (payload.user_id,)).fetchone()
        if row is None or not valid or (profile and not profile[0]):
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
        response = Response(status_code=204)
        response.delete_cookie("somay_session", path="/")
        return response

    from .web_auth import register_web_auth
    register_web_auth(app, current_user, bearer, login)
    from .onboarding import register_onboarding
    register_onboarding(app, current_user, bearer)

    auth_errors = {401: {"model": ErrorResponse, "headers": {"WWW-Authenticate": {"schema": {"type": "string"}}}}}
    input_errors = {**auth_errors, 422: {"model": ErrorResponse}}
    item_errors = {**input_errors, 404: {"model": ErrorResponse}}

    @app.get("/forecast", response_model=ForecastResult, operation_id="getForecast", tags=["ML"],
             responses=input_errors, dependencies=[Depends(bearer)])
    def forecast(request: Request, owner: Annotated[CurrentUser, Depends(current_user)], response: Response,
                 filters: Annotated[ForecastFilters, Query()]) -> ForecastResult:
        origin = filters.as_of_date if filters.as_of_date is not None else app.state.clock.now().astimezone(VN_TZ).date()
        try:
            result = OwnedMl(db, owner, request.app.state.ml_bundle, request.app.state.forecaster).forecast(
                origin, app.state.clock.now())
        except InvalidForecastDate as exc:
            raise ApiError(422, "VALIDATION_ERROR", "Dữ liệu không hợp lệ.",
                           details=[{"field": "as_of_date", "message": str(exc)}]) from None
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.put("/forecast/feedback", response_model=ForecastFeedback, operation_id="saveForecastFeedback", tags=["ML"],
             responses=item_errors, dependencies=[Depends(bearer)])
    def save_forecast_feedback(payload: ForecastFeedbackInput, request: Request,
                               owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> ForecastFeedback:
        response.headers["Cache-Control"] = "no-store"
        return OwnedMl(db, owner, request.app.state.ml_bundle).save_forecast_feedback(payload, app.state.clock.now())

    @app.get("/anomalies", response_model=AnomalyBatchResult, operation_id="getAnomalies", tags=["ML"],
             responses={**item_errors, 200: {"headers": {"Transaction-Fingerprint": {
                 "description": "Only for exactly one requested and returned ID from the scored snapshot.",
                 "schema": {"type": "string", "pattern": "^[0-9a-f]{64}$"}}}}},
             dependencies=[Depends(bearer)])
    def anomalies(request: Request, owner: Annotated[CurrentUser, Depends(current_user)], response: Response,
                  transaction_id: Annotated[list[TransactionId] | None, Query()] = None) -> AnomalyBatchResult:
        result, fingerprint = OwnedMl(db, owner, request.app.state.ml_bundle).anomalies(transaction_id)
        response.headers["Cache-Control"] = "no-store"
        if fingerprint is not None:
            response.headers["Transaction-Fingerprint"] = fingerprint
        return result

    @app.post("/anomalies/{transaction_id}/feedback", response_model=FeedbackRecord,
              operation_id="saveAnomalyFeedback", tags=["ML"], dependencies=[Depends(bearer)],
              responses={**item_errors, 409: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
    def save_feedback(transaction_id: TransactionId, payload: FeedbackInput, request: Request,
                      owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> FeedbackRecord:
        result = OwnedMl(db, owner, request.app.state.ml_bundle).save_feedback(transaction_id, payload, app.state.clock.now())
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.get("/feedback/export", operation_id="exportFeedback", tags=["ML"], response_class=Response,
             responses={**auth_errors, 200: {"content": {"text/csv": {"schema": {"type": "string"}}},
                 "headers": {"Content-Disposition": {"schema": {"type": "string"}}}}},
             dependencies=[Depends(bearer)])
    def export_feedback(request: Request, owner: Annotated[CurrentUser, Depends(current_user)]) -> Response:
        content = OwnedMl(db, owner, request.app.state.ml_bundle).export_feedback()
        return Response(content, media_type="text/csv", headers={"Cache-Control": "no-store",
                        "Content-Disposition": 'attachment; filename="feedback.csv"'})

    @app.get("/stats", response_model=StatsResult, operation_id="getStats", tags=["Statistics"],
             responses=input_errors, dependencies=[Depends(bearer)])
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
             responses=auth_errors, dependencies=[Depends(bearer)])
    def get_budget(owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return OwnedReports(db, owner).get_budget()

    @app.put("/budget", response_model=BudgetResult, operation_id="setBudget", tags=["Budget"],
             responses=input_errors, dependencies=[Depends(bearer)])
    def set_budget(payload: BudgetInput, owner: Annotated[CurrentUser, Depends(current_user)],
                   response: Response) -> dict:
        result = OwnedReports(db, owner).set_budget(payload, app.state.clock.now())
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.get("/categories", response_model=CategoryList, operation_id="listCategories", tags=["Transactions"],
             responses=auth_errors, dependencies=[Depends(bearer)])
    def categories(owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> CategoryList:
        response.headers["Cache-Control"] = "no-store"
        return CategoryList(items=[Category(code=code, label=CATEGORY_LABELS[code],
                                           is_essential=code in ESSENTIAL_CATEGORIES)
                                   for code in CANONICAL_CATEGORIES])

    @app.get("/transactions", response_model=TransactionPage, operation_id="listTransactions", tags=["Transactions"],
             responses=input_errors, dependencies=[Depends(bearer)])
    def list_transactions(owner: Annotated[CurrentUser, Depends(current_user)],
                          filters: Annotated[TransactionFilters, Query()], response: Response) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return OwnedTransactions(db, owner).list_page(filters)

    @app.post("/transactions", status_code=201, response_model=Transaction, operation_id="createTransaction",
              tags=["Transactions"], responses={**input_errors, 409: {"model": ErrorResponse},
              201: {"headers": {"Location": {"schema": {"type": "string"}}}}}, dependencies=[Depends(bearer)])
    def create_transaction(payload: TransactionCreate, owner: Annotated[CurrentUser, Depends(current_user)],
                           response: Response) -> dict:
        try:
            created = OwnedTransactions(db, owner).create(payload)
        except DuplicateTransaction:
            raise ApiError(409, "DUPLICATE_TRANSACTION", "Mã giao dịch đã tồn tại.") from None
        response.headers["Location"] = f"/transactions/{payload.transaction_id}"
        response.headers["Cache-Control"] = "no-store"
        return created

    @app.get("/transactions/{transaction_id}", response_model=Transaction, operation_id="getTransaction",
             tags=["Transactions"], responses=item_errors, dependencies=[Depends(bearer)])
    def get_transaction(transaction_id: Annotated[str, PathParameter(min_length=1, max_length=128, pattern=ID_PATTERN)],
                        owner: Annotated[CurrentUser, Depends(current_user)], response: Response) -> dict:
        record = OwnedTransactions(db, owner).get(transaction_id)
        if record is None:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy.")
        response.headers["Cache-Control"] = "no-store"
        return record

    @app.patch("/transactions/{transaction_id}", response_model=Transaction, operation_id="updateTransaction",
               tags=["Transactions"], responses=item_errors, dependencies=[Depends(bearer)])
    def patch_transaction(transaction_id: Annotated[str, PathParameter(min_length=1, max_length=128, pattern=ID_PATTERN)],
                          payload: TransactionPatch, owner: Annotated[CurrentUser, Depends(current_user)],
                          response: Response) -> dict:
        try:
            record = OwnedTransactions(db, owner).patch(transaction_id, payload)
        except ValidationError as exc:
            raise ApiError(422, "VALIDATION_ERROR", "Dữ liệu không hợp lệ.",
                           details=validation_details(exc.errors())) from None
        if record is None:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy.")
        response.headers["Cache-Control"] = "no-store"
        return record

    @app.delete("/transactions/{transaction_id}", status_code=204, operation_id="deleteTransaction",
                tags=["Transactions"], responses=item_errors, dependencies=[Depends(bearer)])
    def delete_transaction(transaction_id: Annotated[str, PathParameter(min_length=1, max_length=128, pattern=ID_PATTERN)],
                           owner: Annotated[CurrentUser, Depends(current_user)]) -> Response:
        if not OwnedTransactions(db, owner).delete(transaction_id):
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy.")
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    register_banking(app, current_user, bearer)
    from .categories import register_categories
    register_categories(app, current_user, bearer)
    from .recurring import register_recurring
    register_recurring(app, current_user, bearer)
    from .month_outlook import register_month_outlook
    register_month_outlook(app, current_user, bearer)
    from .advice import register_advice
    register_advice(app, current_user, bearer)
    from .assistant import register_assistant
    register_assistant(app, current_user, bearer)
    from .learning import register_learning
    register_learning(app, current_user, bearer)
    from .classification import register_classification
    register_classification(app, current_user, bearer)
    if settings.risk_alerts:
        from .risk.routes import register_risk
        register_risk(app, current_user, bearer)
    return app
