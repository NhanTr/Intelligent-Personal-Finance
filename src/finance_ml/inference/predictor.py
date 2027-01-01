"""Public Python inference functions for F4 anomaly detection."""

from __future__ import annotations

import pandas as pd

from finance_ml.data.cleaning import clean_transactions
from finance_ml.inference.loader import LoadedBundle
from finance_ml.models.anomaly import score_expense_anomalies
from finance_ml.schema import AnomalyBatchResult, AnomalyItem


def detect_anomalies(
    transactions_df: pd.DataFrame,
    user_id: str,
    bundle: LoadedBundle,
    target_transaction_ids: list[str] | None = None,
) -> AnomalyBatchResult:
    if bundle.fallback_only or bundle.bundle is None:
        return AnomalyBatchResult(
            status="model_unavailable",
            user_id=str(user_id),
            model_version=bundle.version,
            threshold=None,
            total_evaluated=0,
            flagged_count=0,
            items=[],
        )

    if transactions_df.empty or "user_id" not in transactions_df.columns:
        return AnomalyBatchResult(
            status="ok",
            user_id=str(user_id),
            model_version=bundle.bundle.version,
            threshold=bundle.bundle.anomaly_detector.threshold,
            total_evaluated=0,
            flagged_count=0,
            items=[],
        )

    user_raw = transactions_df[transactions_df["user_id"].astype(str) == str(user_id)]
    user_clean, _ = clean_transactions(user_raw)
    exp_df = user_clean[(user_clean["type"] == "expense") & (~user_clean["is_internal_transfer"])].copy()

    if exp_df.empty:
        return AnomalyBatchResult(
            status="ok",
            user_id=str(user_id),
            model_version=bundle.bundle.version,
            threshold=bundle.bundle.anomaly_detector.threshold,
            total_evaluated=0,
            flagged_count=0,
            items=[],
        )

    scored = score_expense_anomalies(exp_df, bundle.bundle.anomaly_detector)
    if target_transaction_ids is not None:
        wanted = {str(tid) for tid in target_transaction_ids}
        scored = scored[scored["transaction_id"].astype(str).isin(wanted)].reset_index(drop=True)

    items = [
        AnomalyItem(
            transaction_id=str(row["transaction_id"]),
            timestamp=pd.Timestamp(row["timestamp"]).to_pydatetime(),
            amount_vnd=float(row["amount_vnd"]),
            category=str(row["category"]),
            anomaly_score=round(float(row["anomaly_score"]), 6),
            threshold=round(float(row["threshold"]), 6),
            is_anomaly=bool(row["is_anomaly"]),
            reasons=list(row["reasons"]),
        )
        for _, row in scored.iterrows()
    ]
    flagged_cnt = sum(1 for it in items if it.is_anomaly)
    return AnomalyBatchResult(
        status="ok",
        user_id=str(user_id),
        model_version=bundle.bundle.version,
        threshold=round(float(bundle.bundle.anomaly_detector.threshold), 6),
        total_evaluated=len(items),
        flagged_count=flagged_cnt,
        items=items,
    )
