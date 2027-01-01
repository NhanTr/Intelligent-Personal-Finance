"""Chronological split cutoffs and transaction assignment."""

from __future__ import annotations

from datetime import date
import pandas as pd
from pydantic import BaseModel

from finance_ml.schema import VN_TZ


class TimeSplitCutoffs(BaseModel):
    train_start: date
    train_end: date
    val_start: date
    val_end: date
    test_start: date
    test_end: date


def compute_time_cutoffs(
    daily_df: pd.DataFrame,
    ratios: tuple[float, float, float] = (0.6, 0.2, 0.2),
) -> TimeSplitCutoffs:
    unique_dates = sorted(pd.Series(daily_df["date"]).unique())
    n = len(unique_dates)
    if n < 30:
        raise ValueError(f"Need at least 30 unique dates for chronological split, got {n}")

    r_train, r_val, _ = ratios
    train_end_idx = max(0, int(round(n * r_train)) - 1)
    val_end_idx = max(train_end_idx + 1, int(round(n * (r_train + r_val))) - 1)
    val_end_idx = min(val_end_idx, n - 2)

    return TimeSplitCutoffs(
        train_start=unique_dates[0],
        train_end=unique_dates[train_end_idx],
        val_start=unique_dates[train_end_idx + 1],
        val_end=unique_dates[val_end_idx],
        test_start=unique_dates[val_end_idx + 1],
        test_end=unique_dates[-1],
    )


def assign_transaction_splits(tx_df: pd.DataFrame, cutoffs: TimeSplitCutoffs) -> pd.DataFrame:
    if tx_df.empty:
        out = tx_df.copy()
        out["split"] = pd.Series(dtype="object")
        return out

    out = tx_df.copy()
    tx_dates = pd.to_datetime(out["timestamp"], utc=True).dt.tz_convert(VN_TZ).dt.date
    splits: list[str | None] = []
    for d in tx_dates:
        if cutoffs.train_start <= d <= cutoffs.train_end:
            splits.append("train")
        elif cutoffs.val_start <= d <= cutoffs.val_end:
            splits.append("validation")
        elif cutoffs.test_start <= d <= cutoffs.test_end:
            splits.append("test")
        else:
            splits.append(None)
    out["split"] = splits
    return out[out["split"].notna()].reset_index(drop=True)
