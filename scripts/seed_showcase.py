"""Build a separate database with one simulated person for the presentation, then optionally serve it.

Four full months up to today are entered day by day through the real API with a simulated clock:
the person types what they bought, corrects wrong categories and answers alerts. So every number the
app shows about "learning" is really computed by the app. The spending itself is made up, and the
account name always says so. It never opens or changes any other database.

    uv run python scripts/seed_showcase.py --serve
"""

from argparse import ArgumentParser
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

USER, NAME = "trinhdien", "Dữ liệu mô phỏng"
VN = timezone(timedelta(hours=7))
MONTHS = 4
OPENING = 12_000_000
# (what the person types, true category, usual amount, how often on a weekday, on a weekend day)
EVERYDAY = (
    ("Phở sáng", "food", 45_000, 0.35, 0.3), ("Bánh mì", "food", 25_000, 0.35, 0.15),
    ("Cơm trưa văn phòng", "food", 55_000, 0.75, 0.0), ("Cà phê", "food", 39_000, 0.45, 0.4),
    ("Đi chợ", "food", 160_000, 0.25, 0.55), ("Trà sữa", "food", 48_000, 0.12, 0.25),
    ("Ăn tối với bạn", "food", 240_000, 0.05, 0.3), ("Đổ xăng", "transport", 80_000, 0.14, 0.14),
    ("Gửi xe", "transport", 10_000, 0.4, 0.2), ("Đặt xe công nghệ", "transport", 65_000, 0.12, 0.2),
    ("Xem phim", "entertainment", 130_000, 0.02, 0.2), ("Mua quần áo", "shopping", 380_000, 0.02, 0.09),
    ("Đồ dùng gia đình", "shopping", 150_000, 0.04, 0.12), ("Mua thuốc", "health", 90_000, 0.03, 0.03),
)
# (wording, category, day of the month, amount, spread)
MONTHLY = (
    ("Tiền thuê nhà", "housing", 3, 3_200_000, 0.0), ("Tiền điện nước", "utilities", 12, 520_000, 0.08),
    ("Cước internet", "utilities", 15, 220_000, 0.0), ("Gói xem phim tháng", "entertainment", 20, 108_000, 0.0),
)
# Places visited once or twice: wording the app has not seen, so it still has to ask sometimes.
PLACES = (("Quán", "food"), ("Tiệm bánh", "food"), ("Shop", "shopping"), ("Nhà sách", "shopping"))
OWNERS = ("Hoa", "Minh", "Bà Tư", "Phương", "Hải", "Cô Ba", "Tâm", "Lộc", "Thảo", "Đức", "Ngọc", "Bình")
INCOME = ("Lương tháng", "salary", 5, 14_500_000)
BUDGET = {"monthly_income_vnd": 14_500_000, "essential_expense_vnd": 9_000_000, "discretionary_expense_vnd": 4_500_000,
          "target_vnd": 30_000_000, "current_savings_vnd": 8_000_000}
# A written story: in the last finished month everyday spending grows from the second week on.
SPLURGE_FROM, SPLURGE = 8, 1.5


class Clock:
    """The day being replayed."""

    def __init__(self):
        self.value = datetime.now(VN)

    def now(self):
        return self.value

    def monotonic(self):
        return self.value.timestamp()


