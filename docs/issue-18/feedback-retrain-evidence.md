# Biên bản Minh chứng Vòng Phản hồi `Feedback → Retrain → Quality Gate → Active Model` — `N3-02` (#18)

> **Rà tích hợp 15/12/2026 (Khoa, AI hỗ trợ theo ủy quyền):** phát hiện CLI dùng
> `load_processed_stream` làm sạch/khử trùng theo ID công khai trước adapter, có thể
> mất giao dịch của user khác. CLI hiện đọc ID dưới dạng text rồi giao dữ liệu thô
> cho adapter; giữ được cả mã `001` và user `NA`, đồng bộ với CSV feedback. File
> feedback được chỉ định nhưng không tồn tại sẽ báo lỗi thay vì bỏ qua. Ca hồi quy
> mới chạy qua `main()` chứng minh không mất hai giao dịch trùng ID giữa hai user.
> Sáu ca trong `test_feedback_retrain_integration.py` chạy đạt sau sửa; không mở
> tập test ML cuối kỳ, không thay con trỏ model active của repo.

- **Issue:** [#18 — `[N3-02]` Chứng minh feedback → retrain → kiểm định → phiên bản mô hình](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/18)
- **Người thực hiện:** Nhân (`@NhanTr`)
- **Người rà soát:** Khoa (`@KhoaTryHard`)
- **Nhánh công việc:** `test/nhan-n3-feedback-retrain-20261212-234042` (tạo từ `origin/develop` tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718`)
- **Thời điểm thực nghiệm:** `2026-12-12 23:41–23:48 Asia/Saigon (UTC+7)`
- **Môi trường:** `Python 3.12.11` khóa `uv.lock` (`scikit-learn==1.9.1`, `pandas==2.3.3`, `numpy==2.5.5`, `joblib==1.6.0`, `pydantic==2.14.4`, `fastapi==0.165.0`).
- **Tách biệt tập `test` cuối kỳ:** Toàn bộ quá trình huấn luyện lại, hiệu chỉnh ngưỡng phản hồi và cổng chất lượng (`Quality Gate`) chỉ sử dụng `train` (`2026-01-01` → `2026-06-29`) và `validation` (`2026-06-30` → `2026-08-28`). Tập `test` cuối kỳ (`2026-08-29` → `2026-10-27`) giữ nguyên **KHÓA** (`Test lock files: []`).

---

## 1. Xử lý Điều kiện Tích hợp Đa Người dùng & Xác thực Hợp đồng CSV Feedback 5 Trường

### 1.1. Sửa khoảng trống tích hợp đa user theo rà soát `K1` (Comment trên `#18` & `HTTP_API_CONTRACT.md`)
- **Vấn đề trước khi sửa:** SQLite/HTTP API cho phép hai người dùng khác nhau dùng cùng `transaction_id` công khai (khóa chính `(user_id, transaction_id)`), trong khi `clean_transactions` và `scripts/retrain.py` khử trùng/ghép theo `transaction_id` đơn lẻ — dẫn tới nguy cơ mất giao dịch của user thứ hai hoặc ghi đè/ghép chéo nhãn feedback giữa hai user.
- **Giải pháp đã triển khai tại [`scripts/retrain.py`](../../scripts/retrain.py):**
  - Bổ sung `encode_scoped_transaction_id(user_id, transaction_id)` và `scope_multi_user_pipeline_inputs(transactions_df, feedback_df)`:
    ```python
    json.dumps([user_id, transaction_id], ensure_ascii=False, separators=(",", ":"))
    ```
  - Chỉ ánh xạ trên **bản sao (`DataFrame.copy()`)** đưa vào pipeline `retrain_and_maybe_promote`; giữ nguyên 100% `transaction_id` công khai trong SQLite, HTTP response, CSV export và DataFrame của hàm gọi.
  - Đã kiểm chứng TDD Đỏ → Xanh tại `tests/test_feedback_retrain_integration.py::test_two_users_same_transaction_id_opposite_feedback_no_row_loss_or_cross_join`: khi `user_002` xác nhận `true` (lúc `09:00`) và `user_001` xác nhận `false` (lúc `10:00`) trên cùng `transaction_id = "shared-collision-tx"`, bản cũ làm mất nhãn `true` (`excluded = 0`), bản mới tách biệt chính xác từng user (`excluded = 1` khi trái nhãn, `excluded = 2` khi cả hai cùng xác nhận `true`).

### 1.2. Xác thực CSV Feedback 5 trường xuất từ Backend `K3` (`GET /feedback/export`)
- **Định dạng hợp đồng 5 trường (`FEEDBACK_REQUIRED_COLUMNS`):**
  `transaction_id,user_id,is_confirmed_anomaly,model_version,created_at`
- **Cơ chế xác thực và sử dụng phản hồi trong `scripts/retrain.py` & `train_anomaly_detector`:**
  1. **Kiểm tra cột hợp đồng:** Thiếu bất kỳ cột nào trong 5 cột bắt buộc sẽ văng `ValueError` tường minh thay vì `KeyError` ngầm.
  2. **Lọc dòng dị dạng an toàn:** Các dòng có `transaction_id` / `user_id` / `model_version` rỗng hoặc `NaN`, `is_confirmed_anomaly` không thuộc tập boolean hợp lệ (`true/false/1/0/yes/no`), hoặc `created_at` sai ISO-8601 đều bị loại bỏ an toàn (không ép nhầm `NaN → "nan"` hay `"maybe" → False`).
  3. **Khử trùng theo thời gian mới nhất trên từng cặp `(user_id, transaction_id)`:** Sắp xếp theo `created_at` tăng dần (`mergesort`) và giữ bản ghi mới nhất (`keep="last"`).
  4. **Cách mô hình dùng phản hồi:**
     - Trên tập **`train`**: Các giao dịch chi tiêu được người dùng xác nhận đúng là bất thường (`is_confirmed_anomaly == true`) được loại khỏi nền huấn luyện `IsolationForest` (`excluded_confirmed_train_anomalies`) để cây cô lập học phân phối chi tiêu bình thường sạch hơn.
     - Trên tập **`validation`**: Khi có `>= min_val_feedback_rows` (`10` dòng trong `configs/default.yaml`) khớp cửa sổ validation và có `>= 5` dòng báo nhầm (`is_confirmed_anomaly == false`) vượt ngưỡng hiện tại `> 10%`, ngưỡng cảnh báo `threshold` được hiệu chỉnh lên phân vị `0.90` của nhóm bình thường (giới hạn trần ở phân vị `0.99` validation) nhằm giảm cảnh báo giả.

---

## 2. Minh chứng Thực nghiệm Xuyên suốt (`HTTP Feedback → CSV Export → Retrain → Quality Gate → Reload API`)

> **Lưu ý bảo toàn môi trường repo:** Thực nghiệm chạy trên bản sao cô lập từ `data/demo/k1_demo_manifest.json` + bundle `v1.0.0` (tái lập tự động trong `tests/test_feedback_retrain_integration.py`) để giữ nguyên `artifacts/models/active.json = v1.0.0` đang phục vụ bộ kiểm thử hồi quy `K3/D4` trên nhánh `develop`.

### 2.1. Lệnh chạy CLI chuẩn và kiểm thử tái lập
```bash
# Chạy kiểm thử tích hợp toàn luồng HTTP -> CSV -> Retrain -> Gate -> FastAPI Reload
uv run --python 3.12 --frozen --no-sync python -m pytest tests/test_feedback_retrain_integration.py tests/test_inference_and_retrain.py -v

# Lệnh CLI retrain khi vận hành từ CSV phản hồi xuất bởi backend
uv run --python 3.12 --frozen --no-sync python scripts/retrain.py \
  --dataset synthetic \
  --version v1.1.0 \
  --feedback-csv path/to/backend_feedback.csv \
  --config configs/default.yaml
```

### 2.2. Dữ liệu CSV 5 trường xuất thật từ FastAPI (`POST /anomalies/{id}/feedback` → `GET /feedback/export`)
Sau khi đăng nhập 3 tài khoản demo (`user_001`, `user_002`, `user_003`), lấy `Transaction-Fingerprint` từ `GET /anomalies?transaction_id=<id>`, gửi phản hồi qua `POST /anomalies/<id>/feedback` và xuất qua `GET /feedback/export`:

```csv
transaction_id,user_id,is_confirmed_anomaly,model_version,created_at
syn_user_001_00002,user_001,true,v1.0.0,2026-12-12T23:46:06.213321+07:00
syn_user_002_00002,user_002,false,v1.0.0,2026-12-12T23:46:06.423785+07:00
syn_user_003_00003,user_003,true,v1.0.0,2026-12-12T23:46:06.645900+07:00
```

### 2.3. Kịch bản A — Candidate `v1.1.0` ĐẠT Quality Gate & Được Promote Atomic

- **`active.json` trước khi retrain:**
  ```json
  {
    "version": "v1.0.0",
    "dataset_name": "synthetic",
    "bundle_dir": "../synthetic/models/v1.0.0",
    "updated_at": "2026-12-12T23:46:05.747987+07:00"
  }
  ```
- **Log quyết định `retrain_report.json` của `v1.1.0` (`seed = 42`, `config_hash = 1968cd04cb6f343d`):**
  ```json
  {
    "new_version": "v1.1.0",
    "promoted": true,
    "force_promote": false,
    "f3_gate_ok": true,
    "f4_gate_ok": true,
    "smoke_test_passed": true,
    "candidate_selected_forecast": "random_forest",
    "candidate_val_mae": 500307.64846745215,
    "active_val_mae_on_new_window": 500307.64846745215,
    "candidate_anomaly_alert_rate": 0.05115089514066496,
    "excluded_confirmed_train_anomalies": 2,
    "bundle_dir": ".../artifacts/synthetic/models/v1.1.0"
  }
  ```
  - **Cổng F3:** `candidate_val_mae (500,307.65) <= active_val_mae_on_new_window (500,307.65) * 1.02` → **`f3_gate_ok = true`**.
  - **Cổng F4:** `candidate_anomaly_alert_rate = 5.12%` nằm trong `[1.0%, 10.0%]` → **`f4_gate_ok = true`**.
  - **Smoke test suy luận F3 & F4:** **`smoke_test_passed = true`**.
- **`active.json` sau khi promote `v1.1.0` & xác minh FastAPI nạp lại:**
  ```json
  {
    "version": "v1.1.0",
    "dataset_name": "synthetic",
    "bundle_dir": "../synthetic/models/v1.1.0",
    "updated_at": "2026-12-12T23:46:10.060333+07:00"
  }
  ```
  - Khi khởi tạo lại FastAPI (`create_app(..., model_pointer=global_ptr)`), cả hai endpoint `GET /forecast?as_of_date=2026-08-21` và `GET /anomalies` đều tự động trả `model_version = "v1.1.0"` (`predicted_total_vnd = 709187.02`, số cảnh báo trên `user_001` giảm từ `26` xuống `24` sau khi loại 2 bất thường đã xác nhận khỏi nền train).

### 2.4. Kịch bản B — Candidate `v1.2.0-candidate` KHÔNG Đạt Quality Gate & Giữ Nguyên Active

Khi siết ngưỡng kiểm định `anomaly.alert_rate_bounds = [0.001, 0.01]` để mô phỏng một mô hình ứng viên có tỷ lệ cảnh báo (`5.12%`) vượt trần cho phép:
- **Log quyết định `retrain_report.json` của `v1.2.0-candidate`:**
  ```json
  {
    "new_version": "v1.2.0-candidate",
    "promoted": false,
    "force_promote": false,
    "f3_gate_ok": true,
    "f4_gate_ok": false,
    "smoke_test_passed": true,
    "candidate_selected_forecast": "random_forest",
    "candidate_val_mae": 500307.64846745215,
    "active_val_mae_on_new_window": 500307.64846745215,
    "candidate_anomaly_alert_rate": 0.05115089514066496,
    "excluded_confirmed_train_anomalies": 2,
    "bundle_dir": ".../artifacts/synthetic/models/v1.2.0-candidate"
  }
  ```
- **Kết quả bảo vệ:** `promoted = false`; con trỏ `active.json` **giữ nguyên ở `v1.1.0`** (`updated_at` không đổi `2026-12-12T23:46:10.060333+07:00`). Cả 3 thư mục phiên bản `['v1.0.0', 'v1.1.0', 'v1.2.0-candidate']` cùng `bundle.joblib`, `metadata.json` và `retrain_report.json` đều được lưu giữ đầy đủ phục vụ kiểm toán và rollback; nếu gọi lại trùng tên phiên bản đã tồn tại, script chặn bằng `FileExistsError`.

---

## 3. Tổng hợp Bảng Kiểm chứng Tiêu chí Nghiệm thu `#18`

| Tiêu chí / Ca kiểm thử | Minh chứng tự động / tệp kiểm tra | Expected | Actual | Kết luận |
| :--- | :--- | :--- | :--- | :---: |
| CSV feedback 5 trường & dữ liệu sai | `test_normalize_feedback_validates_contract_columns_and_skips_malformed_rows` | Thiếu cột báo `ValueError`; dòng `NaN`/rỗng/boolean sai/ngày sai bị loại an toàn | Đúng kỳ vọng (`1` dòng hợp lệ giữ lại, `5` dòng lỗi bị loại, thiếu `model_version` báo `ValueError`) | **Đạt** |
| Hai user trùng `transaction_id`, nhãn khác | `test_two_users_same_transaction_id_opposite_feedback_no_row_loss_or_cross_join` | Không mất giao dịch khi clean; không ghi đè/ghép chéo feedback giữa 2 user; không sửa DataFrame gốc | `excluded_confirmed_train_anomalies = 1` (trái nhãn) và `= 2` (cùng `true`), input gốc giữ nguyên ID công khai | **Đạt** |
| Candidate đạt gate + bảo toàn phiên bản cũ + API nạp model active mới | `test_end_to_end_backend_http_feedback_csv_export_retrain_and_api_reload` | Promote `v1.1.0`, giữ nguyên `v1.0.0`, FastAPI trả `model_version="v1.1.0"` | `promoted=True`, `v1.0.0` còn nguyên, `/forecast` & `/anomalies` đều trả `v1.1.0` | **Đạt** |
| Candidate không đạt gate | `test_quality_gate_blocks_degraded_candidate_and_preserves_active_pointer` | `promoted=False`, lưu `retrain_report.json`, giữ nguyên `active.json` cũ | `f4_gate_ok=False`, `promoted=False`, `active.json` giữ `v1.0.0` | **Đạt** |
| Tách khỏi tập `test` cuối kỳ | Toàn bộ test suite CI `python3 scripts/ci/run_tests.py` | 100% test pass, không tạo `test_evaluation_lock.json` | **`510 passed`** (`168.29s`), không chạm tập `test` cuối kỳ | **Đạt** |
