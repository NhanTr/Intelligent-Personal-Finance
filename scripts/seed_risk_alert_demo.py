"""DEMO MODE for F4.1: a made-up bank in a separate database, scored by the real app.

Forty-five days of spending arrive through the same bank sync, database, model and rules as real
payments; only the bank is a double, and it never contacts SePay. Nothing here forces a score: the
table printed at the end is what the app decided.

    uv run python scripts/seed_risk_alert_demo.py --reset --serve       # build, then open http://localhost:8509
    uv run python scripts/seed_risk_alert_demo.py --pay 20000000 --time 00:03   # second window: a new payment arrives
    uv run python scripts/seed_risk_alert_demo.py --pay 60000 --times 5         # five payments in a row
"""

from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime, time, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
from shutil import copyfile
import sqlite3
import sys
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

USER, PASSWORD, NAME = "ruiro", "ruiro", "DEMO MODE"
TOKEN = "demo-bank-token-not-real"  # opens nothing outside this script
ACCOUNT = str(uuid5(NAMESPACE_URL, "somay-risk-demo-account"))
NUMBER = "0000000509"
VN = timezone(timedelta(hours=7))
DAYS = 45
DAYTIME = ((8, 10, 75_000, "AN UONG BUOI SANG"), (12, 15, 100_000, "AN UONG BUOI TRUA"), (18, 40, 130_000, "AN UONG BUOI TOI"))
LATE_MEAL = 440_000  # scenario 4: a group dinner after midnight, always about the same amount
LATE_DAYS = (13, 11, 9, 7, 5, 3)  # days ago; the owner confirms the first five


class DemoBank:
    """Answers like the SePay client, from a JSON file that `--pay` adds to."""

    environment = "sandbox"

    def __init__(self, path: Path):
        self.path = path

    def rows(self) -> list[dict]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []

    def add(self, at: datetime, amount: int, text: str) -> None:
        rows = self.rows()
        rows.append({
            "id": str(uuid5(NAMESPACE_URL, f"{at.isoformat()}|{amount}|{text}|{len(rows)}")), "bank_account_id": ACCOUNT,
            "transfer_type": "out", "amount_in": 0, "amount_out": amount, "transaction_date": at.isoformat(),
            "transaction_content": text, "accumulated": 0, "reference_number": None})
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        draft.replace(self.path)  # the server never reads half a file

    def accounts(self, token: str) -> list[dict]:
        return [{"id": ACCOUNT, "bank_code": "Ngân hàng mô phỏng", "account_number": NUMBER, "account_name": NAME}]

    def transactions(self, token: str, account_id: str, start: str, end: str):
        yield from self.rows()


class Clock:
    def __init__(self, value: datetime):
        self.value = value

    def now(self) -> datetime:
        return self.value

    def monotonic(self) -> float:
        return self.value.timestamp()


def story(now: datetime) -> list[tuple[datetime, int, str, str]]:
    """(moment, amount, wording, scenario), oldest first and nothing later than now."""
    def moment(days_ago: int, hour: int, minute: int) -> datetime:
        return datetime.combine(now.date() - timedelta(days=days_ago), time(hour, minute), VN)

    rows = [(moment(day, hour, minute), amount + (day * 7 % 5) * 3_000, text, "")
            for day in range(DAYS, 0, -1) for hour, minute, amount, text in DAYTIME]
    rows += [(moment(day, 0, 30), LATE_MEAL + index * 5_000, "AN UONG KHUYA", "4") for index, day in enumerate(LATE_DAYS)]
    rows += [(moment(2, 15, minute), 60_000, "CAFE", "3") for minute in range(5)]
    rows.append((moment(1, 14, 0), 50_000, "CAFE", "1"))
    night = moment(0, 0, 3)
    rows.append((night if night < now else moment(1, 0, 3), 20_000_000, "CHUYEN TIEN", "2"))
    return sorted(rows)


