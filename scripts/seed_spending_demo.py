"""Build a local, disconnected qa_a ledger from a verified MB statement and a read-only SePay snapshot."""
import argparse
from contextlib import closing
from datetime import datetime, time
from getpass import getpass
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from finance_api.db import Database
from finance_api.security import hash_password
from scripts import load_statement as mb
from scripts.mb_data import reconcile, snapshot

USER = "qa_a"


def build(source, statement_path, labels_path, target, password):
    if len(password) < 12:
        raise ValueError("Choose a separate demo password of at least 12 characters.")
    statement = mb.read_statement(statement_path)
    labels = mb.read_labels(labels_path, statement)
    lines, _ = mb.hide_people(statement.rows)
    masked = {r.number: line for r, line in zip(statement.rows, lines, strict=True)}
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        src.row_factory = sqlite3.Row
        src.execute("BEGIN")
        account = src.execute("""SELECT b.wallet_id FROM sepay_connections s JOIN bank_accounts b USING(connection_id)
            WHERE s.user_id=? AND b.bank_code='MB' AND s.environment='live' AND b.environment='live'
            AND s.status='active' AND b.wallet_id IS NOT NULL""", (USER,)).fetchall()
        if len(account) != 1:
            raise ValueError("Expected one connected MB wallet for qa_a")
        originals = src.execute("""SELECT t.*,d.source,d.wallet_id,d.provider_reference,d.needs_review,
            d.classification_source FROM transactions t LEFT JOIN transaction_details d USING(user_id,transaction_id)
            WHERE t.user_id=?""", (USER,)).fetchall()
        custom = src.execute("SELECT * FROM custom_categories WHERE user_id=?", (USER,)).fetchall()
        links = src.execute("SELECT * FROM transaction_categories WHERE user_id=?", (USER,)).fetchall()
        if any(r["source"] == "sepay" and r["wallet_id"] != account[0][0] for r in originals):
            raise ValueError("Unexpected second bank wallet")
        events, stats = reconcile(statement, labels, snapshot(source)[0])
    bank = {(r["provider_reference"], r["type"], r["amount_vnd"]): r for r in originals if r["source"] == "sepay"}
    if len(bank) != stats["matched"] or stats["outside_statement"]:
        raise ValueError("Refresh the statement to cover the whole wallet before building the demo")
    first = statement.rows[0].moment.date()
    last = statement.rows[-1].moment.date()
    opened = datetime.combine(first, time.min, mb.VN).isoformat(timespec="microseconds")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch(exist_ok=False)
    db = Database(target)
    db.initialize()
    with db.connect() as conn, conn:
        conn.execute("""INSERT INTO users(user_id,password_hash,created_at,tracking_start_date,tracking_end_date)
                     VALUES(?,?,?,?,?)""", (USER, hash_password(password), opened, first.isoformat(), last.isoformat()))
        conn.execute("""INSERT INTO user_profiles(user_id,display_name,tracking_mode,dismissed)
                     VALUES(?, 'qa_a · Bản sao MB ngoại tuyến','cash',1)""", (USER,))
        for kind, name, balance in (("cash", "Tiền mặt", 0), ("bank", "MB · Bản sao", statement.opening)):
            conn.execute("""INSERT INTO wallets(wallet_id,user_id,name,kind,bank_code,opening_balance_vnd,opening_at,created_at)
                VALUES(?,?,?,?,?,?,?,?)""", (kind, USER, name, kind, "MB" if kind == "bank" else None, balance, opened, opened))

        def save(tid, stamp, kind, amount, category, source, origin, pending, content=None):
            conn.execute("INSERT INTO transactions VALUES(?,?,?,?,?,?,?,NULL)",
                         (USER, tid, stamp, kind, amount, category, int(category == "transfer")))
            conn.execute("""INSERT INTO transaction_details(user_id,transaction_id,source,wallet_id,
                classification_source,needs_review,provider_content) VALUES(?,?,?,?,?,?,?)""",
                (USER, tid, source, "bank" if source == "sepay" or content else "cash", origin, pending, content))

        for event in events:
            r = event.row
            original = bank.pop((r.reference, r.kind, r.amount), None)
            if bool(original) != event.matched or (
                    original and datetime.fromisoformat(original["timestamp"]) != r.moment):
                raise ValueError("SePay snapshot changed during reconciliation")
            category, origin, pending = event.label or "other", "manual" if event.label else "default", not event.label
            if original and (original["classification_source"] == "manual" or not event.label):
                category, origin, pending = original["category"], original["classification_source"], original["needs_review"]
            if pending and category == "transfer":
                category = "other"
            save(original["transaction_id"] if original else f"mb-{r.number}", r.moment.isoformat(timespec="microseconds"),
                 r.kind, r.amount, category, "sepay" if original else "legacy", origin, pending,
                 masked[r.number] if original else "Sao kê MB · " + masked[r.number])
        for row in originals:
            if row["source"] != "sepay":
                save(row["transaction_id"], row["timestamp"], row["type"], row["amount_vnd"], row["category"],
                     row["source"] or "legacy", row["classification_source"] or "manual", row["needs_review"] or 0)
        conn.executemany("INSERT INTO custom_categories VALUES(?,?,?,?,?,?,?,?,?)", custom)
        conn.executemany("INSERT INTO transaction_categories VALUES(?,?,?)", links)
        total = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        if bank or total != len(originals) + len(events) - stats["matched"] or conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Inconsistent demo ledger")
    return {**stats, "total": total}


