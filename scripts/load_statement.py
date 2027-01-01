"""Replay one real MB bank statement (.xlsx) into a separate local account, to show and measure sorting.

The statement goes through the same sync the app uses for SePay, one day at a time, with the owner's true
labels applied each evening. By default people are shown as "CA NHAN 07", private messages are dropped and
no address, phone or account number is loaded. The statement, the labels and the database stay on this
computer; only the totals printed by --measure may be quoted elsewhere. No other database is opened.

    uv run python scripts/load_statement.py SAO_KE.xlsx --make-labels   # then fill in danh_muc
    uv run python scripts/load_statement.py SAO_KE.xlsx --measure
    uv run python scripts/load_statement.py SAO_KE.xlsx --reset --serve
"""

from argparse import ArgumentParser
from collections import Counter
import csv
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
import io
import json
from math import sqrt
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unicodedata
from unittest.mock import patch
from uuid import NAMESPACE_URL, UUID, uuid5
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from scripts.seed_showcase import VN, Clock, Person, publish, remove, replaceable, serve  # noqa: E402

USER, NAME = "minhchung", "Sao kê thật (đã che tên)"
BANK_ACCOUNT, TOKEN = str(UUID(int=1)), "statement-replay-no-bank"
OWNER = "CHU TAI KHOAN"
SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
CATEGORIES = {
    "food": "Ăn uống", "transport": "Di chuyển", "housing": "Nhà ở", "utilities": "Điện nước", "shopping": "Mua sắm",
    "entertainment": "Giải trí", "health": "Sức khỏe", "education": "Giáo dục", "salary": "Lương", "bonus": "Thưởng",
    "transfer": "Chuyển nội bộ", "other": "Khác"}
UNKNOWN = "khong_nho"
# What people naturally write, as the app files it. The app has no category for debts or investments;
# the owner decided that invested money is still their own, like a wallet top-up, so it is not spending.
ALIASES = {"hoa don": "utilities", "hoc tap": "education", "noi bo": "transfer", "tra no": "other", "thu hoi no": "other",
           "cho vay": "other", "dau tu": "transfer"}
LABEL_COLUMNS = ("ma", "ngay_gio", "chieu", "so_tien", "noi_dung", "nguoi_nhan_hoac_gui", "danh_muc", "dien_san")


class StatementError(ValueError):
    """The file cannot be trusted; nothing is written."""


@dataclass(frozen=True)
class Row:
    number: int
    moment: datetime
    reference: str
    kind: str
    amount: int
    balance: int
    content: str
    other_side: str

    @property
    def label_key(self) -> str:
        return f"GD-{self.number:04d}"

    @property
    def provider_id(self) -> str:
        # A bank reference can repeat inside one statement, so it cannot identify a row by itself.
        return str(uuid5(NAMESPACE_URL, f"{self.number}|{self.reference}|{self.moment.isoformat()}|{self.amount}"))


@dataclass(frozen=True)
class Statement:
    opening: int
    closing: int
    rows: tuple[Row, ...]


def money(text: str | None) -> int:
    digits = (text or "").strip().replace(",", "")
    if not digits:
        return 0
    if not digits.isdigit():
        raise StatementError("Có số tiền không phải số nguyên VND.")
    return int(digits)


