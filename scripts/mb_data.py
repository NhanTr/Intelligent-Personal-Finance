"""Read one verified MB statement and one local SePay wallet. Never open a live API."""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, time
import sqlite3

from scripts import load_statement as mb


@dataclass(frozen=True)
class Entry:
    row: mb.Row
    content: str
    source: str
    label: str | None = None
    confirmed: datetime | None = None
    feedback: tuple[datetime, bool] | None = None
    matched: bool = False


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("Expected an offset in SePay time")
    return dt.astimezone(mb.VN)


def snapshot(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        accounts = db.execute("""SELECT s.user_id, b.wallet_id FROM bank_accounts b
            JOIN sepay_connections s USING(connection_id)
            WHERE b.bank_code='MB' AND b.environment='live' AND s.environment='live'""").fetchall()
        if len(accounts) != 1:
            raise ValueError("Expected exactly one local live MB wallet")
        owner, wallet = accounts[0]
        rows = db.execute("""SELECT d.provider_reference ref, d.provider_content content,
              t.timestamp, t.type, t.amount_vnd, f.category, f.confirmed_at,
              a.is_confirmed_anomaly unusual, a.created_at answered
            FROM transactions t JOIN transaction_details d USING(user_id,transaction_id)
            LEFT JOIN classification_feedback f ON f.user_id=t.user_id AND f.transaction_id=t.transaction_id
              AND f.category=t.category AND f.type=t.type
            LEFT JOIN anomaly_feedback a ON a.user_id=t.user_id AND a.transaction_id=t.transaction_id
              AND a.model_version='v1.1.0'
            WHERE t.user_id=? AND d.wallet_id=? AND d.source='sepay'""", (owner, wallet)).fetchall()
        budget = db.execute("""SELECT essential_expense_vnd+discretionary_expense_vnd,updated_at
            FROM budgets WHERE user_id=?""", (owner,)).fetchone()
        return rows, (budget[0], instant(budget[1])) if budget and budget[0] else None


def reconcile(statement, labels, live):
    events, seen = [], {}
    for item in live:
        key = item["ref"], item["type"], item["amount_vnd"]
        if not item["ref"] or key in seen:
            raise ValueError("Missing or ambiguous MB reference")
        seen[key] = item
    keys = Counter((r.reference, r.kind, r.amount) for r in statement.rows)
    conflicts = 0
    for r in statement.rows:
        key = r.reference, r.kind, r.amount
        if not r.reference or keys[key] > 1:
            raise ValueError("Duplicate or empty statement reference")
        category, preset = labels.get(r.number, (None, False))
        manual = category not in (None, mb.UNKNOWN) and not preset
        source = "manual" if manual else "preset" if preset else "unknown"
        # Manual labels have no timestamps. Simulate same-evening feedback only in development.
        event = Entry(r, mb.bank_line(r, False), source, category if manual else None,
                      datetime.combine(r.moment.date(), time.max, mb.VN) if manual else None)
        item = seen.pop(key, None)
        if item:
            at = instant(item["timestamp"])
            if at.date() != r.moment.date():
                raise ValueError("MB dates disagree")
            event = replace(event, row=replace(r, moment=at), content=item["content"] or "", matched=True)
            if item["category"]:
                conflicts += int(bool(category) and category != item["category"])
                event = replace(event, source="app", label=item["category"], confirmed=instant(item["confirmed_at"]))
            if item["answered"]:
                event = replace(event, feedback=(instant(item["answered"]), bool(item["unusual"])))
        events.append(event)
    if not live or not any(e.matched for e in events):
        raise ValueError("No verified overlap with MB wallet")
    if any(statement.rows[0].moment.date() <= instant(r["timestamp"]).date() <= statement.rows[-1].moment.date()
           for r in seen.values()):
        raise ValueError("Incomplete statement within SePay window")
    return sorted(events, key=lambda e: (e.row.moment, e.row.number)), dict(
        rows=len(events), matched=len(live)-len(seen), outside_statement=len(seen), overrides=conflicts,
        sources=dict(Counter(e.source for e in events)))
