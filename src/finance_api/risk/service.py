"""Score queued bank payments away from the request and the bank sync, then store what was found.

The order matters: read a snapshot, close the database, run the model and the rules, and only then
take a short write lock. A model error never touches the payment that was already saved.
"""

from __future__ import annotations

import asyncio
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
import logging
import sqlite3
from statistics import median

from starlette.concurrency import run_in_threadpool

from finance_ml.inference.predictor import detect_anomalies
from finance_ml.recurring import find_bills
from finance_ml.schema import VN_TZ

from ..ml_runtime import validate_anomalies
from ..ml_service import history_frame
from ..recurring import read_decisions, read_payments
from . import repository as store
from .notify import NoNotifications, RiskNotice, deliver
from .personalization import Answer, personalize
from .policy import ASK_LEVELS, RiskPolicy
from .rules import Context, evaluate

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Payment:
    transaction_id: str
    at: datetime
    amount: int
    category: str
    bank: bool
    transfer: bool  # confirmed by the owner
    unconfirmed_transfer: bool
    wallet_id: str | None


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    payments: list[Payment]
    frame: object
    answers: list[Answer]
    reported: set[str]
    followed_since: dict[str, str]
    assessed: dict[str, bool]  # transaction -> excluded
    monthly: list
    decisions: list


def read_snapshot(conn: sqlite3.Connection, user_id: str) -> Snapshot:
    conn.execute("BEGIN")
    rows = conn.execute(f"""SELECT t.*,d.wallet_id,COALESCE(d.source,'legacy') AS source,{store.CONFIRMED_TRANSFER} AS confirmed
        FROM transactions t LEFT JOIN transaction_details d USING(user_id,transaction_id)
        WHERE t.user_id=? AND t.type='expense' ORDER BY t.timestamp,t.transaction_id""", (user_id,)).fetchall()
    payments = [Payment(
        r["transaction_id"], datetime.fromisoformat(r["timestamp"]).astimezone(VN_TZ), r["amount_vnd"], r["category"],
        bank=r["source"] == "sepay", transfer=bool(r["is_internal_transfer"]) if r["source"] != "sepay" else bool(r["confirmed"]),
        unconfirmed_transfer=r["source"] == "sepay" and bool(r["is_internal_transfer"]) and not r["confirmed"],
        wallet_id=r["wallet_id"]) for r in rows]
    by_id = {p.transaction_id: p for p in payments}
    feedback = conn.execute("SELECT * FROM transaction_risk_feedback WHERE user_id=?", (user_id,)).fetchall()
    return Snapshot(
        user_id, payments, history_frame(conn, user_id),
        answers=[Answer(by_id[f["transaction_id"]].at, by_id[f["transaction_id"]].amount, by_id[f["transaction_id"]].category,
                        f["feedback_type"] == "CONFIRMED_LEGITIMATE", datetime.fromisoformat(f["updated_at"]))
                 for f in feedback if f["transaction_id"] in by_id],
        reported={f["transaction_id"] for f in feedback if f["feedback_type"] == "REPORTED_UNAUTHORIZED"},
        # The bank wallet is followed from the moment its owner entered a balance. Older payments arrive as history.
        followed_since={r[0]: r[1] for r in conn.execute("""SELECT c.wallet_id,MIN(c.created_at) FROM balance_checkpoints c
            JOIN wallets w USING(wallet_id) WHERE w.user_id=? GROUP BY c.wallet_id""", (user_id,))},
        assessed={r[0]: bool(r[1]) for r in conn.execute(
            "SELECT transaction_id,excluded FROM transaction_risk_assessments WHERE user_id=?", (user_id,))},
        monthly=read_payments(conn, user_id), decisions=read_decisions(conn, user_id))


def score(snapshot: Snapshot, jobs: list, bundle, policy: RiskPolicy) -> tuple[dict[str, dict], set[str]]:
    """Results by transaction, and neighbours whose "many in a row" count may have changed."""
    by_id = {p.transaction_id: p for p in snapshot.payments}
    targets = {job["transaction_id"]: bool(job["is_history"]) for job in jobs if job["transaction_id"] in by_id}
    checked = [tid for tid in targets if not by_id[tid].transfer]
    verdicts, model_version = _model(snapshot, checked, bundle)
    usual = [p for p in snapshot.payments if not p.transfer and p.transaction_id not in snapshot.reported]
    usual_at = [p.at for p in usual]
    bank = [(p.at, p.transaction_id) for p in snapshot.payments if p.bank and not p.transfer]
    window = timedelta(seconds=policy.velocity_seconds)

    results, again = {}, set()
    for tid, history in targets.items():
        payment, verdict = by_id[tid], verdicts.get(tid)
        # Only what happened strictly before this payment may describe "usual".
        earlier = [p.amount for p in usual[:bisect_left(usual_at, payment.at)]]
        upto = bisect_right(bank, (payment.at, tid))
        in_window = upto - bisect_left(bank, (payment.at - window, "")) if not payment.transfer else 0
        context = Context(payment.amount, payment.at, len(earlier), median(earlier) if earlier else None, in_window,
                          verdict.is_anomaly if verdict else None)
        signals = evaluate(context, policy)
        personal = personalize(signals, payment.at, payment.amount, payment.category, snapshot.answers, policy)
        since = snapshot.followed_since.get(payment.wallet_id)
        level = policy.level(personal.adjusted)
        results[tid] = {
            "risk_score": personal.adjusted, "raw_risk_score": personal.raw, "risk_level": level,
            "personalization_applied": int(personal.applied), "personalization_reason": personal.reason,
            "detection_mode": "hybrid" if verdict else "rules_only",
            "anomaly_score": verdict.anomaly_score if verdict else None,
            "anomaly_threshold": verdict.threshold if verdict else None,
            "is_ml_anomaly": int(verdict.is_anomaly) if verdict else None,
            "triggered_rules_json": store.dumps([asdict(s) for s in signals]),
            # Numbers behind the reasons only: no account number and no transfer wording.
            "evidence_json": store.dumps({
                "earlier_payments": len(earlier), "usual_amount_vnd": context.median, "payments_in_window": in_window,
                "monthly_bill": level != "LOW" and _monthly(snapshot, payment)}),
            "reasons_json": store.dumps([s.reason for s in signals if s.status == "triggered"]),
            "model_version": model_version if verdict else None, "risk_policy_version": policy.version,
            "excluded": int(payment.transfer),
            "is_history": int(history or since is None or payment.at < datetime.fromisoformat(since)),
        }
        if snapshot.assessed.get(tid) != payment.transfer:
            last = bisect_right(bank, (payment.at + window, "\uffff"))
            again |= {other for _, other in bank[upto:last] if other in snapshot.assessed}
    return results, again - set(targets)


