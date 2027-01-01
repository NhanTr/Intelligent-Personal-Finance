"""Session-bound wallet/settings endpoints and signature-bound public webhook."""

from typing import Annotated

from fastapi import Depends, Request, Response
from finance_ml.schema import VN_TZ

from .banking_models import (AccountSelection, CategoryRuleInput, ConnectionInput, OpeningBalance,
                             PublicUrl, TrackingInput, TransferInput, WalletInput,
                             Wallet, WalletList, Balances, ConnectionResult, SavedConnection,
                             RotatedSecret, QueuedSync, TransferSuggestions, LinkedTransfer)
from .repository import CurrentUser
from .sepay_client import BankingError
from .wallets import OwnedWallets, normalize


def register_banking(app, current_user, bearer):
    Owner = Annotated[CurrentUser, Depends(current_user)]
    dependencies = [Depends(bearer)]
    from fastapi import APIRouter
    from .models import ErrorResponse
    router = APIRouter(responses={code: {"model": ErrorResponse} for code in (401,404,409,422,502,503)})

    @app.middleware("http")
    async def no_store(request: Request, call_next):
        response = await call_next(request)
        if request.url.path != "/health":
            response.headers["Cache-Control"] = "no-store"
        return response

    def wallets(owner):
        return OwnedWallets(app.state.db, owner, app.state.clock.now)

    @router.get("/wallets", dependencies=dependencies, operation_id="listWallets", response_model=WalletList)
    def list_wallets(owner: Owner):
        return {"items": wallets(owner).list()}

    @router.post("/wallets", dependencies=dependencies, operation_id="createCashWallet", response_model=Wallet)
    def create_wallet(payload: WalletInput, owner: Owner):
        return wallets(owner).create_cash(payload.name)

    @router.put("/wallets/{wallet_id}/opening-balance", dependencies=dependencies, operation_id="setOpeningBalance", response_model=Wallet)
    def opening_balance(wallet_id: str, payload: OpeningBalance, owner: Owner):
        return wallets(owner).opening(wallet_id, payload)

    @router.get("/wallets/{wallet_id}/checkpoints", dependencies=dependencies, operation_id="listBalanceCheckpoints")
    def checkpoints(wallet_id: str, owner: Owner):
        with app.state.db.connect() as conn:
            rows = conn.execute("""SELECT c.* FROM balance_checkpoints c JOIN wallets w USING(wallet_id)
                WHERE w.user_id=? AND w.wallet_id=? ORDER BY c.as_of DESC,c.created_at DESC""", (owner.user_id, wallet_id))
            return {"items": [dict(r) for r in rows]}

    @router.get("/balances", dependencies=dependencies, operation_id="getBalances", response_model=Balances)
    def balances(owner: Owner):
        return wallets(owner).balances()

    @router.get("/integrations/sepay", dependencies=dependencies, operation_id="getSepayConnection", response_model=ConnectionResult)
    def connection(owner: Owner):
        return app.state.banking.status(owner)

    @router.put("/integrations/sepay", dependencies=dependencies, operation_id="saveSepayConnection", response_model=SavedConnection)
    def save_connection(payload: ConnectionInput, owner: Owner):
        return app.state.banking.save(owner, payload.api_token)

    @router.post('/integrations/sepay/refresh-accounts', dependencies=dependencies, operation_id='refreshSepayAccounts', response_model=ConnectionResult)
    def refresh_accounts(owner: Owner):
        return app.state.banking.refresh_accounts(owner)

    @router.post("/integrations/sepay/accounts", dependencies=dependencies, operation_id="selectSepayAccounts", response_model=ConnectionResult)
    def select_accounts(payload: AccountSelection, owner: Owner):
        return app.state.banking.select(owner, payload.account_ids)

    @router.post("/integrations/sepay/sync", dependencies=dependencies, operation_id="syncSepay", response_model=QueuedSync)
    def sync(owner: Owner):
        return app.state.banking.queue(owner)

    @router.post("/integrations/sepay/rotate-secret", dependencies=dependencies, operation_id="rotateSepaySecret", response_model=RotatedSecret)
    def rotate(owner: Owner):
        return app.state.banking.rotate(owner)

    @router.post("/integrations/sepay/webhook-url", dependencies=dependencies, operation_id="setSepayWebhookUrl", response_model=ConnectionResult)
    def public_url(payload: PublicUrl, owner: Owner):
        return app.state.banking.url(owner, payload.url)

    @router.delete("/integrations/sepay", dependencies=dependencies, status_code=204, operation_id="disconnectSepay")
    def disconnect(owner: Owner):
        app.state.banking.disconnect(owner)
        return Response(status_code=204)

    @app.post("/webhooks/sepay/{connection_id}", operation_id="receiveSepayWebhook")
    async def receive(connection_id: str, request: Request):
        raw = bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw) > 65536:
                raise BankingError(413, "WEBHOOK_TOO_LARGE", "Webhook vượt giới hạn dữ liệu.")
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(app.state.banking.receive, connection_id, bytes(raw),
                                      request.headers.get("X-SePay-Signature"), request.headers.get("X-SePay-Timestamp"))

    @router.get("/category-rules", dependencies=dependencies, operation_id="listCategoryRules")
    def rules(owner: Owner):
        with app.state.db.connect() as conn:
            return {"items": [dict(r) for r in conn.execute("SELECT * FROM category_rules WHERE user_id=? ORDER BY keyword", (owner.user_id,))]}

    def save_rule(payload, owner, rule_id=None):
        from uuid import uuid4
        from .categories import resolve_custom, compatible
        import sqlite3
        keyword = normalize(payload.keyword)
        if len(keyword) < 2:
            raise BankingError(422, 'INVALID_RULE', 'Từ khóa cần ít nhất hai ký tự.')
        with app.state.db.connect() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            if rule_id and not conn.execute('SELECT 1 FROM category_rules WHERE user_id=? AND rule_id=?', (owner.user_id,rule_id)).fetchone():
                raise BankingError(404, 'NOT_FOUND', 'Không tìm thấy quy tắc.')
            if payload.custom_category_id:
                if payload.type is None or resolve_custom(conn, owner.user_id, payload.custom_category_id, payload.type) != payload.category:
                    raise BankingError(422, 'INVALID_RULE', 'Chọn đúng chiều Thu/Chi và nhóm của danh mục.')
            if payload.category == 'transfer' or (payload.type and not compatible(payload.category, payload.type)):
                raise BankingError(422, 'INVALID_RULE', 'Quy tắc cần danh mục phù hợp với chiều Thu/Chi.')
            existing = conn.execute('SELECT rule_id FROM category_rules WHERE user_id=? AND keyword=? AND type IS ?', (owner.user_id,keyword,payload.type)).fetchone()
            if existing and existing['rule_id'] != rule_id:
                raise BankingError(409, 'DUPLICATE_RULE', 'Quy tắc đã tồn tại. Mở quy tắc để chỉnh sửa.')
            rid = rule_id or uuid4().hex
            if rule_id:
                conn.execute('UPDATE category_rules SET keyword=?,category=?,type=?,custom_category_id=? WHERE rule_id=? AND user_id=?',
                    (keyword,payload.category,payload.type,payload.custom_category_id,rid,owner.user_id))
            else:
                conn.execute('INSERT INTO category_rules(rule_id,user_id,keyword,category,type,custom_category_id) VALUES (?,?,?,?,?,?)',
                    (rid,owner.user_id,keyword,payload.category,payload.type,payload.custom_category_id))
        from .classification import settle_pending
        settle_pending(app.state.db, owner.user_id)
        return {'rule_id':rid, 'keyword':keyword, 'category':payload.category, 'type':payload.type, 'custom_category_id':payload.custom_category_id}

    @router.post('/category-rules', dependencies=dependencies, operation_id='createCategoryRule', status_code=201)
    def create_rule(payload: CategoryRuleInput, owner: Owner):
        return save_rule(payload, owner)

    @router.patch('/category-rules/{rule_id}', dependencies=dependencies, operation_id='updateCategoryRule')
    def update_rule(rule_id: str, payload: CategoryRuleInput, owner: Owner):
        return save_rule(payload, owner, rule_id)

    @router.delete("/category-rules/{rule_id}", dependencies=dependencies, operation_id="deleteCategoryRule", status_code=204)
    def delete_rule(rule_id: str, owner: Owner):
        with app.state.db.connect() as conn, conn:
            if not conn.execute("DELETE FROM category_rules WHERE user_id=? AND rule_id=?", (owner.user_id, rule_id)).rowcount:
                raise BankingError(404, "NOT_FOUND", "Không tìm thấy quy tắc.")
        return Response(status_code=204)

    @router.get("/transfers/suggestions", dependencies=dependencies, operation_id="suggestTransfers", response_model=TransferSuggestions)
    def suggestions(owner: Owner):
        return {"items": wallets(owner).suggestions()}

    @router.post("/transfers", dependencies=dependencies, operation_id="linkTransfer", response_model=LinkedTransfer)
    def link(payload: TransferInput, owner: Owner):
        return wallets(owner).link(payload)

    @router.delete("/transfers/{transfer_id}", dependencies=dependencies, status_code=204, operation_id="unlinkTransfer")
    def unlink(transfer_id: str, owner: Owner):
        wallets(owner).unlink(transfer_id)
        return Response(status_code=204)

    @router.put("/tracking-window", dependencies=dependencies, operation_id="confirmTrackingWindow")
    def tracking(payload: TrackingInput, owner: Owner):
        if payload.end_date > app.state.clock.now().astimezone(VN_TZ).date().isoformat():
            raise BankingError(422, "INVALID_TRACKING_WINDOW", "Chỉ xác nhận lịch sử đến hôm nay.")
        if owner.user.demo_context is not None:
            raise BankingError(409, "DEMO_ACCOUNT", "Khoảng dữ liệu demo được cố định theo bộ dữ liệu mẫu.")
        with app.state.db.connect() as conn, conn:
            conn.execute("UPDATE users SET tracking_start_date=?,tracking_end_date=? WHERE user_id=?", (payload.start_date, payload.end_date, owner.user_id))
        return {"start_date": payload.start_date, "end_date": payload.end_date, "confirmed": True}

    app.include_router(router)