def read_statement(path: Path) -> Statement:
    """Read the file and refuse it unless every total and every running balance agrees."""
    with zipfile.ZipFile(path) as book:
        shared = ["".join(part.text or "" for part in item.iter(SHEET + "t"))
                  for item in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        lines = []
        for line in ET.fromstring(book.read("xl/worksheets/sheet1.xml")).iter(SHEET + "row"):
            cells = {}
            for cell in line:
                value = cell.find(SHEET + "v")
                if value is not None:
                    cells[re.sub(r"\d", "", cell.get("r"))] = shared[int(value.text)] if cell.get("t") == "s" else value.text or ""
            lines.append(cells)
    rows, marks, totals = [], {}, None
    for cells in lines:
        head = cells.get("A", "")
        if re.match(r"\d\d/\d\d/\d{4}", head):
            out, into = money(cells.get("D")), money(cells.get("E"))
            if (out > 0) == (into > 0):
                raise StatementError("Có dòng không rõ tiền vào hay tiền ra.")
            rows.append(Row(len(rows) + 1, datetime.strptime(head.strip(), "%d/%m/%Y %H:%M:%S").replace(tzinfo=VN),
                            cells.get("C", "").strip(), "expense" if out else "income", out or into, money(cells.get("F")),
                            " ".join(cells.get("G", "").split()), " ".join(cells.get("H", "").split())))
        elif found := re.search(r"(Opening|Closing) balance:\s*([\d,]+)", head, re.IGNORECASE):
            marks[found[1].lower()] = money(found[2])
        elif rows and totals is None and cells.get("D") and cells.get("E"):
            totals = money(cells["D"]), money(cells["E"])
    if not rows or len(marks) != 2 or totals is None:
        raise StatementError("Không nhận ra mẫu sao kê MB (số dư đầu kỳ, cuối kỳ hoặc dòng tổng).")
    if totals != tuple(sum(row.amount for row in rows if row.kind == kind) for kind in ("expense", "income")):
        raise StatementError("Tổng tiền ra hoặc tiền vào không khớp dòng tổng trên sao kê.")
    balance = marks["opening"]
    for row in rows:
        balance += row.amount if row.kind == "income" else -row.amount
        if balance != row.balance:
            raise StatementError(f"Số dư không khớp ở giao dịch thứ {row.number}.")
    if balance != marks["closing"]:
        raise StatementError("Số dư cuối kỳ không khớp.")
    return Statement(marks["opening"], marks["closing"], tuple(rows))


def bank_line(row: Row, payee: bool) -> str:
    """The text the app would receive. SePay sends no payee; the statement's own column can be added for comparison."""
    said = re.search(r"\.?\s*\b(?:DEN|TU):\s*([^#]*)$", row.content)
    text = re.sub(r"^CUSTOMER\s+", "", row.content[:said.start()] if said else row.content)
    other = row.other_side or (said[1].strip() if said else "")
    return f"{text}. {'DEN' if row.kind == 'expense' else 'TU'}: {other}" if payee and other else text


def owner_names(rows) -> tuple[str, ...]:
    """Money going out names its sender, so the most repeated names are the account owner's."""
    from finance_ml.bank_text import sender_name
    sent = Counter(sender_name(row.content) for row in rows if row.kind == "expense")
    return tuple(name for name, times in sent.items() if name and times >= 3)


def authored_words() -> frozenset[str]:
    from finance_ml.models.categorization import normalize_content
    with (ROOT / "data/classification/demo.csv").open(encoding="utf-8", newline="") as file:
        return frozenset(word for row in csv.DictReader(file) for word in normalize_content(row["content"]).split())


FIXED = {"cash": "RUT TIEN MAT", "bank_fee": "HT PHI DICH VU NGAN HANG", "bank_interest": "TRA LAI TIEN GUI", "card": "POS RETAIL"}


def hide_people(rows) -> tuple[list[str], int]:
    """Rewrite every line from what was understood, instead of blanking parts of the original.

    Only the form, the wallet, a shop's name and words already in the authored corpus are written out, so
    nothing unexpected can slip through. Returns the lines and how many had a private message dropped.
    """
    from finance_ml.bank_text import SHOP_WORDS, read_bank_text
    owners, known, people, lines, dropped = owner_names(rows), authored_words(), {}, [], 0
    for row in rows:
        mark = "DEN" if row.kind == "expense" else "TU"
        seen = read_bank_text(bank_line(row, True), row.kind, owners)
        if seen.form in ("wallet_topup", "wallet_cashout"):
            lines.append(f"{seen.wallet}-{'CASHIN' if seen.form == 'wallet_topup' else 'CASHOUT'}".upper())
        elif seen.form == "gateway":
            lines.append(f"CHUYEN TIEN. {mark}: " + {"momo": "MSERVICE"}.get(seen.wallet, seen.wallet.upper()))
        elif seen.form:
            lines.append(FIXED[seen.form])
        else:
            said, name = set(seen.words.split()), set() if seen.shop else set((seen.party or "").split())
            keep = bool(said) and said <= known and not said & name
            dropped += bool(seen.words) and not keep
            other = None
            if seen.party:
                if seen.own:
                    other = OWNER
                elif seen.shop:  # the company words were read away; one must stay so it is still known as a business
                    other = ("" if SHOP_WORDS & set(seen.party.split()) else "CUA HANG ") + seen.party.upper()
                else:
                    other = f"CA NHAN {people.setdefault(seen.party.replace(' ', ''), len(people) + 1):02d}"
            lines.append((f"{seen.words.upper()} CHUYEN TIEN" if keep else "CHUYEN TIEN ***" if seen.words else "CHUYEN TIEN")
                         + (f". {mark}: {other}" if other else ""))
        again = read_bank_text(lines[-1], row.kind, (OWNER,))
        if (again.form, again.wallet, again.shop, again.own, again.party if seen.shop else again.party is None) != \
                (seen.form, seen.wallet, seen.shop, seen.own, seen.party if seen.shop else seen.party is None):
            raise StatementError(f"Không che được giao dịch thứ {row.number} mà vẫn giữ đúng nghĩa.")
    return lines, dropped


class StatementProvider:
    """Stands where SePay's client stands. It can only hand out the rows of this file."""

    environment = "sandbox"

    def __init__(self, rows, lines, holder):
        self.rows, self.holder = [(row, line) for row, line in zip(rows, lines, strict=True)], holder

    def accounts(self, token):
        return [{"id": BANK_ACCOUNT, "bank_code": "MB", "account_number": "theo sao kê", "account_name": self.holder}]

    def transactions(self, token, account_id, start, end):
        until = datetime.fromisoformat(end)
        for row, line in self.rows:
            if row.moment <= until:
                out = row.kind == "expense"
                yield {"id": row.provider_id, "bank_account_id": account_id, "transfer_type": "out" if out else "in",
                       "amount_in": 0 if out else row.amount, "amount_out": row.amount if out else 0,
                       "transaction_date": row.moment.isoformat(), "transaction_content": line,
                       "accumulated": row.balance, "reference_number": row.reference}


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Mn").replace("_", " ").split())


def choices(kind: str) -> list[str]:
    """The categories the app itself allows for money going out or coming in."""
    from finance_api.categories import compatible
    return [code for code in CATEGORIES if code == "transfer" or compatible(code, kind)]


def write_labels(path: Path, statement: Statement):
    """One line per transaction, people together. No suggestion is shown, so the machine cannot steer the answers."""
    from finance_ml.bank_text import OWN_MONEY, read_bank_text
    owners, lines = owner_names(statement.rows), []
    for row in statement.rows:
        seen = read_bank_text(bank_line(row, True), row.kind, owners)
        agreed = seen.form in OWN_MONEY  # the owner decided: topping up a wallet or taking out cash is not spending
        lines.append((row.kind == "income", not agreed and not seen.party, seen.party or "", row.moment, {
            "ma": row.label_key, "ngay_gio": f"{row.moment:%Y-%m-%d %H:%M}", "chieu": "ra" if row.kind == "expense" else "vào",
            "so_tien": row.amount, "noi_dung": bank_line(row, False), "nguoi_nhan_hoac_gui": row.other_side,
            "danh_muc": CATEGORIES["transfer"] if agreed else "", "dien_san": "x" if agreed else ""}, agreed))
    lines.sort(key=lambda line: (line[5], *line[:4]))  # what is already filled in goes last
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, LABEL_COLUMNS)
        writer.writeheader()
        writer.writerows(line[4] for line in lines)
    return sum(not line[5] for line in lines)