def first_day(today: date) -> date:
    month = today.year * 12 + today.month - 1 - MONTHS
    return date(month // 12, month % 12 + 1, 1)


def splurge(day: date, today: date) -> float:
    last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    return SPLURGE if day.replace(day=1) == last_month and day.day >= SPLURGE_FROM else 1


def purchases(today: date, seed: int) -> list[tuple[datetime, str, str, str, int]]:
    """(moment, wording, type, true category, amount), oldest first; nothing later than today."""
    rng, rows, day = np.random.default_rng(seed), [], first_day(today)
    while day <= today:
        weekend = day.weekday() >= 5
        names = [(name, category, max(5_000, round(amount * splurge(day, today) * rng.lognormal(0, 0.22), -3)))
                 for name, category, amount, weekday_rate, weekend_rate in EVERYDAY
                 if rng.random() < (weekend_rate if weekend else weekday_rate)]
        if rng.random() < 0.3:
            place, category = PLACES[int(rng.integers(len(PLACES)))]
            names.append((f"{place} {OWNERS[int(rng.integers(len(OWNERS)))]}", category, round(90_000 * rng.lognormal(0, 0.5), -3)))
        for index, (name, category, amount) in enumerate(names):
            rows.append((datetime.combine(day, time(7 + index % 14, int(rng.integers(0, 60))), VN), name, "expense", category, int(amount)))
        for name, category, due, amount, spread in MONTHLY:
            if day.day == due:
                rows.append((datetime.combine(day, time(8, 30), VN), name, "expense", category,
                             int(round(amount * (1 + rng.uniform(-spread, spread)), -3))))
        if day.day == INCOME[2]:
            rows.append((datetime.combine(day, time(9), VN), INCOME[0], "income", INCOME[1], INCOME[3]))
        day += timedelta(days=1)
    # Something unusual to look at, a new monthly payment to confirm, and two purchases left unsorted.
    for back, name, category, amount in ((3, "Sửa xe máy", "transport", 1_850_000), (45, "Mua tủ lạnh", "shopping", 5_400_000),
                                         (38, "Phí phòng tập", "health", 400_000), (8, "Phí phòng tập", "health", 450_000),
                                         (1, "Chuyển cho Lan", "food", 185_000), (0, "Shop Minh Anh", "shopping", 265_000)):
        rows.append((datetime.combine(today - timedelta(days=back), time(7, 5), VN), name, "expense", category, amount))
    return sorted(rows)


class Person:
    """Uses the app like its owner would: types, corrects and answers."""

    def __init__(self, client, clock, password, user=USER):
        self.client, self.clock, self.password, self.user, self.headers = client, clock, password, user, {}
        self.answered: set[str] = set()

    def call(self, method, path, expected=200, **options):
        reply = self.client.request(method, path, headers=self.headers, **options)
        if reply.status_code == 401:  # the session ended in simulated time
            login = self.client.post("/auth/login", json={"user_id": self.user, "password": self.password})
            login.raise_for_status()
            self.headers = {"Authorization": "Bearer " + login.json()["access_token"]}
            reply = self.client.request(method, path, headers=self.headers, **options)
        if reply.status_code != expected:
            raise RuntimeError(f"{method} {path}: {reply.status_code} {reply.text[:300]}")
        return reply

    def record(self, key, row, sort):
        moment, name, kind, category, amount = row
        saved = self.call("POST", "/transactions", 201, json={
            "transaction_id": key, "timestamp": moment.isoformat(), "type": kind, "amount_vnd": amount,
            "is_internal_transfer": False, "note": name, "classification_mode": "auto"}).json()
        if sort and (saved["needs_review"] or saved["category"] != category):
            self.call("PATCH", f"/transactions/{key}", json={"category": category})

    def answer_alerts(self, before: date, odd: set[str]):
        """Look at alerts once a week and leave the newest ones open."""
        report = self.call("GET", "/anomalies").json()
        for item in report["items"]:
            if not item["is_anomaly"] or item["review_group"] != "review" or item["transaction_id"] in self.answered \
                    or date.fromisoformat(item["timestamp"][:10]) > before:
                continue
            detail = self.call("GET", "/anomalies", params={"transaction_id": item["transaction_id"]})
            self.call("POST", f"/anomalies/{item['transaction_id']}/feedback", json={
                "is_confirmed_anomaly": item["transaction_id"] in odd, "model_version": report["model_version"],
                "transaction_fingerprint": detail.headers["Transaction-Fingerprint"]})
            self.answered.add(item["transaction_id"])


def build(target: Path, today: date, seed: int, password: str) -> dict:
    from fastapi.testclient import TestClient
    from finance_api.app import create_app
    from finance_api.db import Database
    from finance_api.ml_service import record_daily_forecasts
    from finance_api.security import hash_password

    db, clock, rows = Database(target), Clock(), purchases(today, seed)
    start = first_day(today)
    opened = datetime.combine(start, time.min, VN)
    clock.value = opened + timedelta(minutes=5)
    db.initialize()
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                     (USER, hash_password(password), opened.isoformat()))
        conn.execute("INSERT INTO user_profiles(user_id,display_name) VALUES (?,?)", (USER, NAME))
    with TestClient(create_app(target, clock=clock, start_worker=False)) as client:
        person = Person(client, clock, password)
        person.call("PUT", "/onboarding", json={"tracking_mode": "cash"})
        wallet = person.call("POST", "/wallets", json={"name": "Tiền mặt"}).json()
        person.call("PUT", f"/wallets/{wallet['wallet_id']}/opening-balance",
                    json={"amount_vnd": OPENING, "as_of": opened.isoformat()})
        odd, day, position = set(), start, 0
        budget_day = (start + timedelta(days=32)).replace(day=1)  # after seeing one full month
        while day <= today:
            if day == budget_day:
                clock.value = datetime.combine(day, time(6), VN)
                person.call("PUT", "/budget", json=BUDGET)
            while position < len(rows) and rows[position][0].date() == day:
                row, key = rows[position], f"sim-{position:04d}"
                clock.value = row[0]
                person.record(key, row, sort=row[1] not in ("Chuyển cho Lan", "Shop Minh Anh"))
                if row[1] in ("Sửa xe máy", "Mua tủ lạnh"):
                    odd.add(key)
                position += 1
            clock.value = datetime.combine(day, time(22), VN)
            app = client.app
            record_daily_forecasts(db, app.state.ml_bundle, app.state.forecaster, clock.value, app.state.month_forecaster)
            if day.weekday() == 6:
                person.answer_alerts(min(day, today - timedelta(days=7)), odd)
            day += timedelta(days=1)
        clock.value = datetime.combine(today, time(22), VN)
        summary = {"transactions": len(rows), "from": start.isoformat(), "to": today.isoformat(),
                   "today": person.call("GET", "/advice/today").json(), "savings": person.call("GET", "/advice/savings").json(),
                   "learning": person.call("GET", "/learning").json(), "month": person.call("GET", "/forecast/month").json()}
    return summary


