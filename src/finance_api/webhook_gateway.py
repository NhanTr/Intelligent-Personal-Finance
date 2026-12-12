"""Minimal public surface; no UI, login, data APIs or OpenAPI behind the tunnel."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .banking import Banking
from .config import Settings
from .db import Database
from .sepay_client import BankingError


def create_gateway(db_path):
    settings = Settings.from_env()
    db = Database(db_path)
    db.validate()
    # Receipt needs only encrypted credentials and SQLite; no provider client/worker.
    banking = Banking(db, None, settings.sepay_key)
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.exception_handler(BankingError)
    async def banking_error(request, exc):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message, "details": []}}, status_code=exc.status)

    @app.post("/webhooks/sepay/{connection_id}")
    async def receive(connection_id: str, request: Request):
        raw = bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw) > 65536:
                raise BankingError(413, "WEBHOOK_TOO_LARGE", "Webhook vượt giới hạn dữ liệu.")
        return await run_in_threadpool(banking.receive, connection_id, bytes(raw),
                                      request.headers.get("X-SePay-Signature"), request.headers.get("X-SePay-Timestamp"))
    return app