def read_labels(path: Path, statement: Statement, renamed: Counter | None = None) -> dict[int, tuple[str, bool]]:
    """number -> (category, filled in by the agreed rule). Blank lines are simply not labelled yet.

    `renamed` counts the answers that are filed under another name, so nothing is changed silently.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise StatementError("Tệp nhãn không còn là UTF-8. Lưu lại trong Excel bằng kiểu CSV UTF-8.") from None
    accepted = {plain(name): code for code, name in CATEGORIES.items()} | {code: code for code in CATEGORIES} | ALIASES
    rows, labels = {row.label_key: row for row in statement.rows}, {}
    reader = csv.DictReader(io.StringIO(text), delimiter=";" if ";" in text.split("\n", 1)[0] else ",")
    for line in reader:
        answer = plain(line.get("danh_muc") or "")
        row = rows.get((line.get("ma") or "").strip())
        if row is None or re.sub(r"\D", "", line.get("so_tien") or "") != str(row.amount):
            raise StatementError(f"Nhãn {line.get('ma')} không khớp sao kê này.")
        if not answer:
            continue
        if answer != plain(UNKNOWN) and answer not in accepted:
            raise StatementError(f"Nhãn {line['ma']}: không có danh mục '{line['danh_muc']}'.")
        code, side = accepted.get(answer, UNKNOWN), "ra" if row.kind == "expense" else "vào"
        if code != UNKNOWN and code not in choices(row.kind):
            if row.kind == "expense":
                raise StatementError(f"Nhãn {line['ma']}: tiền ra chỉ nhận " + ", ".join(CATEGORIES[c] for c in choices(row.kind)) + ".")
            code = "other"  # someone paid back their share of a meal: the app keeps spending categories for money going out
        if renamed is not None and code != UNKNOWN and answer not in (plain(CATEGORIES[code]), code):
            renamed[f"tiền {side} '{line['danh_muc'].strip()}' → {CATEGORIES[code]}"] += 1
        labels[row.number] = (code, bool((line.get("dien_san") or "").strip()))
    return labels


def replay(target: Path, statement: Statement, lines, holder: str, labels, password: str, forecast_days: int = 0,
           *, trial=None) -> dict:
    """Receive each day's transactions, let the app decide, then correct what it got wrong that evening."""
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient
    from finance_api.app import create_app
    from finance_api.db import Database
    from finance_api.month_outlook import record_daily_outlooks
    from finance_api.security import hash_password

    db, clock, rows = Database(target), Clock(), statement.rows
    opened = datetime.combine(rows[0].moment.date(), time.min, VN) - timedelta(seconds=1)
    clock.value = opened + timedelta(seconds=1)
    db.initialize()
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)", (USER, hash_password(password), opened.isoformat()))
        conn.execute("INSERT INTO user_profiles(user_id,display_name) VALUES (?,?)", (USER, NAME if holder == OWNER else "Sao kê thật"))
    provider = StatementProvider(rows, lines, holder)
    with patch.dict(os.environ, FINANCE_RISK_ALERTS_ENABLED="0" if trial is None else "1"):
        app = create_app(target, clock=clock, sepay_client=provider, sepay_key=Fernet.generate_key().decode(), start_worker=False)
    if trial is not None:
        from finance_api.risk.notify import RecordingProvider
        app.state.risk.provider = RecordingProvider()
    with TestClient(app) as client:
        person = Person(client, clock, password, USER)
        person.call("PUT", "/onboarding", json={"tracking_mode": "bank"})
        connection = person.call("PUT", "/integrations/sepay", json={"api_token": TOKEN}).json()["connection"]["connection_id"]
        chosen = person.call("POST", "/integrations/sepay/accounts", json={"account_ids": [BANK_ACCOUNT]}).json()
        wallet = chosen["connection"]["accounts"][0]["wallet_id"]
        person.call("PUT", f"/wallets/{wallet}/opening-balance", json={"amount_vnd": statement.opening, "as_of": opened.isoformat()})
        days = sorted({row.moment.date() for row in rows})
        for day in days:
            today = [row for row in rows if row.moment.date() == day]
            last = day == days[-1]
            clock.value = today[-1].moment + timedelta(seconds=1) if last else datetime.combine(day, time(23, 59, 59), VN)
            app.state.banking.sync(connection)
            if trial is not None:
                trial.after_sync(app, person, today, last)
            if labels:
                for row in today:
                    category = labels.get(row.number, (None,))[0]
                    if category in (None, UNKNOWN):
                        continue
                    path = f"/transactions/sepay-{row.provider_id}"
                    saved = person.call("GET", path).json()
                    if saved["needs_review"] or saved["category"] != category:
                        person.call("PATCH", path, json={"category": category, "is_internal_transfer": category == "transfer"})
            if day > days[-1] - timedelta(days=forecast_days):
                record_daily_outlooks(db, app.state.month_forecaster, clock.value)
        balance = person.call("GET", "/balances").json()["bank_vnd"]
        learning = person.call("GET", "/learning").json()
        person.call("DELETE", "/integrations/sepay", 204)
        # No bank is linked any more. An empty cash wallet keeps the app usable without asking to link one again.
        # It opens with the statement: the app counts history from the latest opening of any wallet in use.
        cash = person.call("POST", "/wallets", json={"name": "Tiền mặt"}).json()["wallet_id"]
        person.call("PUT", f"/wallets/{cash}/opening-balance", json={"amount_vnd": 0, "as_of": opened.isoformat()})
        person.call("PUT", "/onboarding", json={"tracking_mode": "cash", "dismissed": True})
    with db.connect() as conn:
        kept = {row[0]: row[1] for row in conn.execute("SELECT type,SUM(amount_vnd) FROM transactions GROUP BY type")}
        decisions = {row[0]: json.loads(row[1]) for row in conn.execute("SELECT transaction_id,result_json FROM classification_predictions")}
    expected = {kind: sum(row.amount for row in rows if row.kind == kind) for kind in ("expense", "income")}
    if balance != statement.closing or kept != {kind: total for kind, total in expected.items() if total}:
        raise StatementError("Sổ dựng xong không khớp sao kê.")
    return {"decisions": {row.number: decisions[f"sepay-{row.provider_id}"] for row in rows}, "learning": learning}


