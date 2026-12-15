# Bàn giao Chương Báo cáo Dữ liệu/ML/Thực nghiệm và Slide Kỹ thuật — `N4-01` (#19)

> **Rà tích hợp 15/12/2026:** đây là bàn giao chương/slide ở trạng thái trước đánh giá test cuối. Kết quả 60 mẫu mới là hai lượt AI được Khoa ủy quyền, không phải hai người độc lập; xem [hồ sơ phương pháp](../../qa/issue-14/ai-review-20261215/summary.json). Cấu hình/model vẫn v1.0.0; #19 còn mở đến khi đối chiếu kết quả test và nghiệm thu cuối.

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
| Số liệu Validation & Rolling CV | [`artifacts/synthetic/metrics/validation_metrics.json`](../../artifacts/synthetic/metrics/validation_metrics.json) | Báo cáo Bảng 2, 3, 4 | Tự sinh cùng `scripts/evaluate.py` |
| Số liệu Benchmark bất thường chèn riêng | [`artifacts/synthetic/metrics/synthetic_anomaly_eval.json`](../../artifacts/synthetic/metrics/synthetic_anomaly_eval.json) | Báo cáo Bảng 5 | Tự sinh cùng `scripts/evaluate.py` |
| Độ trễ suy luận Python ML (`25` lần) | [`artifacts/synthetic/metrics/latency_benchmark.json`](../../artifacts/synthetic/metrics/latency_benchmark.json) | Báo cáo Bảng 7 & Slide 8 | Tự sinh cùng `scripts/evaluate.py` |
| Độ trễ HTTP API tích hợp (`20` lần/API) | [`docs/issue-27/demo/latency.json`](../issue-27/demo/latency.json) | Báo cáo Bảng 7 & Slide 8 | Từ bàn giao QA Flutter `#27` của Duy |

---

## 2. Bảng Đối soát Số liệu Khóa Giữa Mã nguồn — Báo cáo — Slide — Demo

Mọi con số trích dẫn trong báo cáo và slide đã được đối chiếu khớp 100% với tệp JSON gốc và màn hình Flutter Demo tại `docs/issue-27/`:

| Chỉ số / Hạng mục | Giá trị chuẩn bắt buộc thống nhất | Nguồn xác thực |
| :--- | :--- | :--- |
| Quy mô tập `synthetic` | `9` hồ sơ (`8` hồ sơ 300 ngày + `1` hồ sơ ngắn 14 ngày), `4,182` giao dịch hợp lệ (`116` chuyển khoản nội bộ đã tách) | `docs/eda_report.md` |
| Mốc chia thời gian `60/20/20` | `train`: `01/01–29/06/2026` · `val`: `30/06–28/08/2026` · `test` *(đang khóa)*: `29/08–27/10/2026` | `artifacts/synthetic/split_manifest.json` |
| Lịch sử tối thiểu & Tầm dự báo F3 | Tối thiểu **`28` ngày** lịch sử; dự báo tổng chi **`7` ngày tiếp theo** (VND); **không quy đổi 7 ngày thành tháng** | `configs/default.yaml`, `ML_INTEGRATION_CONTRACT.md` |
| Kết quả F3 Validation (`n = 64`) | Baseline MAE `2,325,125` · LinearReg MAE `1,009,690` (`+56.57%`) · **RandomForest MAE `500,308 VND` (`+78.48%`, RMSE `1,024,847 VND`)** | `validation_metrics.json` |
| Số dự báo Demo tài khoản `U001` | Ngày gốc `2026-08-21` → dự báo kỳ `22–28/08/2026`: **`709,187.02 VND`** (hiển thị làm tròn trên UI: **`709.187 VND`**) | `tests/test_api_ml.py`, `docs/issue-27/chuong-ui-kiem-thu.md` |
| Kết quả F4 Validation (`n = 782`) | `IsolationForest` (`threshold = 0.076514`), cảnh báo **`40 / 782` (`5.12%`)** — điểm bất thường **không phải xác suất gian lận** | `validation_metrics.json` |
| Kết quả F4 Chèn mô phỏng tách riêng (`n = 461`) | `48` bất thường chèn thật; báo `69` cảnh báo (`45` TP, `24` FP, `3` FN) → `Precision = 0.652`, `Recall = 0.938`, `F1 = 0.769` | `synthetic_anomaly_eval.json` |
| Trạng thái Tập `Test` & Rà thủ công `#14` | Tập `test` **ĐANG KHÓA (`unlock_count = 0`)** chờ chốt `#17` ([PR #59](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/59)); phiếu 60 mẫu `#14` đang chờ đối chiếu 2 lượt độc lập | `docs/model_card.md`, `qa/issue-14/README.md` |
| Hiệu năng suy luận (`SLA <= 3.0s`) | Python ML (`25` lần, macOS arm64 Py3.12.11): `Mean = 71.00 ms`, **`P95 = 75.60 ms`**, `Max = 103.50 ms`; HTTP API (`20` lần/API): Forecast **`P95 = 78.63 ms`**, Anomaly **`P95 = 147.39 ms`** | `latency_benchmark.json`, `docs/issue-27/demo/latency.json` |

---

## 3. Quy trình Cập nhật 1 Dòng Sau Khi Mở Khóa Tập `Test` tại `#17`

Để tuân thủ tuyệt đối nguyên tắc **không mở khóa tập `test` chỉ để viết báo cáo**, mục kết quả tập `test` độc lập trong chương báo cáo hiện ghi đúng trạng thái khóa kiểm toán (`unlock_count = 0`). Ngay sau khi `@KhoaTryHard` phê duyệt khóa cấu hình tại `#17` và chạy lệnh 1-shot `--unlock-test`, chỉ cần chép bảng `test_metrics.json` vào khung chờ sẵn ở **Mục 4.3** của `chuong-du-lieu-ml-thuc-nghiem.md` mà không thay đổi bất kỳ lập luận, mô hình hay ngưỡng nào.
