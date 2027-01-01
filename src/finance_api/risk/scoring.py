"""Add the signals into one score from 0 to 100."""

from __future__ import annotations

from .rules import Signal


def total(signals: list[Signal]) -> int:
    """R02 and R06 both speak about the amount, so only the larger of the two counts."""
    points = {signal.code: signal.points for signal in signals}
    return min(100, points.pop("R01", 0) + max(points.pop("R02", 0), points.pop("R06", 0)) + sum(points.values()))
