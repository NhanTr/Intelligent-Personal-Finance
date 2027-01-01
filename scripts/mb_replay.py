"""Replay the bank adapter and the real API in an isolated, disposable SQLite database."""
from datetime import datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from scripts import load_statement as mb
from scripts.seed_showcase import BUDGET
from finance_api.assistant import money
from finance_ml.mb_shadow import ratio
from finance_ml.models.assistant import mask
from finance_ml.recurring import Payment, find_bills


def check(ok, feature):
    if not ok:
        raise RuntimeError("Unexpected sandbox result for " + feature)


def ask_suite(person, personal):
    """Author-created probes, never real customer queries. Teach only in the sandbox."""
    def ask(text, **fields):
        return person.call("POST", "/assistant/ask", json=dict(text=text, **fields)).json()

    taught = set()
    if personal:
        shared = {text for text, _ in person.client.app.state.assistant.train}
        for question, meaning in [
            ("Tổng thiệt hại bên MB của mình tháng này?", "spent"),
            ("Hạn mức sinh hoạt MB còn được xài bao nhiêu?", "left"),
            ("Ghi hộ khoản cà phê MB hôm qua 38k", "expense"),
        ]:
            if mask(question) in shared | taught:
                continue
            taught.add(mask(question))
            first = ask(question)
            ask(question, meaning=meaning, question_id=first["question_id"])
            check(ask(question)["meaning"] == meaning, "F6 memory")

    today = person.clock.now().date()
    previous = today.replace(day=1) - timedelta(days=1)
    db = person.client.app.state.db
    with db.connect() as conn:
        rows = conn.execute("""SELECT timestamp,amount_vnd FROM transactions
            WHERE user_id=? AND type='expense' AND is_internal_transfer=0""", (mb.USER,)).fetchall()
    amounts = [a for t, a in rows if datetime.fromisoformat(t).astimezone(mb.VN).date().replace(day=1)
               == previous.replace(day=1)]
    room = person.call("GET", "/advice/today").json()["room"]
    def spent(r):
        return r["title"].startswith(f"Tháng {previous.month}: đã chi {money(sum(amounts))}")

    def largest(r):
        return r["title"].startswith(f"Tháng {previous.month}: khoản lớn nhất là {money(max(amounts))}") if amounts else "chưa có" in r["title"]

    def draft(r):
        d = r.get("draft") or {}
        return d.get("amount_vnd") == 47000 and d["type"] == "expense" and (
            datetime.fromisoformat(d["timestamp"]).astimezone(mb.VN).date() == today - timedelta(days=1))

    def left(r):
        return money(abs(room["left_vnd"])) in r["title"]

    cases = [
        ("Tổng thiệt hại bên MB của mình tháng trước?", "spent", spent),
        ("Tháng trước mình đã chi hết bao nhiêu?", "spent", spent),
        ("Khoản chi nào lớn nhất tháng trước?", "largest", largest),
        ("Ngân sách tháng này còn bao nhiêu để tiêu?", "left", left),
        ("Hạn mức sinh hoạt MB giờ còn xài được bao nhiêu?", "left", left),
        ("Hôm qua mình chi 47k ăn sáng", "expense", draft),
        ("Ghi hộ khoản ăn sáng MB hôm qua 47k", "expense", draft),
    ]
    probes = {mask(text) for text, _, _ in cases}
    check(len(probes) == len(cases) and not probes.intersection(taught), "F6 split")
    intents = exact = 0
    for text, meaning, verify in cases:
        reply = ask(text)
        intents += reply["choices"][0]["meaning"] == meaning
        exact += bool(reply.get("meaning") == meaning and verify(reply))

    # Verify the calculation with a known intent only after measuring unassisted replies.
    calculated = sum(bool(verify(ask(text, meaning=meaning))) for text, meaning, verify in cases)
    # Never let probe labels from B become examples for C. Only a fresh sandbox is used.
    with db.connect() as conn, conn:
        conn.execute("DELETE FROM assistant_examples WHERE user_id=?", (mb.USER,))
    return dict(source="ai_sandbox", taught=len(taught), authored=len(cases),
                intent=ratio(intents, len(cases)), answer=ratio(exact, len(cases)),
                correct_with_known_intent=calculated)


class Trial:
    def __init__(self, events, normalized):
        self.events = events
        self.normalized = normalized
        self.applied = set()
        self.risk = {}
        self.checks = {}

    def after_sync(self, app, person, today, last):
        # Score before feedback. HIGH and CRITICAL are always handled by the original policy.
        while app.state.risk.tick():
            pass
        with app.state.db.connect() as conn:
            for r in today:
                if r.kind == "expense":
                    score = conn.execute("""SELECT anomaly_score, anomaly_threshold, risk_level
                        FROM transaction_risk_assessments WHERE user_id=? AND transaction_id=?""",
                                         (mb.USER, "sepay-" + r.provider_id)).fetchone()
                    check(score is not None and score[0] is not None, "F4.1 hybrid")
                    self.risk[r.number] = tuple(score)
        for e in self.events:
            row = e.row
            if row.number in self.applied or not e.label or (not self.normalized and e.source != "app"):
                continue
            if row.moment > person.clock.now() or e.confirmed > person.clock.now().replace(microsecond=999999):
                continue
            person.call("PATCH", "/transactions/sepay-" + row.provider_id,
                        json={"category": e.label, "is_internal_transfer": e.label == "transfer"})
            self.applied.add(row.number)
        if last:
            self.finish(person)

    def finish(self, person):
        # This fixture must never be used for F3 warning evaluation.
        person.call("PUT", "/budget", json=BUDGET)
        budget = person.call("GET", "/budget").json()["budget"]
        check(all(budget.get(k) == v for k, v in BUDGET.items()), "F2")
        savings = person.call("GET", "/advice/savings").json()
        check(savings["status"] == "ready" and len(savings["options"]) == 3, "F5")
        costs = [o["essential_vnd"] + o["optional_vnd"] for o in savings["options"]]
        check(costs[0] >= costs[1] >= costs[2] >= 0, "F5 scenario ordering")
        bills = person.call("GET", "/recurring").json()
        check(all(b["payments"] >= 2 for b in bills["items"]), "recurring")
        # A separately tagged positive control when this wallet has no recurring bills.
        today = person.clock.now().date()
        control = [Payment("control-" + str(i), today - timedelta(days=30*i), 100000,
                           "utilities", "somay synthetic probe internet") for i in range(3)]
        mixed = [Payment(str(e.row.number), e.row.moment.date(), e.row.amount, e.label or "other",
                         e.content) for e in self.events if e.row.kind == "expense" and e.label != "transfer"]
        check(any(b.recognized and b.last.transaction_id == "control-0"
                  for b in find_bills(mixed + control)), "recurring control")
        person.call("GET", "/risk-alerts/summary")
        self.checks = dict(budget_fixture=True, savings_options=len(savings["options"]),
                           recurring=len(bills["items"]), synthetic_bill_detected=True, hybrid_assessed=len(self.risk))
        self.shared = ask_suite(person, False)
        if self.normalized:
            self.personal = ask_suite(person, True)


def run(statement, events, normalized):
    trial = Trial(events, normalized)
    ordered = mb.Statement(statement.opening, statement.closing, tuple(e.row for e in events))
    with TemporaryDirectory() as folder:
        trial.decisions = mb.replay(Path(folder) / "trial.sqlite3", ordered, [e.content for e in events],
                                    "MB", {}, token_urlsafe(24), trial=trial)["decisions"]
    return trial
