"""Model Card markdown renderer keeping synthetic and real_public strictly separated."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from finance_ml.models.registry import resolve_pointer_bundle_dir


def _format_stream_card(dataset_name: str, ds_dir: Path) -> str:
    label = (
        "Luồng A — Mô phỏng Đa người dùng VND (`synthetic` — Minh họa kỹ thuật)"
        if dataset_name == "synthetic"
        else "Luồng B — Dữ liệu Công khai Kaggle (`real_public` — Benchmark thực tế 1 hộ gia đình)"
    )
    active_ptr = ds_dir / "models" / "active.json"
    val_path = ds_dir / "metrics" / "validation_metrics.json"
    test_path = ds_dir / "metrics" / "test_metrics.json"
    lock_path = ds_dir / "metrics" / "test_evaluation_lock.json"
    inj_path = ds_dir / "metrics" / "synthetic_anomaly_eval.json"
    lat_path = ds_dir / "metrics" / "latency_benchmark.json"

    if not active_ptr.exists() or not val_path.exists():
        return f"## {label}\n\n*Chưa có mô hình huấn luyện cho luồng `{dataset_name}`.*\n"

    ptr = json.loads(active_ptr.read_text(encoding="utf-8"))
    meta = json.loads((resolve_pointer_bundle_dir(active_ptr) / "metadata.json").read_text(encoding="utf-8"))
    val = json.loads(val_path.read_text(encoding="utf-8"))

    lines: list[str] = [
        f"## {label}",
        "",
        f"- **Phiên bản đang kích hoạt (`active`):** `{ptr['version']}`",
        f"- **Thời điểm huấn luyện:** `{meta.get('trained_at')}` | **scikit-learn:** `{meta.get('sklearn_version')}` | **Seed:** `{meta.get('seed')}` | **Config hash:** `{meta.get('config_hash', 'n/a')}`",
        f"- **Mốc chia tập (60/20/20):** `{json.dumps(meta.get('cutoffs', {}), ensure_ascii=False)}`",
    ]

    anom_v: dict[str, Any] = val["anomaly_validation"]
    lines.extend(
        [
            "",
            "### Kết quả F4 (Isolation Forest) trên Validation",
            f"- **Ngưỡng bất thường (`threshold`):** `{float(anom_v['threshold']):.6f}`",
            f"- **Tỷ lệ cảnh báo trên Validation:** `{float(anom_v['alert_rate']) * 100:.2f}%` (`{anom_v['flagged_count']}/{anom_v['total_evaluated']}` giao dịch)",
            "- **Lưu ý nghiệp vụ:** Điểm bất thường không phải xác suất gian lận; chỉ cảnh báo để người dùng xem xét và xác nhận đúng/sai.",
        ]
    )

    if inj_path.exists():
        inj = json.loads(inj_path.read_text(encoding="utf-8"))
        lines.extend(
            [
                "",
                "### Kết quả Nhóm Kiểm thử Chèn Bất thường Mô phỏng (Tách riêng)",
                f"- **Precision:** `{inj['precision']:.3f}` | **Recall:** `{inj['recall']:.3f}` | **F1:** `{inj['f1']:.3f}` | **Số cảnh báo:** `{inj['alert_count']}/{inj['total_evaluated']}`",
            ]
        )

    if lat_path.exists():
        lat = json.loads(lat_path.read_text(encoding="utf-8"))
        lines.extend(
            [
                "",
                "### Hiệu năng Suy luận (1 người dùng sau khi nạp mô hình)",
                f"- **Số lần đo:** `{lat['n_runs']}` | **Mean:** `{lat['mean_latency_sec']*1000:.2f} ms` | **P95:** `{lat['p95_latency_sec']*1000:.2f} ms` | **Max:** `{lat['max_latency_sec']*1000:.2f} ms` (Mục tiêu `<= 3.0s`: `{'Đạt' if lat['meets_3s_sla'] else 'Chưa đạt'}`)",
                f"- **Cấu hình máy:** `{lat['machine_info']['platform']} ({lat['machine_info']['machine']}) — Python {lat['machine_info']['python_version']}`",
            ]
        )

    lines.append("")
    lines.append("### Kết quả trên Tập Test Độc lập")
    if not test_path.exists() and lock_path.exists():
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
        lines.extend([
            "- **Trạng thái:** **ĐÃ GHI NHẬN LẦN MỞ TEST, CHƯA CÓ KẾT QUẢ HOÀN CHỈNH**.",
            f"- **Số lần mở khóa đã ghi audit:** `{lock_data.get('unlock_count', 'n/a')}`.",
            "- Giữ audit và log lỗi để đối chiếu; không coi là chưa mở hoặc tự chạy lại.",
        ])
    elif not test_path.exists():
        lines.append(
            "- **Trạng thái:** **ĐANG KHÓA (Quy tắc 2A — Pre-Test / Validation Ready)** — Tập `test` chưa mở để bảo toàn tính độc lập tuyệt đối. Khi nhóm chốt cấu hình cuối, chạy `scripts/evaluate.py --dataset "
            f"{dataset_name} --unlock-test --reason '<lý do>'` đúng 1 lần để cập nhật mục này."
        )
    else:
        t_data = json.loads(test_path.read_text(encoding="utf-8"))
        lines.append(f"- **Số lần mở khóa Test (`unlock_count`):** `{t_data['unlock_count']}`")
        if lock_path.exists():
            lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
            last_hist = (lock_data.get("history") or [{}])[-1]
            lines.append(
                f"- **Dấu vết kiểm toán (`test_evaluation_lock.json`):** thời điểm `{last_hist.get('timestamp', 'n/a')}` | `config_hash = {last_hist.get('config_hash', 'n/a')}` | lý do: `{last_hist.get('reason', 'n/a')}`"
            )
        anom_t = t_data.get("anomaly_test")
        if anom_t:
            lines.extend(
                [
                    "",
                    "#### Kết quả F4 (Isolation Forest) trên Tập Test Độc lập",
                    f"- **Ngưỡng bất thường đã khóa từ Validation (`threshold`):** `{float(anom_t['threshold']):.6f}`",
                    f"- **Tỷ lệ cảnh báo trên Test:** `{float(anom_t['alert_rate']) * 100:.2f}%` (`{anom_t['flagged_count']}/{anom_t['total_evaluated']}` giao dịch chi tiêu không phải chuyển khoản nội bộ)",
                    "- **Ranh giới diễn giải:** Kết quả trên dữ liệu `synthetic` chỉ mang tính minh họa kỹ thuật; điểm bất thường **không phải xác suất gian lận** và được báo cáo tách biệt khỏi nhóm chèn bất thường mô phỏng cũng như phiếu rà thủ công.",
                ]
            )
    lines.append("")
    return "\n".join(lines)


def render_model_card(out_path: Path, artifacts_root: Path) -> Path:
    out_path = Path(out_path)
    artifacts_root = Path(artifacts_root)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    syn_block = _format_stream_card("synthetic", artifacts_root / "synthetic")
    pub_block = _format_stream_card("real_public", artifacts_root / "real_public")

    content = "\n".join(
        [
            "# Model Card — Cảnh báo giao dịch bất thường (F4)",
            "",
            "## 1. Mục tiêu và Phạm vi Sử dụng",
            "- **F4 (Isolation Forest):** Chấm điểm mức độ bất thường cho từng giao dịch chi tiêu (không tính chuyển khoản nội bộ) kèm lời giải thích ngữ cảnh để người dùng tự kiểm tra.",
            "- **Giới hạn quan trọng:**",
            "  - Điểm bất thường **không phải** xác suất gian lận; hệ thống tuyệt đối không tự xóa hay chặn giao dịch.",
            "  - Kết quả trên dữ liệu mô phỏng (`synthetic`) chỉ mang tính minh họa kỹ thuật, không chứng minh hiệu quả thực tế bên ngoài.",
            "",
            syn_block,
            "---",
            "",
            pub_block,
        ]
    )
    out_path.write_text(content, encoding="utf-8")
    return out_path
