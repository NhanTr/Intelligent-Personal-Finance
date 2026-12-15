"""F2 statistics and F5 assumptions from HTTP contract 0.2.0."""

from datetime import date, datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from finance_ml.schema import CANONICAL_CATEGORIES
from .models import ID_PATTERN, StrictModel


CategoryCode = Literal[*CANONICAL_CATEGORIES]
NonnegativeMoney = Annotated[int, Field(ge=0, le=9_007_199_254_740_991)]
ComparisonStatus = Literal["comparable", "no_previous_spending", "new_spending"]


class StatsFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date | None = None
    end_date: date | None = None

    @field_validator("start_date", "end_date", mode="before")
    @classmethod
    def calendar_date(cls, value: str) -> date:
        if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
            raise ValueError("Use a YYYY-MM-DD date")
        return date.fromisoformat(value)

    @model_validator(mode="after")
    def paired_ordered_dates(self) -> "StatsFilters":
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Supply both start_date and end_date, or neither")
        if self.start_date is not None and self.start_date > self.end_date:
            raise ValueError("end_date cannot precede start_date")
        return self


class Period(StrictModel):
    start_date: date | None
    end_date: date | None


class Totals(StrictModel):
    income_vnd: int = Field(ge=0)
    expense_vnd: int = Field(ge=0)
    balance_vnd: int


class CategoryStat(StrictModel):
    category: CategoryCode
    expense_vnd: int = Field(ge=0)
    share: float = Field(ge=0, le=1)


class WeeklyStat(StrictModel):
    week_start_date: date
    income_vnd: int = Field(ge=0)
    expense_vnd: int = Field(ge=0)


class CategoryChange(StrictModel):
    category: CategoryCode
    previous_expense_vnd: int = Field(ge=0)
    current_expense_vnd: int = Field(ge=0)
    change_percent: float | None
    status: ComparisonStatus
    is_strong_increase: bool


class Comparison(StrictModel):
    previous_period: Period
    previous_expense_vnd: int = Field(ge=0)
    current_expense_vnd: int = Field(ge=0)
    change_percent: float | None
    status: ComparisonStatus
    categories: list[CategoryChange]


class StatsResult(StrictModel):
    user_id: str = Field(min_length=1, max_length=128, pattern=ID_PATTERN)
    unit: Literal["VND"] = "VND"
    period: Period
    totals: Totals
    categories: list[CategoryStat]
    weeks: list[WeeklyStat]
    comparison: Comparison | None


class BudgetInput(StrictModel):
    monthly_income_vnd: NonnegativeMoney
    essential_expense_vnd: NonnegativeMoney
    discretionary_expense_vnd: NonnegativeMoney
    target_vnd: NonnegativeMoney
    current_savings_vnd: NonnegativeMoney


class Budget(BudgetInput):
    user_id: str = Field(min_length=1, max_length=128, pattern=ID_PATTERN)
    updated_at: datetime


class BudgetResult(StrictModel):
    status: Literal["configured", "not_configured"]
    budget: Budget | None
