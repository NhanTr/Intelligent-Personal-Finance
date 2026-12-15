"""Rebuild the authorized AI review with causal context, without model scores.

The decisions below were reviewed by Codex from the prior-category context.
Both passes are AI work delegated by Khoa, not independent human labels.
"""

from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

import pandas as pd

from finance_ml.config import load_config
from finance_ml.data.synthetic import generate_synthetic_dataset


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "qa" / "issue-14" / "ai-review-20261215"
INSUFFICIENT = {"syn_user_002_00333", "syn_user_005_00370"}


def main():
    source = ROOT / "artifacts/synthetic/anomaly_manual_review_validation.csv"
    sheet = ROOT / "qa/issue-14/review-sheet.csv"
    samples = pd.read_csv(sheet, keep_default_na=False)
    source_rows = pd.read_csv(source, keep_default_na=False)
    assert len(samples) == 60 and samples.transaction_id.is_unique
    assert set(samples.transaction_id) == set(source_rows.transaction_id)
    cfg = load_config(ROOT / "configs/default.yaml")
    tx = generate_synthetic_dataset(cfg).transactions_df.copy()
    tx["timestamp"] = pd.to_datetime(tx.timestamp, utc=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    contexts, passes = [], {"khoa": [], "duy": []}
    for row in samples.to_dict("records"):
        ts = pd.Timestamp(row["timestamp"])
        prior = tx[(tx.user_id == row["user_id"]) & (tx.timestamp < ts)
                   & (tx.type == "expense") & (~tx.is_internal_transfer)]
        category = prior[prior.category == row["category"]].sort_values("timestamp")
        assert len(category) and (category.timestamp < ts).all()
        amount = float(row["amount_vnd"])
        median = float(category.amount_vnd.median())
        lower, upper = float(category.amount_vnd.min()), float(category.amount_vnd.max())
        recent = [{"id": r.transaction_id, "timestamp": r.timestamp.isoformat(),
                   "amount_vnd": float(r.amount_vnd)} for r in category.tail(5).itertuples()]
        label = "khong_du_ngu_canh" if row["transaction_id"] in INSUFFICIENT else "hop_ly"
        evidence = f"{len(category)} khoản cùng danh mục trước giao dịch; trung vị {median:.0f} VND; khoảng {lower:.0f}–{upper:.0f} VND."
        if label == "khong_du_ngu_canh":
            reason_a = evidence + " Lịch sử y tế thưa; thiếu mục đích/biên lai, chưa đủ căn cứ kết luận cần kiểm tra hay hợp lý."
            reason_b = "Không suy từ số tiền lớn sang bất thường. " + evidence + " Cần bối cảnh lần khám/thuốc; không có xác nhận chủ tài khoản."
        elif row["category"] in {"housing", "utilities"}:
            days = [pd.Timestamp(r["timestamp"]).tz_convert("Asia/Ho_Chi_Minh").day for r in recent]
            assert all(day == ts.day for day in days)
            reason_a = evidence + f" Khoản {amount:.0f} VND phù hợp chu kỳ ngày {ts.day} hàng tháng; chưa thấy lệch đáng kể."
            reason_b = f"Năm khoản gần nhất cùng ngày {ts.day} của tháng; " + evidence + " Chênh lệch hiện tại nhỏ so với nền cùng danh mục."
        else:
            assert 0 < amount <= upper * 1.10
            reason_a = evidence + f" Khoản {amount:.0f} VND nằm trong hoặc gần biên lịch sử; danh mục/giờ chi có ngữ cảnh phù hợp."
            reason_b = "Đối chiếu 5 khoản gần nhất và nền cùng danh mục. " + evidence + " Không có bằng chứng lệch đáng kể; đây là nhận xét kỹ thuật trên synthetic."
        contexts.append({"transaction_id": row["transaction_id"], "user_id": row["user_id"],
            "timestamp": ts.isoformat(), "prior_same_category_count": len(category),
            "median_vnd": median, "min_vnd": lower, "max_vnd": upper, "recent_prior_transactions": recent})
        for role, reason in [("khoa", reason_a), ("duy", reason_b)]:
            passes[role].append({**row, "label": label, "notes": reason,
                "actual_reviewer": "Codex AI (authorized by Khoa)", "delegated_role": role,
                "human_independent": "false"})
    for role, rows in passes.items():
        with (OUTPUT / f"{role}-delegated.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows)
    (OUTPUT / "causal-context.json").write_text(json.dumps(contexts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    mapped = {role: {r["transaction_id"]: r for r in rows} for role, rows in passes.items()}
    merged = source_rows.copy()
    for idx, row in merged.iterrows():
        tid = row["transaction_id"]
        merged.at[idx, "khoa_label"] = mapped["khoa"][tid]["label"]
        merged.at[idx, "duy_label"] = mapped["duy"][tid]["label"]
        merged.at[idx, "reviewer_notes"] = "Both labels: delegated Codex AI review, not independent human reviewers. See causal-context.json and original passes."
    merged.to_csv(OUTPUT / "reviewed-validation.csv", index=False, lineterminator="\n")
    summary = {"performed_on": "2026-12-15", "actual_reviewer": "Codex AI", "authorization": "Khoa delegated both roles in this session",
        "independent_human_reviews": 0, "config_hash": cfg.config_hash(), "seed": cfg.seed,
        "source_sha256_lf": hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "sample_count": 60, "labels_by_pass": {k: dict(Counter(r["label"] for r in v)) for k, v in passes.items()},
        "by_sampling_group": {str(group): dict(Counter(part.khoa_label)) for group, part in merged.groupby("sample_group")},
        "disagreements": int((merged.khoa_label != merged.duy_label).sum()),
        "limitation": "Same AI and context for both passes; agreement is not inter-rater reliability, accuracy, fraud detection performance or independent human acceptance. No retraining or threshold tuning uses these labels."}
    (OUTPUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
