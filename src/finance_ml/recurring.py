"""Find monthly bills in a person's own expenses, without asking them to set anything up.

A bill is a chain of payments with the same category and wording, 26-35 days apart and
within 25% of the previous amount. Payments repeated inside the month are everyday spending.
Three payments, or two of practically the same amount, are enough; otherwise the owner is asked.
The rule is deliberately simple: a person can read why something was called a bill, and undo it.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from finance_ml.models.categorization import normalize_content

MIN_GAP, MAX_GAP = 26, 35
QUIET_DAYS = 20
LOOSE, STEADY, SAME = 0.25, 0.05, 0.01
MAX_SAME_KEY_PER_MONTH = 4
ENDED_AFTER_DAYS = 45
NEARBY = timedelta(days=15)
OWN_WORDING = 0.6


@dataclass(frozen=True)
class Payment:
    transaction_id: str
    day: date
    amount: float
    category: str
    content: str = ""


@dataclass(frozen=True)
class Decision:
    """What the owner said about bills with this key and roughly this amount."""
    key: str
    amount: float
    confirmed: bool


@dataclass(frozen=True)
class Bill:
    key: str
    payments: tuple[Payment, ...]
    status: str  # confirmed, detected, suggested or dismissed

    @property
    def last(self) -> Payment:
        return self.payments[-1]

    @property
    def recognized(self) -> bool:
        return self.status in ("confirmed", "detected")

    @property
    def next_date(self) -> date:
        # A bill due on the 31st is paid on the 28th in February and returns to the 31st in March.
        due_day = max(p.day.day for p in self.payments[-3:]) if _month_end(self.last.day) else self.last.day.day
        year, month = divmod(self.last.day.year * 12 + self.last.day.month, 12)
        return date(year, month + 1, min(due_day, calendar.monthrange(year, month + 1)[1]))

    def active(self, today: date) -> bool:
        return (today - self.last.day).days <= ENDED_AFTER_DAYS


def _month_end(day: date) -> bool:
    return day.day == calendar.monthrange(day.year, day.month)[1]


def stable_wording(content: str) -> str:
    """The words that stay the same between two payments for the same thing: no dates, codes or numbers."""
    words = normalize_content(content or "").split()
    numbered = [any(c.isdigit() for c in word) for word in words] + [False]
    return " ".join(word for i, word in enumerate(words) if not numbered[i]
                    and not (numbered[i + 1] and word in ("ngay", "thang", "luc")))


def bill_key(category: str, content: str) -> str:
    return f"{category}|{stable_wording(content)}"


def similar(first: float, second: float, tolerance: float = LOOSE) -> bool:
    return abs(first - second) <= tolerance * max(first, second)


def _chains(payments: list[Payment]) -> list[list[Payment]]:
    chains: list[list[Payment]] = []
    ends: dict[int, list[Payment]] = {}  # index of the last payment -> its chain
    for i, payment in enumerate(payments):
        earlier = [(j, (payment.day - payments[j].day).days) for j in range(i)
                   if (payment.day - payments[j].day).days <= MAX_GAP]
        recent = [j for j, gap in earlier if gap <= QUIET_DAYS]
        everyday = len(recent) >= MAX_SAME_KEY_PER_MONTH or any(
            similar(payments[j].amount, payment.amount) for j in recent)
        candidates = [] if everyday else [
            (abs(payments[j].amount - payment.amount), abs(gap - 30), j) for j, gap in earlier
            if MIN_GAP <= gap <= MAX_GAP and j in ends and similar(payments[j].amount, payment.amount)]
        if candidates:
            chain = ends.pop(min(candidates)[2])
            chain.append(payment)
        else:
            chain = [payment]
            chains.append(chain)
        ends[i] = chain
    return [chain for chain in chains if len(chain) >= 2]


def _status(key: str, chain: list[Payment], group: list[Payment], decisions: list[Decision]) -> str | None:
    for decision in reversed(decisions):
        if decision.key == key and any(similar(p.amount, decision.amount) for p in chain):
            return "confirmed" if decision.confirmed else "dismissed"
    steady = all(similar(a.amount, b.amount, STEADY) for a, b in zip(chain, chain[1:]))
    if steady and len(chain) >= 3:
        return "detected"
    # Weekend shopping can look monthly by chance. A bill's wording is used for little else.
    first, last = chain[0].day - NEARBY, chain[-1].day + NEARBY
    others = sum(first <= p.day <= last for p in group)
    if key.endswith("|") or len(chain) < OWN_WORDING * others:
        return None
    same = all(similar(a.amount, b.amount, SAME) for a, b in zip(chain, chain[1:]))
    return "detected" if same or len(chain) >= 3 else "suggested"


def find_bills(payments: Iterable[Payment], decisions: Iterable[Decision] = ()) -> list[Bill]:
    """Every monthly bill, oldest first. Only `recognized` bills may change what the app does."""
    groups: dict[str, list[Payment]] = {}
    for payment in sorted(payments, key=lambda p: (p.day, p.transaction_id)):
        groups.setdefault(bill_key(payment.category, payment.content), []).append(payment)
    known, bills = list(decisions), []
    for key, group in groups.items():
        for chain in _chains(group):
            status = _status(key, chain, group, known)
            if status:
                bills.append(Bill(key, tuple(chain), status))
    return sorted(bills, key=lambda bill: (bill.last.day, bill.last.transaction_id))


def increase_over_bill(payment: Payment, bills: Iterable[Bill]) -> float | None:
    """How much more than the previous payment of the same bill, as a ratio, when it is clearly higher."""
    key = bill_key(payment.category, payment.content)
    if key.endswith("|"):
        return None
    for bill in bills:
        if bill.recognized and bill.key == key and payment not in bill.payments:
            before = [p for p in bill.payments if MIN_GAP <= (payment.day - p.day).days <= MAX_GAP]
            if before and payment.amount > before[-1].amount * (1 + LOOSE):
                return payment.amount / before[-1].amount - 1
    return None


def bills_due(bills: Iterable[Bill], origin: date, days: int) -> list[tuple[Bill, date]]:
    """Recognized monthly bills expected in the coming days, with the expected day.

    A bill whose day has passed without a payment is still expected until it is clearly late.
    """
    due = []
    for bill in bills:
        if bill.recognized and (origin - bill.last.day).days < MAX_GAP:
            expected = max(bill.next_date, origin + timedelta(days=1))
            if expected <= origin + timedelta(days=days):
                due.append((bill, expected))
    return sorted(due, key=lambda item: item[1])
