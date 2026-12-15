import json
from pathlib import Path
import pandas as pd
from finance_ml.schema import ForecastResult, AnomalyBatchResult
from finance_ml.reporting.review_export import export_manual_review_sample


def test_manual_review_export_has_top30_and_random30_with_reviewer_columns(tmp_path: Path):
    df = pd.DataFrame([
        {
            "transaction_id": f"tx_{i}",
            "user_id": "user_001",
            "timestamp": f"2026-08-{(i % 28) + 1:02d}T12:00:00+07:00",
            "amount_vnd": float((i + 1) * 10000),
            "category": "shopping",
            "anomaly_score": float(i) / 100.0,
            "is_anomaly": i >= 85,
            "reasons": ["Cao bất thường"] if i >= 85 else [],
        }
        for i in range(100)
    ])
    out_csv = export_manual_review_sample(df, tmp_path / "review.csv", top_k=30, random_k=30, seed=42)
    saved = pd.read_csv(out_csv)
    assert len(saved) == 60
    assert {"sample_group", "khoa_label", "duy_label", "reviewer_notes"}.issubset(saved.columns)
    assert (saved["sample_group"] == "top_alert").sum() == 30
    assert (saved["sample_group"] == "random_sample").sum() == 30


def test_contract_sample_jsons_validate_against_pydantic_schemas():
    ok = json.loads(Path("contracts/samples/forecast_response_ok.json").read_text(encoding="utf-8"))
    insuf = json.loads(Path("contracts/samples/forecast_response_insufficient.json").read_text(encoding="utf-8"))
    anom = json.loads(Path("contracts/samples/anomaly_response.json").read_text(encoding="utf-8"))
    ForecastResult.model_validate(ok)
    ForecastResult.model_validate(insuf)
    AnomalyBatchResult.model_validate(anom)


def test_eda_report_preserves_existing_stream_section_without_dotfile_cache(tmp_path: Path):
    from datetime import date
    from finance_ml.data.cleaning import clean_transactions
    from finance_ml.data.daily import aggregate_daily_spending
    from finance_ml.reporting.eda import generate_eda_artifacts
    from finance_ml.schema import DataManifest, ProfileWindow

    raw = pd.DataFrame([
        {"transaction_id": "t1", "user_id": "u1", "timestamp": "2026-01-01T10:00:00+07:00", "type": "expense", "amount_vnd": 123456.0, "category": "food", "is_internal_transfer": False}
    ])
    clean_df, _ = clean_transactions(raw)
    daily_df = aggregate_daily_spending(clean_df, {"u1": ProfileWindow(user_id="u1", tracking_start_date=date(2026, 1, 1), tracking_end_date=date(2026, 1, 2))})
    report_md = tmp_path / "docs" / "eda_report.md"

    m_syn = DataManifest(
        dataset_name="syn", source_type="synthetic", source_url_or_generator="gen", usage_terms="demo",
        generated_or_fetched_at="2026-11-25", version="1.0", seed=42, profile_count=1,
        min_date=date(2026, 1, 1), max_date=date(2026, 1, 2), total_transactions=1,
    )
    generate_eda_artifacts("synthetic", clean_df, daily_df, m_syn, tmp_path / "figs_syn", report_md)
    dotfile = report_md.parent / ".eda_sections.json"
    if dotfile.exists():
        dotfile.unlink()

    m_pub = DataManifest(
        dataset_name="pub", source_type="real_public", source_url_or_generator="kaggle", usage_terms="open",
        generated_or_fetched_at="2026-11-25", version="1.0", seed=None, profile_count=1,
        min_date=date(2026, 1, 1), max_date=date(2026, 1, 2), total_transactions=1,
    )
    generate_eda_artifacts("real_public", clean_df, daily_df, m_pub, tmp_path / "figs_pub", report_md)
    text = report_md.read_text(encoding="utf-8")
    assert "Chưa chạy EDA cho luồng này" not in text
    assert "gen" in text and "kaggle" in text