def build(folder: Path, now: datetime) -> list[tuple]:
    """Replay the story day by day, so every score only uses what was known that day."""
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient
    from finance_api.app import create_app
    from finance_api.db import Database
    from finance_api.security import hash_password

    key = Fernet.generate_key().decode()
    (folder / "demo.key").write_text(key, encoding="ascii")  # protects nothing but the made-up token
    bank, db = DemoBank(folder / "bank.json"), Database(folder / "risk-demo.sqlite3")
    opened = datetime.combine(now.date() - timedelta(days=DAYS + 1), time(20), VN)
    clock = Clock(opened)
    db.initialize()
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)", (USER, hash_password(PASSWORD), opened.isoformat()))
        conn.execute("INSERT INTO user_profiles(user_id,display_name) VALUES (?,?)", (USER, NAME))
    app = create_app(db.path, clock=clock, sepay_client=bank, sepay_key=key, start_worker=False)
    rows, scored = story(now), []
    with TestClient(app) as client:
        headers = {}

        def call(method: str, path: str, **body):
            nonlocal headers
            reply = client.request(method, path, headers=headers, json=body or None)
            if reply.status_code == 401:
                login = client.post("/auth/login", json={"user_id": USER, "password": PASSWORD})
                login.raise_for_status()
                headers = {"Authorization": "Bearer " + login.json()["access_token"]}
                reply = client.request(method, path, headers=headers, json=body or None)
            if reply.is_error:
                raise RuntimeError(f"{method} {path}: {reply.status_code} {reply.text[:300]}")
            return reply.json() if reply.content else None

        call("PUT", "/onboarding", tracking_mode="bank")
        call("PUT", "/integrations/sepay", api_token=TOKEN)
        wallet = call("POST", "/integrations/sepay/accounts", account_ids=[ACCOUNT])["connection"]["accounts"][0]["wallet_id"]
        call("PUT", f"/wallets/{wallet}/opening-balance", amount_vnd=80_000_000, as_of=(opened - timedelta(minutes=5)).isoformat())
        for day in sorted({row[0].date() for row in rows}):
            for at, amount, text, scenario in (row for row in rows if row[0].date() == day):
                bank.add(at, amount, text)
                scored.append((at, amount, scenario, "sepay-" + bank.rows()[-1]["id"]))
            clock.value = min(datetime.combine(day, time(21), VN), now)
            call("POST", "/integrations/sepay/sync")
            app.state.banking.tick()
            while app.state.risk.tick():
                pass
            for alert in call("GET", "/risk-alerts")["items"]:
                # The owner knows the first five late meals and says so the same evening.
                if alert["status"] == "UNREAD" and alert["transaction_id"] in [s[3] for s in scored if s[2] == "4"][:5]:
                    call("POST", f"/risk-alerts/{alert['alert_id']}/feedback", feedback_type="CONFIRMED_LEGITIMATE")
        return [(*row[:3], call("GET", f"/transactions/{row[3]}/risk")["assessment"]) for row in scored if row[2]]


def report(results: list[tuple]) -> None:
    titles = {"1": "Ban ngày bình thường", "2": "20 triệu lúc 00:03", "3": "Năm khoản trong 5 phút", "4": "Thói quen ăn khuya"}
    print("DEMO MODE: ngân hàng là giả lập, điểm do ứng dụng tự tính với mô hình đã lưu.")
    for at, amount, scenario, result in sorted(results, key=lambda r: (r[2], r[0])):
        fired = "+".join(r["code"] for r in result["rules"] if r["status"] == "triggered") or "-"
        habit = f", điểm gốc {result['raw_risk_score']}" if result["personalization_applied"] else ""
        print(f"  {scenario}. {titles[scenario]:<24} {at:%d/%m %H:%M} {amount:>12,} đ  {result['risk_score']:>3}/100 "
              f"{result['risk_level']:<8} {fired} ({result['detection_mode']}{habit})")