def _model(snapshot: Snapshot, targets: list[str], bundle) -> tuple[dict, str | None]:
    if not targets:
        return {}, None
    frame = snapshot.frame
    guessed = {p.transaction_id for p in snapshot.payments if p.unconfirmed_transfer}
    if guessed:
        # F4 skips transfers. One that only a keyword called a transfer is still read as spending here.
        frame = frame.copy()
        rows = frame["transaction_id"].isin(guessed)
        frame.loc[rows, "is_internal_transfer"] = False
        frame.loc[rows, "category"] = "other"
    try:
        result = validate_anomalies(detect_anomalies(frame, snapshot.user_id, bundle, targets))
    except Exception as exc:
        logger.warning("Risk check continues without the model: %s", type(exc).__name__)
        return {}, None
    if result.status != "ok":
        logger.info("Risk check uses rules only: model unavailable")
        return {}, None
    return {item.transaction_id: item for item in result.items}, result.model_version


def _monthly(snapshot: Snapshot, payment: Payment) -> bool:
    day: date = payment.at.date()
    bills = find_bills([p for p in snapshot.monthly if p.day <= day], snapshot.decisions)
    return any(bill.recognized and any(p.transaction_id == payment.transaction_id for p in bill.payments) for bill in bills)


class RiskWorker:
    def __init__(self, db, bundle, now, policy: RiskPolicy | None = None, provider=None):
        self.db, self.bundle, self.now = db, bundle, now
        self.policy, self.provider = policy or RiskPolicy(), provider or NoNotifications()

    def resume(self) -> None:
        """After a restart, everything unfinished is due again, and failed checks get a new chance."""
        with self.db.connect() as conn, conn:
            conn.execute("UPDATE transaction_risk_jobs SET state='pending',attempts=0,next_attempt=0")

    def hush(self) -> None:
        """While F4.1 is off, new payments only queue up. They must not all alert when it is switched on."""
        with self.db.connect() as conn, conn:
            conn.execute("UPDATE transaction_risk_jobs SET is_history=1 WHERE is_history=0")

    def tick(self) -> int:
        """Score everything that is due. Returns how many payments were handled."""
        now = self.now()
        with self.db.connect() as conn:
            jobs = store.due_jobs(conn, now.timestamp())
        owners = defaultdict(list)
        for job in jobs:
            owners[job["user_id"]].append(job)
        for user_id, mine in owners.items():
            try:
                notices = self._owner(user_id, mine, now)
            except Exception as exc:
                logger.warning("Risk check will be tried again: %s", type(exc).__name__)
                with self.db.connect() as conn, conn:
                    for job in mine:
                        store.delay_job(conn, job, now.timestamp(), type(exc).__name__)
            else:
                deliver(self.provider, notices)
        return len(jobs)

    def _owner(self, user_id: str, jobs: list, now: datetime) -> list[RiskNotice]:
        with self.db.connect() as conn, conn:
            snapshot = read_snapshot(conn, user_id)
        results, again = score(snapshot, jobs, self.bundle(), self.policy)
        notices = []
        with self.db.connect() as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for job in jobs:
                tid = job["transaction_id"]
                if tid in results and conn.execute("SELECT 1 FROM transactions WHERE user_id=? AND transaction_id=? AND type='expense'",
                                                   (user_id, tid)).fetchone():
                    alert = store.save_assessment(conn, user_id, tid, results[tid], now, self.policy)
                    if alert and results[tid]["risk_level"] in ASK_LEVELS:
                        notices.append(RiskNotice(user_id, alert, results[tid]["risk_level"]))
                store.finish_job(conn, job)
            store.request_again(conn, user_id, again)
        return notices

    async def run(self, stop: asyncio.Event, enabled: bool) -> None:
        if enabled:
            await self._safely(self.resume)
        while not stop.is_set():
            handled = await self._safely(self.tick if enabled else self.hush)
            try:
                await asyncio.wait_for(stop.wait(), timeout=(0.05 if handled else 1) if enabled else 60)
            except TimeoutError:
                pass
        if not enabled:
            await self._safely(self.hush)

    @staticmethod
    async def _safely(action):
        try:
            return await run_in_threadpool(action)
        except sqlite3.OperationalError as exc:
            logger.warning("Risk worker waits for the database: %s", type(exc).__name__)
