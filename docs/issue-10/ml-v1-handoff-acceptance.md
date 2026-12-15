# Biên bản Nghiệm thu và Bàn giao Dữ liệu, Mô hình `v1.0.0` và Hợp đồng Tích hợp ML — `N1-01` (#10)

- **Issue:** [#10 — `[N1-01]` Nghiệm thu và bàn giao dữ liệu, model v1.0.0 và contract đã có](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/10)
- **Người thực hiện:** Nhân (`@NhanTr`)
- **Người rà soát:** Khoa (`@KhoaTryHard`)
- **Nhánh bàn giao:** `docs/nhan-n1-ml-handoff-20261212-232427` (tạo từ `origin/develop` tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718`)
- **Thời điểm kiểm chứng:** `2026-12-12 23:25–23:30 Asia/Saigon (UTC+7)`
- **Phạm vi:** Kiểm kê, tái lập và nghiệm thu kỹ thuật toàn bộ tài sản dữ liệu, mô hình `v1.0.0` và hợp đồng tích hợp `F3/F4/feedback` đã xây dựng để bàn giao cho `K2–K4`, `D2–D4` và mở đường cho `#14`, `#17`, `#18`. **Không làm lại pipeline `N2` và tuyệt đối không mở khóa tập `test` độc lập cuối kỳ.**

---

## 1. Kiểm kê Nguồn Dữ liệu, Cấu hình, Chia tập, Đặc trưng và Bundle Active

### 1.1. Nguồn dữ liệu và điều kiện sử dụng
- **Luồng đang kích hoạt (`dataset_name = "synthetic"`):** Sinh từ `finance_ml.data.synthetic.generate_synthetic_dataset` theo cấu hình `configs/default.yaml`.
  - **Điều kiện sử dụng:** Bộ dữ liệu mô phỏng học thuật nội bộ phục vụ kiểm thử kỹ thuật luồng đa người dùng bằng **VND**; không chứa bất kỳ dữ liệu cá nhân thật (PII) chưa ẩn danh nào, và **không dùng làm bằng chứng hiệu quả thực tế bên ngoài**.
  - **Quy mô và độ bao phủ thời gian:**
    - **9 hồ sơ ẩn danh:** 8 hồ sơ cốt lõi (`user_001`..`user_008`, theo dõi đủ **300 ngày** từ `2026-01-01` đến `2026-10-27`) + 1 hồ sơ ngắn lịch sử (`user_short_001`, **14 ngày** `< 28` ngày tối thiểu để kiểm thử trạng thái `insufficient_data`).
    - **Tổng giao dịch hợp lệ:** `4,182` giao dịch (trong đó `116` giao dịch chuyển khoản nội bộ `is_internal_transfer = true` được tách riêng để không cộng trùng vào chi tiêu ngày và không chấm bất thường chi tiêu).
    - **Tỷ lệ dòng lỗi bị loại trên tập chuẩn:** `0.00%`; **tỷ lệ ngày chi = 0 VND trong cửa sổ theo dõi:** `19.88%` (chỉ điền `0` bên trong `[tracking_start_date, tracking_end_date]`).
  - **Tài liệu EDA & Từ điển dữ liệu:** [`docs/eda_report.md`](../eda_report.md), [`docs/data_dictionary.md`](../data_dictionary.md), cùng 3 biểu đồ tại `artifacts/synthetic/figures/` (`daily_spending_trend.png`, `category_share.png`, `amount_log_distribution.png`).

### 1.2. Cấu hình khóa, Seed, Chia tập Thời gian và Đặc trưng Nhân quả
- **Tệp cấu hình:** [`configs/default.yaml`](../../configs/default.yaml) (`seed = 42`, `timezone = "Asia/Ho_Chi_Minh"`, `config_hash = "1968cd04cb6f343d"`).
- **Mốc chia tập theo thời gian cố định (`split_ratios = [0.6, 0.2, 0.2]`):**
  - `train`: `2026-01-01` → `2026-06-29`
  - `validation`: `2026-06-30` → `2026-08-28`
  - `test` *(ĐANG KHÓA)*: `2026-08-29` → `2026-10-27`
- **Đặc trưng nhân quả (`date <= origin_date` cho F3; `timestamp < current_tx.timestamp` cho F4):**
  - **F3 (`FORECAST_FEATURE_COLUMNS`, yêu cầu `>= 28` ngày lịch sử, nhãn `target_next_7d_vnd` trên `[t+1, t+7]`):** `spend_last_7d`, `spend_last_14d`, `spend_last_28d`, `daily_mean_7d`, `daily_std_7d`, `daily_mean_28d`, `daily_std_28d`, `tx_count_7d`, `tx_count_28d`, `zero_spend_days_28d`, `essential_share_28d`, `origin_day_of_week`, `origin_day_of_month`, `days_to_month_end`, `spans_month_start`, `spans_month_end`.
  - **F4 (`IsolationForest`, `n_estimators = 200`, `validation_quantile = 0.95`):** `log_amount`, `user_amount_ratio`, `user_amount_zscore`, `user_cat_amount_ratio`, `tx_freq_24h`, `tx_freq_7d`, `hour_of_day`, `is_weekend` và One-Hot danh mục (`handle_unknown="ignore"`). Hồ sơ có `< 5` giao dịch lịch sử tự động fallback về thống kê `train` để không rò rỉ tương lai.

### 1.3. Kiểm kê Bundle Active và Hash SHA-256 Đối chiếu Đa Nền tảng

| Tệp bàn giao (Đường dẫn tương đối) | Vai trò | SHA-256 (`LF` — macOS/Linux/CI) | Ghi chú đối chiếu (`CRLF` Windows nếu khác) |
| :--- | :--- | :--- | :--- |
| `artifacts/models/active.json` | Con trỏ phiên bản model active chung | `502964d296162dfbd2e2c1be3238f895c30ab939ef443c703ea12aed6889890c` | Trỏ tới `artifacts/synthetic/models/v1.0.0` |
| `artifacts/synthetic/models/v1.0.0/bundle.joblib` | File nhị phân model bundle `v1.0.0` | `03ebf53ea3151afef3f019188c7d9d275d3895202ab31d7f627e1492bd21665f` | File nhị phân — bất biến mọi OS |
| `artifacts/synthetic/models/v1.0.0/metadata.json` | Siêu dữ liệu huấn luyện & validation `v1.0.0` | `7cd5f82c112a78afeaabd12dd523c2fdd88f08142f3fc3db26bffaa7e74a2d43` | `trained_at = 2026-11-25T13:03:19.368894+07:00` |
| `artifacts/synthetic/anomaly_manual_review_validation.csv` | Bộ 60 mẫu validation phục vụ rà độc lập `#14` | `2d185b02fc3c1231387fba8605fd6c36e1ef9b1b7ac9231a2c7cb37eaea067f7` | `CRLF`: `b803e80c4ab4f569f4e02761ec175d69262079fbde1dca3d71ecabf59479632e` *(khớp 100% biên bản `qa/issue-14/README.md` của Duy)* |
| `data/demo/demo_transactions_valid.csv` | Nguồn CSV demo 200 dòng gốc từ `N1/N2` | `ce02928270337a1dbd98647f9f79d6acea717e7479d694d84169ec55d711b5ad` | `CRLF`: `e7b54e442cf47501ebf9258439ffbf7ec9cef20651b2fa8e19a572cd806e4850` *(khớp 100% báo cáo PR #36 của Khoa)* |
| `contracts/samples/http_demo_transactions_200.csv` | Bản CSV canonical 200 dòng (chuẩn ISO `T`, khóa `eol=lf`) | `d2798fd33a1c4d41363239202461a41764fb559bb559603eda790573eba734b2` | Khớp byte-for-byte trên mọi OS với PR #36 |
| `data/demo/k1_demo_manifest.json` | Manifest seed demo 3 user (`as_of = 2026-08-21`) | `e40d9f86536d2f5df4c01c2c7de5f6be629df2163eaef08586318529370eb390` | Cửa sổ dự báo demo `22–28/08/2026` nằm trước tập `test` |
| `data/demo/k1_demo_transactions.csv` | Snapshot `1,191` giao dịch demo của 3 user | `9f5f9dba17c72649ea803341a686c8c1257e9763f2a1f4e655cb037725f67252` | Đến hết ngày `2026-08-21` |

### 1.4. Lệnh Tái lập Chuẩn (Không mở khóa tập `test`)
```bash
# 1. Đồng bộ môi trường Python 3.12 khóa phụ thuộc theo uv.lock
uv sync --python 3.12 --frozen

# 2. Chạy toàn bộ bộ kiểm thử CI của nhóm (không gọi --unlock-test)
python3 scripts/ci/run_tests.py

# 3. Các lệnh tái tạo dữ liệu / EDA / huấn luyện validation (khi cần tái lập pipeline từ seed=42)
uv run --python 3.12 --frozen --no-sync python scripts/generate_data.py
uv run --python 3.12 --frozen --no-sync python scripts/run_eda.py --dataset synthetic
uv run --python 3.12 --frozen --no-sync python scripts/train.py --dataset synthetic --version v1.0.0
```

---

## 2. Minh chứng Nạp/Suy luận Bundle `v1.0.0` trên Python 3.12 Khóa Phụ thuộc

### 2.1. Phiên bản môi trường và thư viện thực nghiệm
- **Hệ điều hành & Runtime:** `macOS-27.2.1-arm64-arm-64bit` · `Python 3.12.11` · `uv 0.12.1` (`uv.lock` khớp `requirements-ml.txt`).
- **Phiên bản thư viện cốt lõi:**
  - `scikit-learn == 1.9.1`
  - `pandas == 2.3.3`
  - `numpy == 2.5.5`
  - `joblib == 1.6.0`
  - `pydantic == 2.14.4`

### 2.2. Kết quả chạy bộ test khóa phụ thuộc và kiểm증 4 trạng thái Contract

| Hạng mục kiểm chứng | Lệnh / Ca thực thi | Expected | Actual | Kết luận |
| :--- | :--- | :--- | :--- | :---: |
| Bộ test toàn cục (`CI`) | `python3 scripts/ci/run_tests.py` trên SHA `bd63933e` | 100% test pass, không gọi `--unlock-test` | **`505 passed`** trong `131.71s`, `Test lock files: []` | **Đạt** |
| F3 trạng thái `ok` | `predict_next_7d` cho `user_001` tại `as_of_date=2026-08-21` (`tracking_start=2026-01-01`, snapshot `k1_demo_transactions.csv`) | `status="ok"`, `model_name="random_forest"`, `model_version="v1.0.0"`, `horizon_days=7` (`2026-08-22`..`2026-08-28`), `unit="VND"` | `predicted_total_vnd = 709187.02`, `days_available = 233`, `min_days_required = 28` | **Đạt** |
| F3 trạng thái `fallback_baseline` | `ModelBundleLoader` với đường dẫn thiếu file (`allow_baseline_fallback=True`) + `predict_next_7d` | Tự chuyển sang `status="fallback_baseline"`, `model_name="baseline_last_7d"`, không văng ngoại lệ | `predicted_total_vnd = 679000.0`, `model_version = "fallback-baseline"` | **Đạt** |
| F3 trạng thái `insufficient_data` | `predict_next_7d` với `as_of_date=2026-01-15` (`15 < 28` ngày lịch sử) | `status="insufficient_data"`, `predicted_total_vnd=null`, trả rõ `days_available=15`, `min_days_required=28` | Khớp hoàn toàn schema `contracts/samples/forecast_response_insufficient.json` | **Đạt** |
| F4 trạng thái `ok` | `detect_anomalies` cho `user_001` với bundle `v1.0.0` | `status="ok"`, `model_version="v1.0.0"`, chấm các giao dịch chi tiêu không phải chuyển khoản nội bộ kèm `reasons` tiếng Việt | `total_evaluated = 365`, `flagged_count = 26`, `threshold = 0.076514` | **Đạt** |
| F4 trạng thái `model_unavailable` | `detect_anomalies` khi thiếu file model (`fallback-baseline`) | `status="model_unavailable"`, `items=[]`, `threshold=null`, không chặn luồng giao dịch | Khớp hoàn toàn contract ML & HTTP `200` | **Đạt** |

### 2.3. Tệp JSON Mẫu đã kiểm chứng Pydantic (`contracts/samples/`)
- `contracts/samples/forecast_request.json`
- `contracts/samples/forecast_response_ok.json`
- `contracts/samples/forecast_response_insufficient.json`
- `contracts/samples/anomaly_request.json`
- `contracts/samples/anomaly_response.json`

---

## 3. Diễn giải Trung thực Kết quả Validation (`MAE = 500.308 VND`, `+78,48%`)

Trên tập **Validation `synthetic`** (`2026-06-30` → `2026-08-28`, `64` cửa sổ đánh giá tương ứng `8` hồ sơ × `8` mốc dự báo cách nhau 7 ngày; cấu hình RF chọn trên validation: `n_estimators=100, max_depth=6, min_samples_leaf=2`):

| Mô hình F3 | MAE Validation (VND) | RMSE Validation (VND) | Số mẫu | Cải thiện MAE so với Baseline |
| :--- | ---: | ---: | ---: | ---: |
| `baseline_last_7d` *(tổng chi 7 ngày liền trước)* | `2,325,125` | `3,281,353` | `64` | — |
| `linear_regression` | `1,009,690` | `1,446,200` | `64` | `+56.57%` |
| `random_forest` *(được chọn cho `v1.0.0`)* | **`500,308`** | **`1,024,847`** | `64` | **`+78.48%`** |

**Giải thích nguyên nhân kỹ thuật và ranh giới diễn giải:**
1. **Vì sao mức cải thiện trên `synthetic` đạt `+78,48%`:** Trong bộ dữ liệu mô phỏng, tiền thuê nhà (`housing` — chiếm tổng chi lớn nhất `369,759,000 VND` trên `81` giao dịch) và hóa đơn tiện ích (`utilities`) phát sinh theo chu kỳ đầu/cuối tháng. Mô hình `baseline_last_7d` lặp lại trực tiếp tổng chi 7 ngày vừa qua nên bị sai số kép (vừa báo quá cao ngay tuần sau khi đóng tiền nhà, vừa báo quá thấp ngay tuần trước kỳ đóng tiền nhà kế tiếp). Ngược lại, `random_forest` kết hợp các cờ lịch nhân quả (`spans_month_start`, `spans_month_end`, `origin_day_of_month`, `days_to_month_end`) với trung bình trượt `7d/14d/28d` nên nắm bắt đúng quy luật chu kỳ đã được thiết kế trong bộ sinh dữ liệu.
2. **Không đồng nhất với hiệu quả thực tế hoặc kết quả test độc lập:**
   - Con số `500,308 VND` (`+78,48%`) là **sai số trên tập `validation` dùng để chọn siêu tham số** của dữ liệu **mô phỏng (`synthetic`)**, nơi hành vi tiêu dùng tuần hoàn ít nhiễu đột xuất hơn đời thực.
   - Tập `test` độc lập (`2026-08-29` → `2026-10-27`) hiện vẫn **đang khóa** và chưa được sử dụng.
   - Với F4 (`IsolationForest`), tỷ lệ cảnh báo trên validation là `5.12%` (`40/782` giao dịch, `threshold = 0.076514`), còn chỉ số `Precision = 0.652 / Recall = 0.938 / F1 = 0.769` được đo riêng trên nhánh chèn bất thường mô phỏng; điểm bất thường **không phải xác suất gian lận**.

---

## 4. Đối chiếu Schema Giao dịch/CSV, Contract F3/F4/Feedback và Mapping Tích hợp

- **Hợp đồng khóa giữa các gói:** [`contracts/ML_INTEGRATION_CONTRACT.md`](../../contracts/ML_INTEGRATION_CONTRACT.md) và [`contracts/HTTP_API_CONTRACT.md`](../../contracts/HTTP_API_CONTRACT.md) (cùng [`contracts/openapi.yaml`](../../contracts/openapi.yaml)). Nhân **không sửa đổi schema đơn phương**.
- **Xác nhận bằng chứng tương thích CSV 200 dòng từ PR #36 (phản hồi comment của Khoa trên `#10`):**
  - Đã kiểm chứng trực tiếp tệp canonical `contracts/samples/http_demo_transactions_200.csv` (SHA-256 `d2798fd33a1c4d41363239202461a41764fb559bb559603eda790573eba734b2`, chuẩn hóa dấu phân cách ngày-giờ sang `T` từ `data/demo/demo_transactions_valid.csv`) qua `finance_ml.data.cleaning.clean_transactions`:
    - `input_rows = 200`, `valid_rows = 200`, `dropped_invalid_rows = 0`, `deduplicated_rows = 0`, `internal_transfer_rows = 7`, `error_breakdown = {}`.
    - Tổng thu / tổng chi / chênh lệch (đã loại 7 chuyển khoản nội bộ): **`18,228,000` / `16,643,000` / `1,585,000 VND`** — khớp tuyệt đối với kết quả đối soát SQLite/HTTP của Khoa tại `tests/test_api_transactions.py` & PR #36.
  - *(Ghi chú tiến hóa hợp đồng trên `develop`: Bản cập nhật `0.3.0` SePay giữ nguyên schema `TransactionRecord` 8 trường cho suy luận `finance_ml` và giữ tệp mẫu canonical trong `contracts/samples/` để phục vụ đối soát hồi quy).*
- **Xác nhận mapping UI/HTTP → ML đã khớp với K1/K3/D3-D4:**
  - `demo_context.forecast_as_of_date = "2026-08-21"` và `tracking_window` (`2026-01-01` → `2026-08-21`) từ `data/demo/k1_demo_manifest.json` đảm bảo cửa sổ dự báo demo `22–28/08/2026` nằm trọn trong kỳ validation, không chạm tập `test` (`>= 2026-08-29`).
  - Bảng/CSV phản hồi F4 giữ đúng 5 cột hợp đồng: `transaction_id,user_id,is_confirmed_anomaly,model_version,created_at` (`Transaction-Fingerprint` chỉ dùng ở tầng HTTP chống phản hồi cũ `409 STALE_TRANSACTION`, không thêm cột thứ 6 vào CSV ML).
  - **Khoảng trống tích hợp đa user đã ghi nhận để xử lý tại `#18` (`N3-02`):** Do khóa duy nhất ở DB là `(user_id, transaction_id)`, adapter trước khi gọi `clean_transactions` / `scripts/retrain.py` trên dữ liệu gộp nhiều user sẽ ánh xạ ID nội bộ một-một `json.dumps([user_id, transaction_id], ensure_ascii=False, separators=(',', ':'))` trên bản sao dữ liệu pipeline tại `#18`.

---

## 5. Các Hạng mục Còn Thiếu / Đang Khóa và Xác nhận Mở đường cho `#14`, `#17`, `#18`

1. **Dữ liệu công khai (`real_public`) và nhãn thực tế độc lập:** Chưa có tệp `data/raw/daily_household_transactions.csv` từ Kaggle trong repo và chưa huấn luyện model luồng `real_public`; toàn bộ demo tích hợp của nhóm dùng luồng `synthetic` theo quyết định kỹ thuật tại `K1-01`.
2. **Tập `test` độc lập cuối kỳ (`2026-08-29` → `2026-10-27`):** Đang giữ **KHÓA** (`artifacts/synthetic/` không có `test_evaluation_lock.json`, CI không gọi `--unlock-test`). Sẽ chỉ mở đúng 1 lần tại `#17` (`N3-01`) sau khi hoàn tất rà 60 mẫu và chốt khóa cấu hình với Khoa.
3. **Xác nhận chính thức nguồn 60 mẫu validation cho `#14` (`D4-01`):**
   - Nhân xác nhận tệp `artifacts/synthetic/anomaly_manual_review_validation.csv` (60 dòng, 60 `transaction_id` duy nhất trên 8 tài khoản `user_001`..`user_008`, gồm `30 top_alert` + `30 random_sample` trích trong kỳ validation `2026-07-02` → `2026-08-28`, SHA-256 `LF: 2d185b02...` / `CRLF: b803e80c...`) **khớp 100% với bundle `v1.0.0` (`config_hash = 1968cd04cb6f343d`, `seed = 42`) và phiếu `qa/issue-14/review-sheet.csv`**. Duy và Khoa có thể tiến hành 2 lượt gán nhãn độc lập cho `#14`.
4. **Điểm còn chờ xác nhận bên ngoài ở [`#6 K1-01`](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/6):** Sự chấp thuận chính thức của giảng viên đối với nguồn dữ liệu `synthetic` và rubric/mẫu báo cáo môn học vẫn đang được theo dõi tại `#6` và `#4 (PLAN-01)` — biên bản này nghiệm thu đầy đủ phần kỹ thuật `N1-01` và không ghi nhận thay cho xác nhận của giảng viên.