def replaceable(target: Path, user: str = USER) -> bool:
    """Only a database made by this script may be rebuilt."""
    with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as conn:
        return [row[0] for row in conn.execute("SELECT user_id FROM users")] == [user]


def remove(target: Path):
    for name in (target, Path(f"{target}-wal"), Path(f"{target}-shm")):
        name.unlink(missing_ok=True)


def publish(draft: Path, target: Path):
    """Put a finished build in place in one step."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(draft)) as old, closing(sqlite3.connect(target)) as new:
        old.backup(new)


def serve(target: Path, web_dir: Path, port: int, line: str, **options):
    os.environ["FINANCE_APP_ORIGIN"] = f"http://localhost:{port}"
    from fastapi.staticfiles import StaticFiles
    import uvicorn
    from finance_api.app import create_app
    app = create_app(target, **options)
    app.mount("/", StaticFiles(directory=web_dir.resolve(), html=True))
    print(f"Mở http://localhost:{port} · {line}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False, log_level="warning")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "data/runtime/showcase.sqlite3")
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(VN).date())
    parser.add_argument("--seed", type=int, default=2028)
    parser.add_argument("--password", default="trinhdien")
    parser.add_argument("--reset", action="store_true", help="rebuild an existing showcase database")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8508)
    parser.add_argument("--web-dir", type=Path, default=ROOT / "mobile/build/web")
    args = parser.parse_args()
    target = args.database.resolve()
    if args.serve and not (args.web_dir / "index.html").is_file():
        parser.error("Build Flutter Web first: cd mobile && flutter build web --release --no-web-resources-cdn")
    if target.exists() and args.reset:
        if not replaceable(target):
            parser.error("This database was not made by this script; it is left untouched.")
        remove(target)
    if target.exists():
        if not replaceable(target):
            parser.error("This database was not made by this script; choose another path.")
        print(f"Dùng lại {target}. Thêm --reset để dựng lại tới hôm nay.", flush=True)
    else:
        print("Đang ghi bốn tháng giao dịch mô phỏng (khoảng một phút)…", flush=True)
        # Build in a temporary folder first, so an interrupted run never leaves half an account behind.
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            draft = Path(folder) / "showcase.sqlite3"
            summary = build(draft, args.today, args.seed, args.password)
            publish(draft, target)
        for month in summary["learning"]["sorting"]["months"]:
            print(f"  {month['month'][:7]}: tự chọn {month['automatic']}/{month['total']}, sửa {month['corrected']}")
        if os.environ.get("SHOWCASE_DEBUG"):
            print(json.dumps(summary, ensure_ascii=False, indent=1))
        print(f"Đã ghi {summary['transactions']} giao dịch từ {summary['from']} đến {summary['to']}.", flush=True)
    if args.serve:
        serve(target, args.web_dir, args.port, f"tên đăng nhập {USER} · mật khẩu {args.password} · {NAME}")


if __name__ == "__main__":
    main()
