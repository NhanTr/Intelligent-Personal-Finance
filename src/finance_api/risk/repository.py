"""SQL for risk jobs, assessments, alerts and answers. Every read is limited to one owner."""

from __future__ import annotations

from datetime import datetime
import json
from uuid import uuid4

from ..sepay_client import BankingError
from ..wallets import audit, stamp
from .policy import ASK_LEVELS, RiskPolicy

ANSWERS = ("CONFIRMED_LEGITIMATE", "REPORTED_UNAUTHORIZED")
MAX_ATTEMPTS = 6

# A transfer counts as confirmed only when the owner linked both sides or chose the label by hand.
# A keyword rule that wrote "transfer" on its own is not enough to skip the check.
CONFIRMED_TRANSFER = "(d.transfer_id IS NOT NULL OR (t.is_internal_transfer=1 AND d.classification_source='manual'))"

OPEN = "a.status IN ('UNREAD','READ')"
# Answered alerts stay in the history. Open ones disappear when the payment turned out to be harmless.
VISIBLE = f"(NOT {OPEN} OR (s.excluded=0 AND s.risk_level<>'LOW'))"
ALERT_ROWS = """FROM transaction_risk_alerts a
    JOIN transaction_risk_assessments s ON s.assessment_id=a.assessment_id
    JOIN transactions t ON t.user_id=a.user_id AND t.transaction_id=a.transaction_id
    JOIN transaction_details d ON d.user_id=a.user_id AND d.transaction_id=a.transaction_id
    LEFT JOIN wallets w ON w.wallet_id=d.wallet_id"""
ALERT_FIELDS = """SELECT a.alert_id,a.transaction_id,a.status,a.created_at,a.read_at,a.resolved_at,
    t.amount_vnd,t.timestamp,t.category,w.bank_code,w.name AS wallet_name,w.account_number,s.*"""
ORDER = f"""ORDER BY CASE WHEN {OPEN} THEN 0 ELSE 1 END,
    CASE s.risk_level WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 ELSE 2 END, t.timestamp DESC, a.alert_id"""


# Jobs ---------------------------------------------------------------------------

def due_jobs(conn, now: float, limit: int = 200) -> list:
    return conn.execute("""SELECT * FROM transaction_risk_jobs WHERE state='pending' AND next_attempt<=?
        ORDER BY next_attempt,user_id,transaction_id LIMIT ?""", (now, limit)).fetchall()


def finish_job(conn, job) -> None:
    # A change that arrived while scoring raised `requested`, so that job stays and runs again.
    conn.execute("DELETE FROM transaction_risk_jobs WHERE user_id=? AND transaction_id=? AND requested=?",
                 (job["user_id"], job["transaction_id"], job["requested"]))


def delay_job(conn, job, now: float, error: str) -> None:
    attempts = job["attempts"] + 1
    conn.execute("""UPDATE transaction_risk_jobs SET attempts=?,next_attempt=?,last_error=?,state=?
        WHERE user_id=? AND transaction_id=? AND requested=?""",
                 (attempts, now + min(300, 2 ** attempts), error, "failed" if attempts >= MAX_ATTEMPTS else "pending",
                  job["user_id"], job["transaction_id"], job["requested"]))


def request_again(conn, user_id: str, transaction_ids) -> None:
    conn.executemany("""INSERT INTO transaction_risk_jobs(user_id,transaction_id) VALUES (?,?)
        ON CONFLICT(user_id,transaction_id) DO UPDATE SET requested=requested+1,attempts=0,next_attempt=0,state='pending'""",
                     [(user_id, tid) for tid in transaction_ids])


# Assessments --------------------------------------------------------------------

