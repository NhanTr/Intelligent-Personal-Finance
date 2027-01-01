"""Every weight, threshold and time window of F4.1 in one checked place.

The weights are starting assumptions. They were never measured on real fraud, so a score is a
ranking of how carefully to look, not a probability that an account was taken over.
"""

from __future__ import annotations

from datetime import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
LEVELS: tuple[RiskLevel, ...] = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
ASK_LEVELS: tuple[RiskLevel, ...] = ("HIGH", "CRITICAL")


class RiskPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(default="risk-v1", min_length=1, max_length=40)
    # R01 night, R02 large for this person, R03 many in a row, R04 new recipient, R05 model, R06 large for anyone
    night_points: int = Field(default=15, ge=0, le=100)
    large_points: int = Field(default=25, ge=0, le=100)
    velocity_points: int = Field(default=30, ge=0, le=100)
    recipient_points: int = Field(default=15, ge=0, le=100)
    model_points: int = Field(default=30, ge=0, le=100)
    absolute_points: int = Field(default=25, ge=0, le=100)

    night_start: time = time(0, 0)
    night_end: time = time(5, 0)
    large_ratio: float = Field(default=5, gt=1)
    min_history: int = Field(default=5, ge=1)
    absolute_vnd: int = Field(default=10_000_000, gt=0)
    velocity_count: int = Field(default=5, ge=2)
    velocity_seconds: int = Field(default=300, ge=1)

    medium_from: int = Field(default=25, ge=1, le=100)
    high_from: int = Field(default=40, ge=1, le=100)
    critical_from: int = Field(default=70, ge=1, le=100)

    habit_night_points: int = Field(default=10, ge=0, le=100)
    habit_answers: int = Field(default=5, ge=1)
    habit_days: int = Field(default=30, ge=1)
    habit_tolerance: float = Field(default=0.25, gt=0, lt=1)

    @model_validator(mode="after")
    def _ordered(self) -> "RiskPolicy":
        if not self.medium_from < self.high_from < self.critical_from:
            raise ValueError("Risk levels must be in increasing order")
        if not self.night_start < self.night_end:
            raise ValueError("The night must start before it ends, on the same day")
        if self.habit_night_points > self.night_points:
            raise ValueError("A habit can only lower the night points")
        return self

    def level(self, score: int) -> RiskLevel:
        if score >= self.critical_from:
            return "CRITICAL"
        if score >= self.high_from:
            return "HIGH"
        return "MEDIUM" if score >= self.medium_from else "LOW"


def load_policy(path: str | None) -> RiskPolicy:
    """Defaults, or a JSON file with changed values. A wrong file stops the start instead of being ignored."""
    return RiskPolicy.model_validate_json(Path(path).read_text(encoding="utf-8")) if path else RiskPolicy()
