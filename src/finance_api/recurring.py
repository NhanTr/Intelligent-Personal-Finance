"""Monthly bills found in the owner's ledger, and what the owner said about them."""

from datetime import date, datetime
from typing import Literal

from fastapi import Depends, Response
from pydantic import Field

from finance_ml.recurring import Bill, Decision, Payment, find_bills, similar
from finance_ml.schema import VN_TZ

from .models import CategoryCode, ErrorResponse, StrictModel, TransactionId
from .sepay_client import BankingError


class RecurringBill(StrictModel):
    transaction_id: TransactionId = Field(description="Latest payment; use it to confirm or dismiss the bill.")
    category: CategoryCode
    label: str
    amount_vnd: int = Field(gt=0)
    payments: int = Field(ge=1)
    last_date: date
    next_date: date
    status: Literal["confirmed", "detected", "suggested", "dismissed"]


class RecurringResult(StrictModel):
    as_of_date: date
    items: list[RecurringBill]


class RecurringDecision(StrictModel):
    status: Literal["confirmed", "dismissed"]


def read_payments(conn, user_id: str, until: date | None = None) -> list[Payment]:
    rows = conn.execute("""SELECT t.transaction_id,t.timestamp,t.amount_vnd,t.category,
        CASE WHEN d.source='sepay' AND COALESCE(t.note,'')='' THEN d.provider_content ELSE t.note END AS content
        FROM transactions t LEFT JOIN transaction_details d USING(user_id,transaction_id)
        WHERE t.user_id=? AND t.type='expense' AND t.is_internal_transfer=0""", (user_id,)).fetchall()
    payments = [Payment(row["transaction_id"], datetime.fromisoformat(row["timestamp"]).astimezone(VN_TZ).date(),
                        row["amount_vnd"], row["category"], row["content"] or "") for row in rows]
    return [p for p in payments if until is None or p.day <= until]


def read_decisions(conn, user_id: str) -> list[Decision]:
    return [Decision(row["bill_key"], row["amount_vnd"], bool(row["confirmed"])) for row in conn.execute(
        "SELECT * FROM recurring_decisions WHERE user_id=? ORDER BY decided_at", (user_id,))]


def read_bills(conn, user_id: str, until: date | None = None) -> list[Bill]:
    return find_bills(read_payments(conn, user_id, until), read_decisions(conn, user_id))


def today_for(user, now: datetime) -> date:
    """Demo accounts live in the past: their 'today' is the last day of their own data."""
    return user.demo_context.forecast_as_of_date if user.demo_context else now.astimezone(VN_TZ).date()


def register_recurring(app, current_user, bearer):
    errors = {status: {"model": ErrorResponse} for status in (401, 403, 422)}

    def listing(conn, owner) -> RecurringResult:
        today = today_for(owner.user, app.state.clock.now())
        bills = [bill for bill in read_bills(conn, owner.user_id, today) if bill.active(today)]
        return RecurringResult(as_of_date=today, items=[RecurringBill(
            transaction_id=bill.last.transaction_id, category=bill.last.category, label=bill.last.content.strip(),
            amount_vnd=bill.last.amount, payments=len(bill.payments), last_date=bill.last.day,
            next_date=bill.next_date, status=bill.status) for bill in sorted(bills, key=lambda b: b.next_date)])

    @app.get("/recurring", response_model=RecurringResult, operation_id="listRecurringBills", tags=["ML"],
             responses=errors, dependencies=[Depends(bearer)])
    def list_bills(response: Response, owner=Depends(current_user)) -> RecurringResult:
        response.headers["Cache-Control"] = "no-store"
        with app.state.db.connect() as conn:
            return listing(conn, owner)

    @app.put("/recurring/{transaction_id}", response_model=RecurringResult, operation_id="decideRecurringBill",
             tags=["ML"], responses={**errors, 404: {"model": ErrorResponse}}, dependencies=[Depends(bearer)])
    def decide_bill(transaction_id: TransactionId, payload: RecurringDecision, response: Response,
                    owner=Depends(current_user)) -> RecurringResult:
        response.headers["Cache-Control"] = "no-store"
        with app.state.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            bill = next((bill for bill in read_bills(conn, owner.user_id)
                         if any(p.transaction_id == transaction_id for p in bill.payments)), None)
            if bill is None:
                raise BankingError(404, "NOT_FOUND", "Không tìm thấy khoản định kỳ này.")
            for row in conn.execute("SELECT amount_vnd FROM recurring_decisions WHERE user_id=? AND bill_key=?",
                                    (owner.user_id, bill.key)).fetchall():
                if any(similar(p.amount, row["amount_vnd"]) for p in bill.payments):
                    conn.execute("DELETE FROM recurring_decisions WHERE user_id=? AND bill_key=? AND amount_vnd=?",
                                 (owner.user_id, bill.key, row["amount_vnd"]))
            conn.execute("INSERT INTO recurring_decisions VALUES (?,?,?,?,?)",
                         (owner.user_id, bill.key, bill.last.amount, int(payload.status == "confirmed"),
                          app.state.clock.now().isoformat()))
            return listing(conn, owner)