def save_assessment(conn, user_id: str, transaction_id: str, values: dict, now: datetime, policy: RiskPolicy) -> str | None:
    """Store the newest result, keep the previous one in the audit log, and return a new alert's id if one is needed."""
    old = conn.execute("SELECT * FROM transaction_risk_assessments WHERE user_id=? AND transaction_id=?",
                       (user_id, transaction_id)).fetchone()
    moment = stamp(now)
    if old is None:
        row = {"assessment_id": uuid4().hex, "user_id": user_id, "transaction_id": transaction_id,
               "assessed_at": moment, "updated_at": moment, **values}
        conn.execute(f"INSERT INTO transaction_risk_assessments({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                     tuple(row.values()))
        identity = row["assessment_id"]
    else:
        identity = old["assessment_id"]
        values = {**values, "is_history": old["is_history"]}
        before = {key: old[key] for key in values}
        if before != values:
            conn.execute(f"UPDATE transaction_risk_assessments SET {','.join(f'{k}=?' for k in values)},updated_at=? "
                         "WHERE assessment_id=?", (*values.values(), moment, identity))
            audit(conn, user_id, transaction_id, {"risk_assessment": before}, {"risk_assessment": values})
    if values["excluded"] or values["is_history"] or values["risk_level"] == "LOW":
        return None
    alert = uuid4().hex
    created = conn.execute("""INSERT INTO transaction_risk_alerts(alert_id,user_id,transaction_id,assessment_id,status,created_at)
        VALUES (?,?,?,?,'UNREAD',?) ON CONFLICT(user_id,transaction_id) DO NOTHING""",
                           (alert, user_id, transaction_id, identity, moment)).rowcount
    return alert if created else None


# Alerts -------------------------------------------------------------------------

def list_alerts(conn, user_id: str, filters) -> tuple[list, int]:
    where, values = ["a.user_id=?", VISIBLE], [user_id]
    if filters.risk_level:
        where.append("s.risk_level=?")
        values.append(filters.risk_level)
    if filters.status:
        where.append("a.status=?")
        values.append(filters.status)
    condition = " WHERE " + " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) {ALERT_ROWS}{condition}", values).fetchone()[0]
    return conn.execute(f"{ALERT_FIELDS} {ALERT_ROWS}{condition} {ORDER} LIMIT ? OFFSET ?",
                        (*values, filters.limit, filters.offset)).fetchall(), total


def count_alerts(conn, user_id: str) -> list:
    return conn.execute(f"SELECT s.risk_level,a.status,COUNT(*) AS n {ALERT_ROWS} WHERE a.user_id=? AND {OPEN} AND {VISIBLE} "
                        "GROUP BY s.risk_level,a.status", (user_id,)).fetchall()


def pending_alerts(conn, user_id: str, limit: int) -> list:
    levels = ",".join("?" * len(ASK_LEVELS))
    return conn.execute(f"{ALERT_FIELDS} {ALERT_ROWS} WHERE a.user_id=? AND {OPEN} AND {VISIBLE} "
                        f"AND s.risk_level IN ({levels}) {ORDER} LIMIT ?", (user_id, *ASK_LEVELS, limit)).fetchall()


def get_alert(conn, user_id: str, alert_id: str):
    return conn.execute(f"{ALERT_FIELDS} {ALERT_ROWS} WHERE a.user_id=? AND a.alert_id=?", (user_id, alert_id)).fetchone()


def alert_ids(conn, user_id: str) -> dict[str, str]:
    """Transactions already asked about here, so F4 does not ask a second time."""
    return {row["transaction_id"]: row["alert_id"] for row in conn.execute(
        f"SELECT a.transaction_id,a.alert_id {ALERT_ROWS} WHERE a.user_id=? AND {VISIBLE}", (user_id,))}


def mark_read(conn, user_id: str, alert_id: str, now: datetime) -> None:
    conn.execute("UPDATE transaction_risk_alerts SET status='READ',read_at=? WHERE user_id=? AND alert_id=? AND status='UNREAD'",
                 (stamp(now), user_id, alert_id))


def answer(conn, user_id: str, alert, feedback: str, change: bool, now: datetime) -> None:
    if alert["status"] == feedback:
        return
    if alert["status"] in ANSWERS and not change:
        raise BankingError(409, "RISK_ALREADY_ANSWERED", "Bạn đã trả lời khác cho giao dịch này. Chọn Đổi câu trả lời nếu muốn sửa.")
    if alert["status"] not in ANSWERS and (alert["excluded"] or alert["risk_level"] == "LOW"):
        raise BankingError(409, "RISK_ALERT_CLOSED", "Giao dịch này không còn cần xác nhận.")
    moment = stamp(now)
    conn.execute("""INSERT INTO transaction_risk_feedback(feedback_id,user_id,alert_id,transaction_id,feedback_type,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?) ON CONFLICT(alert_id) DO UPDATE SET feedback_type=excluded.feedback_type,updated_at=excluded.updated_at""",
                 (uuid4().hex, user_id, alert["alert_id"], alert["transaction_id"], feedback, moment, moment))
    conn.execute("""UPDATE transaction_risk_alerts SET status=?,read_at=COALESCE(read_at,?),resolved_at=?
        WHERE user_id=? AND alert_id=?""", (feedback, moment, moment, user_id, alert["alert_id"]))
    if alert["status"] in ANSWERS:
        audit(conn, user_id, alert["transaction_id"], {"risk_feedback": alert["status"]}, {"risk_feedback": feedback})


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)
