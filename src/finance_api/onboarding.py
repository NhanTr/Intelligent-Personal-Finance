"""Resumable setup derived from owned wallets, never a client completion claim."""
from typing import Literal
from fastapi import Depends
from .models import StrictModel, ErrorResponse
from .wallets import OwnedWallets

class OnboardingInput(StrictModel):
    tracking_mode: Literal["cash", "bank", "both"] | None = None
    dismissed: bool = False

def register_onboarding(app, current_user, bearer):
    def status(owner):
        with app.state.db.connect() as conn:
            row=conn.execute("SELECT tracking_mode,dismissed FROM user_profiles WHERE user_id=?",(owner.user_id,)).fetchone()
        wallets=OwnedWallets(app.state.db,owner,app.state.clock.now).list()
        mode=row[0] if row else None
        active_wallets=[w for w in wallets if w['active']]
        kinds={w["kind"] for w in active_wallets}
        needed={"cash","bank"} if mode=="both" else {mode} if mode else set()
        complete=bool(mode and needed.issubset(kinds) and all(w["opening_at"] is not None for w in active_wallets))
        next_step = "done" if complete else "choose_mode" if not mode else "setup_wallets"
        if complete and mode in ("bank", "both"):
            connection = app.state.banking.status(owner)["connection"]
            accounts = [a for a in (connection or {}).get("accounts", []) if a["selected"]]
            if not connection or connection["status"] != "active" or not accounts:
                complete, next_step = False, "setup_wallets"
            elif connection['sync_status'] != 'succeeded' or any(not a["last_success_at"] or a["sync_error"] for a in accounts):
                complete, next_step = False, "first_sync"
        return {"tracking_mode":mode,"dismissed":bool(row[1]) if row else False,
                "complete":complete,"next_step":next_step,
                "has_wallets":bool(wallets),
                "steps":[{"id":"choose_mode","complete":bool(mode)},
                         {"id":"setup_wallets","complete":bool(mode and needed.issubset(kinds))},
                         {"id":"opening_balance","complete":bool(active_wallets) and all(w["opening_at"] for w in active_wallets)},
                         {"id":"first_sync","complete":complete if mode in ("bank","both") else True}]}

    @app.get("/onboarding",operation_id="getOnboarding",dependencies=[Depends(bearer)],responses={401:{"model":ErrorResponse}})
    def get(owner=Depends(current_user)):
        return status(owner)

    @app.put("/onboarding",operation_id="saveOnboarding",dependencies=[Depends(bearer)],responses={401:{"model":ErrorResponse}})
    def put(payload:OnboardingInput,owner=Depends(current_user)):
        with app.state.db.connect() as conn,conn:
            conn.execute("INSERT INTO user_profiles(user_id,tracking_mode,dismissed) VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET tracking_mode=excluded.tracking_mode,dismissed=excluded.dismissed",(owner.user_id,payload.tracking_mode,int(payload.dismissed)))
        return status(owner)