def interval(right: int, total: int) -> tuple[float, float]:
    """Wilson 95% interval: honest about how little a small count can show."""
    if not total:
        return 0.0, 1.0
    z, share = 1.96, right / total
    middle, spread = share + z * z / (2 * total), z * sqrt(share * (1 - share) / total + z * z / (4 * total * total))
    return (middle - spread) / (1 + z * z / total), (middle + spread) / (1 + z * z / total)


def score(rows, decisions, labels) -> dict:
    """Lines whose label comes from the agreed rule are counted apart: they are right by definition."""
    count = Counter(total=len(rows))
    for row in rows:
        decision, (label, agreed) = decisions[row.number], labels.get(row.number, (None, False))
        automatic = not decision["needs_review"]
        count["automatic"] += automatic
        if label == UNKNOWN:
            count["not_remembered"] += 1
        elif agreed:
            count["agreed"] += 1
            count["agreed_followed"] += automatic and decision["category"] == label
        elif label:
            count["labelled"] += 1
            offered = [decision["category"]] if automatic else []
            offered += [item["category"] for item in decision["candidates"]]
            count["in_three"] += label in offered[:3]
            count["checked"] += automatic
            count["right"] += automatic and decision["category"] == label
    return dict(count)


def table(title: str, groups, decisions, labels):
    print(f"\n{title}")
    print(f"  {'':<22}{'dòng':>6}{'tự xếp':>14}{'đúng khi tự xếp':>30}{'đúng trong 3 gợi ý':>22}")
    for name, rows in groups:
        if not rows:
            continue
        c = Counter(score(rows, decisions, labels))
        right = "chưa có nhãn"
        if c["checked"]:
            low, high = interval(c["right"], c["checked"])
            right = f"{c['right']}/{c['checked']} = {c['right'] / c['checked']:.0%} ({low:.0%}–{high:.0%})"
        three = f"{c['in_three']}/{c['labelled']} = {c['in_three'] / c['labelled']:.0%}" if c["labelled"] else "—"
        print(f"  {name:<22}{c['total']:>6}{c['automatic']:>6} = {c['automatic'] / c['total']:>4.0%}{right:>31}{three:>22}")


