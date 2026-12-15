# Bàn giao Chương Báo cáo Dữ liệu/ML/Thực nghiệm và Slide Kỹ thuật — `N4-01` (#19)

> **Rà tích hợp 15/12/2026:** đã cập nhật kết quả test một lần sau xác nhận Khoa; audit và metrics tại [final-test/](../integration-review-20261215/final-test/README.md). Kết quả 60 mẫu mới là hai lượt AI được Khoa ủy quyền, không phải hai người độc lập; xem [hồ sơ phương pháp](../../qa/issue-14/ai-review-20261215/summary.json). Cấu hình/model vẫn v1.0.0; #19 còn chờ nghiệm thu PR #65; bảng số test đã được đối chiếu từ metrics.

- **Issue:** [#19 — `[N4-01]` Hoàn thiện chương dữ liệu/ML/thực nghiệm và slide kỹ thuật](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/19)
- **Người thực hiện:** Nhân (`@NhanTr`)
- **Người rà soát & ghép báo cáo tổng hợp:** Khoa (`@KhoaTryHard`)
- **Người ghép slide & kịch bản trình bày:** Duy (`@khanhduy123qwe-ux` — đồng bộ với [`docs/issue-27/`](../issue-27/README.md))
- **Nhánh bàn giao:** `docs/nhan-n4-ml-report-20261213-142932` (tạo từ `origin/develop` tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718`)
- **Phiên bản Model Active đối chiếu:** `v1.0.0` (`seed = 42`, `config_hash = 1968cd04cb6f343d`, SHA-256 `bundle.joblib`: `03ebf53ea3151afef3f019188c7d9d275d3895202ab31d7f627e1492bd21665f`)

---

## 1. Danh mục Tài liệu và Hình ảnh Bàn giao

### 1.1. Tài liệu viết mới trong gói `#19`
- **Chương báo cáo hoàn chỉnh (ghép vào Báo cáo cuối môn của Khoa):** [`chuong-du-lieu-ml-thuc-nghiem.md`](chuong-du-lieu-ml-thuc-nghiem.md)
- **Nội dung Slide kỹ thuật ML & Lời dẫn 3 phút (`05:00–08:00`, ghép vào `so-may-demo.pptx` của Duy):** [`slide-ml-ky-thuat.md`](slide-ml-ky-thuat.md)

### 1.2. Hệ thống biểu đồ & tệp nguồn số liệu gốc đã khóa (tái lập từ `seed = 42`)
| Hình / Tệp nguồn | Đường dẫn trong Repo | Nơi chèn đề xuất | Lệnh tái lập (không mở khóa `test`) |
| :--- | :--- | :--- | :--- |
| Xu hướng chi tiêu ngày (`EDA`) | [`artifacts/synthetic/figures/daily_spending_trend.png`](../../artifacts/synthetic/figures/daily_spending_trend.png) | Báo cáo Mục 1.3 | `uv run --no-sync python scripts/run_eda.py --dataset synthetic` |
| Tỷ trọng chi tiêu theo danh mục (`EDA`) | [`artifacts/synthetic/figures/category_share.png`](../../artifacts/synthetic/figures/category_share.png) | Báo cáo Mục 1.3 | `uv run --no-sync python scripts/run_eda.py --dataset synthetic` |
| Phân phối log số tiền giao dịch (`EDA`) | [`artifacts/synthetic/figures/amount_log_distribution.png`](../../artifacts/synthetic/figures/amount_log_distribution.png) | Báo cáo Mục 1.3 | `uv run --no-sync python scripts/run_eda.py --dataset synthetic` |
| So sánh Validation MAE 3 mô hình F3 | [`artifacts/synthetic/figures/forecast_val_comparison.png`](../../artifacts/synthetic/figures/forecast_val_comparison.png) | Báo cáo Mục 4.1 & Slide 6 | `uv run --no-sync python scripts/evaluate.py --dataset synthetic` |
| Phân phối điểm bất thường & ngưỡng F4 | [`artifacts/synthetic/figures/anomaly_score_distribution.png`](../../artifacts/synthetic/figures/anomaly_score_distribution.png) | Báo cáo Mục 4.2 & Slide 7 | `uv run --no-sync python scripts/evaluate.py --dataset synthetic` |
| Kết quả test cuối một lần | [Audit/metrics/log/hash](../integration-review-20261215/final-test/README.md) | Báo cáo Mục 4.3 và Slide 6–7 | Chỉ đọc kết quả đã lưu; không chạy unlock-test lại |
| Số liệu Validation & Rolling CV | [`artifacts/synthetic/metrics/validation_metrics.json`](../../artifacts/synthetic/metrics/validation_metrics.json) | Báo cáo Bảng 2, 3, 4 | Tự sinh cùng `scripts/evaluate.py` |
| Số liệu Benchmark bất thường chèn riêng | [`artifacts/synthetic/metrics/synthetic_anomaly_eval.json`](../../artifacts/synthetic/metrics/synthetic_anomaly_eval.json) | Báo cáo Bảng 5 | Tự sinh cùng `scripts/evaluate.py` |
| Độ trễ Python ML lượt final-test Windows (`25` lần) | [latency_benchmark.json](../integration-review-20261215/final-test/latency_benchmark.json) | Báo cáo Bảng 7 & Slide 8 | Đọc bằng chứng lượt chạy 15/12; macOS là số đo lịch sử riêng |
| Độ trễ HTTP API tích hợp (`20` lần/API) | [`docs/issue-27/demo/latency.json`](../issue-27/demo/latency.json) | Báo cáo Bảng 7 & Slide 8 | Từ bàn giao QA Flutter `#27` của Duy |

---

## 2. Bảng Đối soát Số liệu Khóa Giữa Mã nguồn — Báo cáo — Slide — Demo

Các số validation/benchmark/demo giữ nguồn lịch sử của Nhân/Duy. Bảng test và rà AI đã được Codex cập nhật từ nguồn mới sau xác nhận Khoa; test không phải số hiển thị trong video demo cũ tại `docs/issue-27/`.

| Chỉ số / Hạng mục | Giá trị chuẩn bắt buộc thống nhất | Nguồn xác thực |
| :--- | :--- | :--- |
| Quy mô tập `synthetic` | `9` hồ sơ (`8` hồ sơ 300 ngày + `1` hồ sơ ngắn 14 ngày), `4,182` giao dịch hợp lệ (`116` chuyển khoản nội bộ đã tách) | `docs/eda_report.md` |
| Mốc chia thời gian `60/20/20` | `train`: `01/01–29/06/2026` · `val`: `30/06–28/08/2026` · `test` *(đã đánh giá một lần)*: `29/08–27/10/2026` | `artifacts/synthetic/split_manifest.json` |
| Lịch sử tối thiểu & Tầm dự báo F3 | Tối thiểu **`28` ngày** lịch sử; dự báo tổng chi **`7` ngày tiếp theo** (VND); **không quy đổi 7 ngày thành tháng** | `configs/default.yaml`, `ML_INTEGRATION_CONTRACT.md` |
| Kết quả F3 Validation (`n = 64`) | Baseline MAE `2,325,125` · LinearReg MAE `1,009,690` (`+56.57%`) · **RandomForest MAE `500,308 VND` (`+78.48%`, RMSE `1,024,847 VND`)** | `validation_metrics.json` |
| Số dự báo Demo tài khoản `U001` | Ngày gốc `2026-08-21` → dự báo kỳ `22–28/08/2026`: **`709,187.02 VND`** (hiển thị làm tròn trên UI: **`709.187 VND`**) | `tests/test_api_ml.py`, `docs/issue-27/chuong-ui-kiem-thu.md` |
| Kết quả F4 Validation (`n = 782`) | `IsolationForest` (`threshold = 0.076514`), cảnh báo **`40 / 782` (`5.12%`)** — điểm bất thường **không phải xác suất gian lận** | `validation_metrics.json` |
| Kết quả F4 Chèn mô phỏng tách riêng (`n = 461`) | `48` bất thường chèn thật; báo `69` cảnh báo (`45` TP, `24` FP, `3` FN) → `Precision = 0.652`, `Recall = 0.938`, `F1 = 0.769` | `synthetic_anomaly_eval.json` |
| Trạng thái Tập `Test` & Rà validation `#14` | `unlock_count=1`; RF MAE 317,216.29 VND, cải thiện 86.40%; hai lượt AI 58 hợp lý + 2 thiếu ngữ cảnh/lượt theo ngoại lệ Khoa chốt | [Audit/metrics](../integration-review-20261215/final-test/README.md), `qa/issue-14/README.md` |
| Hiệu năng suy luận (`SLA <= 3.0s`) | Windows final-test (`25` lần, Py3.12.10): mean `210.35 ms`, **P95 `264.14 ms`**, max `267.96 ms`. Lịch sử macOS (`25` lần): P95 `75.60 ms`; HTTP (`20` lần/API): Forecast P95 `78.63 ms`, Anomaly P95 `147.39 ms` | [Windows](../integration-review-20261215/final-test/latency_benchmark.json); macOS: biên bản Nhân 13/12; HTTP: `docs/issue-27/demo/latency.json` |

---

## 3. Kết quả test đã đồng bộ

Lần mở test duy nhất sau xác nhận Khoa có `unlock_count=1`. Mục 4.3 của chương báo cáo, model card và nội dung slide dùng cùng `test_metrics.json`. Các lần diễn tập đọc kết quả đã lưu; không chạy `--unlock-test` để tái tạo báo cáo. Audit/log/hash nằm trong [final-test/](../integration-review-20261215/final-test/README.md).
