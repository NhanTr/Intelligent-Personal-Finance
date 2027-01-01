"""Let confirmed habits lower one small part of the score, without ever hiding an important alert.

This adjusts points by a rule. It does not retrain the Isolation Forest and never touches F4's labels.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from finance_ml.recurring import similar
from finance_ml.schema import VN_TZ

from .policy import RiskPolicy
from .rules import Signal
from .scoring import total


@dataclass(frozen=True)
class Answer:
    """What the owner said about an earlier payment, and when."""

    at: datetime
    amount: int
    category: str
    legitimate: bool
    answered_at: datetime


@dataclass(frozen=True)
class Personalized:
    raw: int
    adjusted: int
    applied: bool = False
    reason: str | None = None


def personalize(signals: list[Signal], at: datetime, amount: int, category: str, answers: list[Answer],
                policy: RiskPolicy) -> Personalized:
    raw = total(signals)
    fired = {signal.code for signal in signals if signal.status == "triggered"}
    if "R01" not in fired or fired & {"R02", "R03", "R06"}:
        return Personalized(raw, raw)

    def night(moment: datetime) -> bool:
        return policy.night_start <= moment.astimezone(VN_TZ).time() < policy.night_end

    alike = [a for a in answers if a.answered_at < at and a.at < at and night(a.at) and a.category == category
             and similar(a.amount, amount, policy.habit_tolerance)]
    recent = [a for a in alike if a.legitimate and at - a.at <= timedelta(days=policy.habit_days)]
    # One "not me" in the same situation is enough to keep the full score, however old it is.
    if len(recent) < policy.habit_answers or not all(a.legitimate for a in alike):
        return Personalized(raw, raw)
    adjusted = total([Signal("R01", "triggered", policy.habit_night_points) if s.code == "R01" else s for s in signals])
    if policy.level(raw) in ("HIGH", "CRITICAL") and policy.level(adjusted) != policy.level(raw):
        return Personalized(raw, raw)
    return Personalized(raw, adjusted, True, f"Bạn đã xác nhận {len(recent)} giao dịch đêm tương tự trong "
                                             f"{policy.habit_days} ngày, nên điểm giờ đêm giảm từ {policy.night_points} còn {policy.habit_night_points}.")
