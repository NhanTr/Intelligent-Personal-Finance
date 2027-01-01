"""The six signals. Each one says what it found, or why it could not be checked."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from finance_ml.schema import VN_TZ

from .policy import RiskPolicy

RuleStatus = Literal["triggered", "not_triggered", "insufficient_history", "unavailable"]


@dataclass(frozen=True)
class Context:
    """What was known when the payment happened. `None` means there is no trustworthy data."""

    amount: int
    at: datetime
    earlier_amounts: int  # how many earlier expenses the median is based on
    median: float | None
    in_window: int  # outgoing bank payments in the window, this one included
    ml_anomaly: bool | None = None
    # SePay gives no identity for the other side, so this stays None. A bank feed that has one can fill it in.
    new_recipient: bool | None = None


@dataclass(frozen=True)
class Signal:
    code: str
    status: RuleStatus
    points: int = 0
    reason: str | None = None


def money(value: float) -> str:
    return f"{round(value):,}".replace(",", ".") + " ₫"


def times(ratio: float) -> str:
    return f"{ratio:.0f}" if ratio >= 10 else f"{ratio:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def evaluate(context: Context, policy: RiskPolicy) -> list[Signal]:
    def signal(code: str, hit: bool, points: int, reason: str) -> Signal:
        return Signal(code, "triggered", points, reason) if hit else Signal(code, "not_triggered")

    clock = context.at.astimezone(VN_TZ).time()
    signals = [signal("R01", policy.night_start <= clock < policy.night_end, policy.night_points,
                      f"Giao dịch phát sinh trong khung giờ {policy.night_start:%H:%M}–{policy.night_end:%H:%M}.")]
    if context.earlier_amounts < policy.min_history or not context.median:
        signals.append(Signal("R02", "insufficient_history"))
    else:
        ratio = context.amount / context.median
        signals.append(signal("R02", ratio >= policy.large_ratio, policy.large_points,
                              f"Số tiền gấp {times(ratio)} lần mức chi thông thường của bạn ({money(context.median)})."))
    signals.append(signal("R03", context.in_window >= policy.velocity_count, policy.velocity_points,
                          f"Có {context.in_window} giao dịch tiền ra trong {policy.velocity_seconds // 60} phút."))
    signals.append(Signal("R04", "unavailable") if context.new_recipient is None else signal(
        "R04", context.new_recipient, policy.recipient_points, "Người nhận chưa từng có trong lịch sử của bạn."))
    signals.append(Signal("R05", "unavailable") if context.ml_anomaly is None else signal(
        "R05", context.ml_anomaly, policy.model_points, "Hệ thống nhận thấy giao dịch khác với thói quen chi tiêu của bạn."))
    signals.append(signal("R06", context.amount >= policy.absolute_vnd, policy.absolute_points,
                          f"Số tiền từ {money(policy.absolute_vnd)} trở lên."))
    return signals