def test_model_card_renders_per_user_rolling_cv_and_test_audit_in_isolated_tmp(tmp_path: Path):
    from finance_ml.models.registry import set_active_pointer
    from finance_ml.reporting.model_card import render_model_card

    syn_dir = tmp_path / "artifacts" / "synthetic"
    b_dir = syn_dir / "models" / "v1.0.0"
    m_dir = syn_dir / "metrics"
    b_dir.mkdir(parents=True)
    m_dir.mkdir(parents=True)

    (b_dir / "metadata.json").write_text(
        json.dumps(
            {
                "version": "v1.0.0",
                "trained_at": "2026-11-25T13:03:19+07:00",
                "sklearn_version": "1.9.1",
                "seed": 42,
                "config_hash": "1968cd04cb6f343d",
                "forecast_fallback_used": False,
                "cutoffs": {
                    "train_start": "2026-01-01",
                    "train_end": "2026-06-29",
                    "val_start": "2026-06-30",
                    "val_end": "2026-08-28",
                    "test_start": "2026-08-29",
                    "test_end": "2026-10-27",
                },
            }
        ),
        encoding="utf-8",
    )
    set_active_pointer(syn_dir / "models" / "active.json", b_dir, "v1.0.0", "synthetic")

    sample_models = {
        "baseline_last_7d": {
            "mae_vnd": 2000000.0,
            "rmse_vnd": 3000000.0,
            "n_samples": 16,
            "per_user": {
                "user_001": {"mae_vnd": 1500000.0, "rmse_vnd": 2000000.0, "n_samples": 8},
                "user_002": {"mae_vnd": 2500000.0, "rmse_vnd": 3741657.0, "n_samples": 8},
            },
            "improvement_vs_baseline_pct": None,
            "meets_10pct_target": None,
        },
        "random_forest": {
            "mae_vnd": 500000.0,
            "rmse_vnd": 900000.0,
            "n_samples": 16,
            "per_user": {
                "user_001": {"mae_vnd": 400000.0, "rmse_vnd": 600000.0, "n_samples": 8},
                "user_002": {"mae_vnd": 600000.0, "rmse_vnd": 1122497.0, "n_samples": 8},
            },
            "improvement_vs_baseline_pct": 75.0,
            "meets_10pct_target": True,
        },
    }
    (m_dir / "validation_metrics.json").write_text(
        json.dumps(
            {
                "dataset": "synthetic",
                "model_version": "v1.0.0",
                "selected_forecast_model": "random_forest",
                "forecast_validation": sample_models,
                "rolling_cv": [
                    {
                        "fold": 1,
                        "train_end": "2026-04-30",
                        "val_start": "2026-05-01",
                        "val_end": "2026-06-09",
                        "models": {
                            "baseline_last_7d": {"mae_vnd": 2100000.0, "rmse_vnd": 3100000.0, "n_samples": 10},
                            "random_forest": {"mae_vnd": 550000.0, "rmse_vnd": 850000.0, "n_samples": 10},
                        },
                    }
                ],
                "anomaly_validation": {
                    "threshold": 0.076514,
                    "total_evaluated": 200,
                    "flagged_count": 10,
                    "alert_rate": 0.05,
                },
            }
        ),
        encoding="utf-8",
    )
    (m_dir / "test_evaluation_lock.json").write_text(
        json.dumps(
            {
                "unlock_count": 1,
                "history": [
                    {
                        "timestamp": "2026-12-13T14:00:00+07:00",
                        "reason": "Approved final evaluation (#17)",
                        "config_hash": "1968cd04cb6f343d",
                        "is_implementation_bugfix_rerun": False,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (m_dir / "test_metrics.json").write_text(
        json.dumps(
            {
                "dataset": "synthetic",
                "model_version": "v1.0.0",
                "selected_forecast_model": "random_forest",
                "unlock_count": 1,
                "forecast_test": sample_models,
                "anomaly_test": {
                    "threshold": 0.076514,
                    "total_evaluated": 195,
                    "flagged_count": 11,
                    "alert_rate": 11 / 195,
                },
            }
        ),
        encoding="utf-8",
    )

    card_md = render_model_card(tmp_path / "model_card.md", tmp_path / "artifacts").read_text(encoding="utf-8")
    assert "user_001" in card_md and "user_002" in card_md
    assert "Approved final evaluation (#17)" in card_md
    assert "11/195" in card_md
    assert "không phải xác suất gian lận" in card_md

    # A crash after writing the one-shot audit must never look like an unused test.
    (m_dir / "test_metrics.json").unlink()
    incomplete = render_model_card(tmp_path / "model_card.md", tmp_path / "artifacts").read_text(encoding="utf-8")
    assert "ĐÃ GHI NHẬN LẦN MỞ TEST" in incomplete
    assert "ĐANG KHÓA" not in incomplete
    assert "không coi là chưa mở hoặc tự chạy lại" in incomplete