def measure(statement: Statement, labels, report_from: date):
    """Same statement twice: as SePay sends it, and with the payee column of the statement."""
    print(f"{len(statement.rows)} giao dịch, {sum(1 for value in labels.values() if value[0] != UNKNOWN and not value[1])} nhãn tự điền, "
          f"{sum(value[1] for value in labels.values())} nhãn theo quy ước (không tính vào độ đúng), "
          f"{sum(value[0] == UNKNOWN for value in labels.values())} không nhớ.")
    for payee in (False, True):
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            decisions = replay(Path(folder) / "measure.sqlite3", statement, [bank_line(row, payee) for row in statement.rows],
                               "MB", labels, "only-for-measuring")["decisions"]
        rows = statement.rows
        out = [row for row in rows if row.kind == "expense"]
        groups = [("Tiền ra", out), ("Tiền vào", [row for row in rows if row.kind == "income"]),
                  ("Tiền ra, đã xem", [row for row in out if row.moment.date() < report_from]),
                  ("Tiền ra, báo cáo", [row for row in out if row.moment.date() >= report_from])]
        groups += [(f"Tiền ra {month}", [row for row in out if f"{row.moment:%m/%Y}" == month])
                   for month in dict.fromkeys(f"{row.moment:%m/%Y}" for row in out)]
        table("CÓ tên người nhận (cột của sao kê)" if payee else "KHÔNG có tên người nhận (như SePay thật)", groups, decisions, labels)
        by_source = Counter((decisions[row.number]["source"], decisions[row.number]["reason"]) for row in out if not decisions[row.number]["needs_review"])
        print("  Tiền ra được tự xếp nhờ: " + ", ".join(f"{reason} {times}" for (_, reason), times in by_source.most_common()))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("statement", type=Path)
    parser.add_argument("--labels", type=Path, default=ROOT / "data/private/nhan-sao-ke.csv")
    parser.add_argument("--make-labels", action="store_true", help="write the file to fill in; never overwrites one")
    parser.add_argument("--measure", action="store_true", help="print totals only and keep nothing")
    parser.add_argument("--report-from", type=date.fromisoformat, default=date(2026, 10, 1))
    parser.add_argument("--database", type=Path, default=ROOT / "data/runtime/minh-chung.sqlite3")
    parser.add_argument("--show-names", action="store_true", help="keep real names and messages in the account")
    parser.add_argument("--reset", action="store_true", help="rebuild the account from the statement")
    parser.add_argument("--password", default="minhchung")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=8510)
    parser.add_argument("--web-dir", type=Path, default=ROOT / "mobile/build/web")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    target = args.database.resolve()
    try:
        statement = read_statement(args.statement)
        if args.make_labels:
            if args.labels.exists():
                parser.error(f"{args.labels} already exists; it is left untouched.")
            print(f"Đã tạo {args.labels}: {write_labels(args.labels, statement)} dòng cần điền cột danh_muc.")
            for kind, side in (("expense", "ra"), ("income", "vào")):
                print(f"Tiền {side}: " + ", ".join(CATEGORIES[code] for code in choices(kind)) + ".")
            print(f"Không nhớ thì ghi {UNKNOWN}.")
            return
        renamed = Counter()
        labels = read_labels(args.labels, statement, renamed) if args.labels.exists() else {}
        if renamed and (args.measure or args.reset or not target.exists()):
            print("Nhãn được quy về danh mục của app: " + "; ".join(f"{name} ({times})" for name, times in renamed.most_common()) + ".")
        if args.measure:
            return measure(statement, labels, args.report_from)
        if args.serve and not (args.web_dir / "index.html").is_file():
            parser.error("Build Flutter Web first: cd mobile && flutter build web --release --no-web-resources-cdn")
        if target.exists() and not replaceable(target, USER):
            parser.error("This database was not made by this script; it is left untouched.")
        if target.exists() and not args.reset:
            print(f"Dùng lại {target}. Thêm --reset để dựng lại theo nhãn mới.", flush=True)
        else:
            print("Đang phát lại sao kê từng ngày…", flush=True)
            lines, dropped = ([bank_line(row, True) for row in statement.rows], 0) if args.show_names else hide_people(statement.rows)
            holder = (next(iter(owner_names(statement.rows)), "MB").upper()) if args.show_names else OWNER
            with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                draft = Path(folder) / "statement.sqlite3"
                result = replay(draft, statement, lines, holder, labels, args.password, forecast_days=60)
                remove(target)
                publish(draft, target)
            asked = sum(item["needs_review"] for item in result["decisions"].values())
            closing = f"{statement.closing:,}".replace(",", ".")
            print(f"Khớp sao kê: {len(statement.rows)} giao dịch, số dư cuối {closing} đ. Tự xếp {len(statement.rows) - asked}, "
                  f"hỏi lại {asked}. Đã bỏ {dropped} lời nhắn riêng.", flush=True)
    except StatementError as error:
        parser.error(str(error))
    if args.serve:
        os.environ["FINANCE_RISK_ALERTS_ENABLED"] = "0"
        serve(target, args.web_dir, args.port, f"tên đăng nhập {USER} · mật khẩu {args.password} · {NAME}", start_worker=False)


if __name__ == "__main__":
    main()