def pay(folder: Path, port: int, amount: int, clock: str | None, count: int, text: str) -> None:
    """Add payments to the made-up bank, then announce them with a signed webhook like SePay does."""
    import httpx
    from finance_api.sepay_client import SecretStore

    now = datetime.now(VN)
    last = datetime.combine(now.date(), time.fromisoformat(clock), VN) if clock else now.replace(microsecond=0)
    if last > now:
        raise SystemExit(f"{clock} hôm nay chưa tới, hãy chọn giờ đã qua.")
    bank = DemoBank(folder / "bank.json")
    for index in range(count):
        bank.add(last - timedelta(seconds=30 * (count - 1 - index)), amount, text)
    with closing(sqlite3.connect(folder / "risk-demo.sqlite3")) as conn:
        cid, cipher = conn.execute("SELECT connection_id,secret_cipher FROM sepay_connections").fetchone()
    secret = SecretStore((folder / "demo.key").read_text(encoding="ascii")).decrypt(cipher)
    body = json.dumps({"id": len(bank.rows()), "gateway": "DEMO", "transactionDate": last.strftime("%Y-%m-%d %H:%M:%S"),
                       "accountNumber": NUMBER, "transferType": "out", "transferAmount": amount}).encode()
    stamp = str(int(now.timestamp()))
    signature = "sha256=" + hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    try:
        httpx.post(f"http://127.0.0.1:{port}/webhooks/sepay/{cid}", content=body, timeout=10, headers={
            "X-SePay-Signature": signature, "X-SePay-Timestamp": stamp}).raise_for_status()
    except httpx.ConnectError:
        raise SystemExit("Máy chủ demo chưa chạy. Mở cửa sổ khác và chạy lệnh có --serve trước.") from None
    print(f"Đã gửi {count} giao dịch {amount:,} đ lúc {last:%H:%M}. Ứng dụng đang mở sẽ tự cập nhật trong khoảng 15 giây.")


def ours(database: Path) -> bool:
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        return [row[0] for row in conn.execute("SELECT user_id FROM users")] == [USER]


def main() -> None:
    parser = ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", type=Path, default=ROOT / "data/runtime/risk-demo")
    parser.add_argument("--reset", action="store_true", help="rebuild the demo up to now")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8509)
    parser.add_argument("--web-dir", type=Path, default=ROOT / "mobile/build/web")
    parser.add_argument("--pay", type=int, metavar="VND", help="send a new payment to the running demo")
    parser.add_argument("--time", metavar="HH:MM", help="with --pay: when it happened today (default: now)")
    parser.add_argument("--times", type=int, default=1, help="with --pay: how many, 30 seconds apart")
    parser.add_argument("--text", default="CHUYEN TIEN", help="with --pay: the bank's wording")
    args = parser.parse_args()
    folder = args.folder.resolve()
    database = folder / "risk-demo.sqlite3"
    if database.exists() and not ours(database):
        parser.error("This database was not made by this script; it is left untouched.")
    if args.pay:
        if not database.exists():
            parser.error("Build the demo first: --reset --serve")
        return pay(folder, args.port, args.pay, args.time, args.times, args.text)
    if args.serve and not (args.web_dir / "index.html").is_file():
        parser.error("Build Flutter Web first: cd mobile && flutter build web --release --no-web-resources-cdn")
    if args.reset:
        for name in ("risk-demo.sqlite3", "risk-demo.sqlite3-wal", "risk-demo.sqlite3-shm", "bank.json", "demo.key"):
            (folder / name).unlink(missing_ok=True)
    if database.exists():
        print("Dùng lại dữ liệu demo đã có, không thêm gì. Thêm --reset để dựng lại.", flush=True)
    else:
        print("Đang dựng 45 ngày giao dịch mô phỏng…", flush=True)
        # Build in a temporary folder first, so an interrupted run never leaves half a demo behind.
        with TemporaryDirectory(ignore_cleanup_errors=True) as draft:
            results = build(Path(draft), datetime.now(VN))
            folder.mkdir(parents=True, exist_ok=True)
            for name in ("bank.json", "demo.key"):
                copyfile(Path(draft) / name, folder / name)
            with closing(sqlite3.connect(Path(draft) / database.name)) as old, closing(sqlite3.connect(database)) as new:
                old.backup(new)
        report(results)
    if not args.serve:
        return
    os.environ["FINANCE_APP_ORIGIN"] = f"http://localhost:{args.port}"
    from fastapi.staticfiles import StaticFiles
    import uvicorn
    from finance_api.app import create_app
    app = create_app(database, sepay_client=DemoBank(folder / "bank.json"), sepay_key=(folder / "demo.key").read_text(encoding="ascii"))
    app.mount("/", StaticFiles(directory=args.web_dir.resolve(), html=True))
    print(f"Mở http://localhost:{args.port} · tên đăng nhập {USER} · mật khẩu {PASSWORD} · {NAME}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