def serve_demo(target, port):
    """Serve the disconnected snapshot on loopback without any synchronization workers."""
    import os
    import uvicorn
    from fastapi.responses import JSONResponse
    from finance_api.app import create_app
    from finance_api.flutter_web import mount_flutter

    Database(target).validate()
    with Database(target).connect() as conn:
        users = conn.execute("SELECT user_id, display_name FROM users LEFT JOIN user_profiles USING(user_id)").fetchall()
        if (len(users) != 1 or tuple(users[0]) != (USER, "qa_a · Bản sao MB ngoại tuyến")
                or conn.execute("SELECT 1 FROM sepay_connections").fetchone()):
            raise ValueError("Only the isolated demo database may be served")
    for name in ("FINANCE_SEPAY_KEY", "FINANCE_SEPAY_PUBLIC_URL", "FINANCE_GOOGLE_CLIENT_ID",
                 "FINANCE_GOOGLE_CLIENT_SECRET"):
        os.environ.pop(name, None)
    os.environ["FINANCE_APP_ORIGIN"] = f"http://localhost:{port}"
    app = create_app(target, start_worker=False)

    @app.middleware("http")
    async def preview(request, call_next):
        if request.method not in ("GET", "HEAD") and request.url.path not in (
            "/auth/web/login", "/auth/login", "/auth/logout"
        ):
            return JSONResponse({"error": {"code": "READ_ONLY", "message": "Bản trình diễn chỉ để xem.",
                                           "details": []}}, 403)
        return await call_next(request)

    mount_flutter(app, ROOT / "mobile/build/web")
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("statement", type=Path, nargs="?")
    parser.add_argument("--serve", action="store_true", help="Open an existing isolated demo")
    parser.add_argument("--port", type=int, default=8514)
    parser.add_argument("--source", type=Path, default=ROOT / ".cache/google-live/personal.sqlite3")
    parser.add_argument("--labels", type=Path, default=ROOT / "data/private/nhan-sao-ke.csv")
    parser.add_argument("--target", type=Path, default=ROOT / "data/private/qa-a-drivers.sqlite3")
    args = parser.parse_args()
    if args.serve:
        serve_demo(args.target, args.port)
    elif args.statement:
        print(build(args.source, args.statement, args.labels, args.target, getpass("Mật khẩu riêng cho bản demo: ")))
    else:
        parser.error("Provide an MB statement or --serve.")
