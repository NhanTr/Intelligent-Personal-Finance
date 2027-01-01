"""Replay the bank adapter and the real API in an isolated, disposable SQLite database."""
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from scripts import load_statement as mb
from scripts.seed_showcase import BUDGET
from finance_ml.recurring import Payment, find_bills


def check(ok, feature):
    if not ok:
        raise RuntimeError("Unexpected sandbox result for " + feature)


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


def run(statement, events, normalized):
    trial = Trial(events, normalized)
    ordered = mb.Statement(statement.opening, statement.closing, tuple(e.row for e in events))
    with TemporaryDirectory() as folder:
        trial.decisions = mb.replay(Path(folder) / "trial.sqlite3", ordered, [e.content for e in events],
                                    "MB", {}, token_urlsafe(24), trial=trial)["decisions"]
    return trial
