# Hồ sơ Kiểm toán Chia tập, Chống Rò rỉ Nhân quả & Đề xuất Khóa Cấu hình Trước Khi Mở Tập Test Độc lập — `N3-01` (#17 · Giai đoạn Khóa Cấu hình)

> **Cập nhật hiện hành 15/12/2026:** Khoa đã xác nhận cấu hình/hash và ngoại lệ rà AI trong hội thoại. Codex đánh giá đúng một lần, audit `2026-12-15T18:39:52.772519+07:00`, `unlock_count=1`, không retry. RandomForest MAE test **317,216.29 VND**, RMSE **428,210.33 VND**, cải thiện **86.40%** so baseline trên **64 cửa sổ** (8 hồ sơ × 8). F4: **44/779 cảnh báo (5.65%)**, ngưỡng cố định `0.07651422320743163`. [Kết quả và audit](../integration-review-20261215/final-test/README.md). Nội dung “đang khóa/chờ xác nhận” bên dưới là hồ sơ lịch sử trước lần chạy, không phải trạng thái hiện tại.

- **Issue:** [#17 — `[N3-01]` Khóa cấu hình và đánh giá tập test độc lập đúng quy trình](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/17)
- **Người thực hiện:** Nhân (`@NhanTr`)
- **Người rà soát & xác nhận khóa cấu hình:** Khoa (`@KhoaTryHard`)
- **Nhánh công việc:** `test/nhan-n3-final-evaluation-20261213-135010` (tạo từ `origin/develop` tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718`)
- **Trạng thái tập `test` độc lập hiện tại:** **`ĐANG KHÓA (unlock_count = 0)`** — Tuân thủ nghiêm ngặt quy trình: **không chạy `--unlock-test`** trước khi có xác nhận khóa cấu hình của `@KhoaTryHard` và biên bản rà 60 mẫu validation tại [`#14 D4-01`](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/14).

---

## 1. Kiểm toán Cơ chế Chia tập Theo Thời gian, Purge/Gap và Tính Nhân quả (`Leakage Audit`)

### 1.1. Mốc chia thời gian cố định `60 / 20 / 20` (`artifacts/synthetic/split_manifest.json`)
Trên chuỗi 300 ngày lịch (`2026-01-01` → `2026-10-27`, múi giờ `Asia/Ho_Chi_Minh`) của 8 hồ sơ cốt lõi (`user_001`..`user_008`):
- **`train` (180 ngày · 60%):** `2026-01-01` → `2026-06-29`
- **`validation` (60 ngày · 20%):** `2026-06-30` → `2026-08-28`
- **`test` (60 ngày · 20% · ĐANG KHÓA):** `2026-08-29` → `2026-10-27`

### 1.2. Chứng minh cơ chế Purge Biên (Boundary Purge) và Giãn bước `7` Ngày cho F3
Kiểm toán mã nguồn [`src/finance_ml/evaluation/split.py`](../../src/finance_ml/evaluation/split.py) (`assign_forecast_origins`) và [`src/finance_ml/features/forecast_features.py`](../../src/finance_ml/features/forecast_features.py):
1. **Không rò rỉ nhãn qua biên tập (`Purge 6 ngày cuối mỗi tập`):**
   - Với ngày gốc dự báo `origin_date = t`, nhãn mục tiêu `target_next_7d_vnd` là tổng chi tiêu trong cửa sổ tương lai `[t + 1, t + 7]` (`label_end = origin_date + 7 days`).
   - Điều kiện gán tập trong `assign_forecast_origins`:
     - Thuộc `train` khi và chỉ khi `2026-01-01 <= origin_date` **và** `origin_date + 7 days <= 2026-06-29` (tức `origin_date <= 2026-06-22`). Các ngày gốc `2026-06-23`..`2026-06-29` có cửa sổ nhãn tràn sang `validation` đều bị **loại bỏ hoàn toàn (`split = None`)**.
     - Thuộc `validation` khi và chỉ khi `2026-06-30 <= origin_date` **và** `origin_date + 7 days <= 2026-08-28` (tức `origin_date <= 2026-08-21`). Các ngày gốc `2026-08-22`..`2026-08-28` có cửa sổ nhãn tràn sang `test` đều bị **loại bỏ hoàn toàn (`split = None`)**.
     - Thuộc `test` khi và chỉ khi `2026-08-29 <= origin_date` **và** `origin_date + 7 days <= 2026-10-27`.
2. **Giãn bước không chồng lấn nhãn (`min_step_days = 7`):**
   - Trong mỗi cặp `(user_id, split)`, hai ngày gốc liên tiếp cách nhau tối thiểu `7` ngày → tạo đúng `8` cửa sổ đánh giá không chồng lấn nhãn cho mỗi hồ sơ trên `validation` (`8 hồ sơ × 8 cửa sổ = 64 mẫu`).
3. **Tính nhân quả đặc trưng F3 & Rolling CV:**
   - Toàn bộ 16 đặc trưng `FORECAST_FEATURE_COLUMNS` tại ngày `t` chỉ truy xuất dữ liệu chi tiêu ngày `<= t` (cửa sổ lùi 7/14/28 ngày), yêu cầu tối thiểu `28` ngày lịch sử đã xác nhận và chỉ điền `0 VND` bên trong `[tracking_start_date, tracking_end_date]`.
   - 3 fold `generate_expanding_cv_splits` chỉ mở rộng bên trong `train + validation` (`val_end <= 2026-08-28`), đã được khóa bằng unit test `tests/test_split_and_leakage.py::test_expanding_cv_never_touches_test_period`.

### 1.3. Chứng minh tính nhân quả đặc trưng cho F4 (`IsolationForest`)
Kiểm toán [`src/finance_ml/features/anomaly_features.py`](../../src/finance_ml/features/anomaly_features.py) và [`src/finance_ml/models/anomaly.py`](../../src/finance_ml/models/anomaly.py):
- Bộ chuẩn hóa và thống kê nền toàn cục/danh mục (`AnomalyFeatureFitState`) chỉ `fit` trên tập **`train`** (đã loại chuyển khoản nội bộ `is_internal_transfer = true`).
- Khi chấm điểm một giao dịch tại thời điểm `ts`, các đặc trưng cá nhân hóa (`user_amount_ratio`, `user_amount_zscore`, `user_cat_amount_ratio`, `tx_freq_24h`, `tx_freq_7d`) chỉ tính trên các giao dịch có **`timestamp < ts`** của chính hồ sơ đó (nếu `< 5` giao dịch lịch sử thì fallback về thống kê nền của tập `train`).
- Ngưỡng cảnh báo `threshold = 0.07651422320743163` được khóa cố định từ phân vị `0.95` của tập `validation`, tuyệt đối không hiệu chỉnh lại trên tập `test`.

---

## 2. Kiểm toán Dấu vết Sử dụng Tập `Test` trên Local, Git và Colab

Thực hiện đúng yêu cầu tiêu chí 2 (*"Kiểm tra local, các nhánh và lần chạy/Colab được bàn giao xem test đã dùng chưa; thiếu dấu vết trong repo không đủ để khẳng định chưa từng chạy"*):

1. **Kiểm tra cây thư mục local & toàn bộ lịch sử các nhánh Git (`git log --all`):**
   - Không tồn tại `artifacts/synthetic/metrics/test_evaluation_lock.json`, `artifacts/synthetic/metrics/test_metrics.json`, hay `artifacts/synthetic/anomaly_manual_review_test.csv` ở bất kỳ commit hay nhánh nào.
2. **Kiểm tra gói bàn giao Colab (`artifacts/colab/finance_ml_colab_package.zip`) và Notebook (`notebooks/finance_ml_colab.ipynb`):**
   - Tệp `finance_ml_colab_package.zip` (46 files, đóng gói ngày `2026-11-25`) chỉ chứa mã nguồn, cấu hình và JSON mẫu hợp đồng; không chứa bất kỳ kết quả chạy tập `test` nào.
   - Trong `notebooks/finance_ml_colab.ipynb` (7 cells, `outputs = 0` ở tất cả các cell), Cell 3 chỉ chạy `scripts/evaluate.py --dataset synthetic` (chế độ validation), còn dòng `--unlock-test` ở cuối Cell 5 vẫn đang giữ nguyên dưới dạng comment hướng dẫn:
     `# subprocess.check_call([sys.executable, 'scripts/evaluate.py', '--dataset', 'synthetic', '--unlock-test', '--reason', 'One-shot final test evaluation'])`.
3. **Kiểm tra CI tự động (`.github/workflows/ci.yml` & `scripts/ci/run_tests.py`):**
   - Toàn bộ CI và test tự động chỉ kiểm thử cơ chế `TestLockGuard` trên thư mục tạm `tmp_path` của `pytest`, tuyệt đối không gọi `scripts/evaluate.py --unlock-test` trên dữ liệu dự án.
4. **Cam kết của người phụ trách ML (`@NhanTr`):**
   - Tập `test` (`2026-08-29` → `2026-10-27`) chưa từng được mở để chọn đặc trưng, siêu tham số hay ngưỡng cảnh báo. Lần gọi `--unlock-test` sau khi `@KhoaTryHard` phê duyệt hồ sơ khóa cấu hình này sẽ là lần đánh giá chính thức duy nhất (`unlock_count = 1`).

---

## 3. Tổng hợp Kết quả Validation, Rolling CV, Cảnh báo Chèn và Trạng thái Rà Thủ công `#14`

### 3.1. Kết quả F3 trên Validation (`64` mẫu = `8` hồ sơ × `8` cửa sổ) và Rolling CV (`3` folds)
- **Validation tổng thể (`2026-06-30` → `2026-08-28`, đơn vị VND):**
  - `baseline_last_7d`: `MAE = 2,325,125 VND` · `RMSE = 3,281,353 VND`
  - `linear_regression`: `MAE = 1,009,690 VND` · `RMSE = 1,446,200 VND` (`+56.57%` so với baseline)
  - `random_forest` *(được chọn)*: **`MAE = 500,308 VND`** · **`RMSE = 1,024,847 VND`** (**`+78.48%`** so với baseline)
- **Chi tiết F3 theo từng hồ sơ trên Validation (`user_001`..`user_008`, mỗi hồ sơ `8` mẫu):**

| Hồ sơ | Baseline MAE (VND) | LinearReg MAE (VND) | RandomForest MAE (VND) | RandomForest RMSE (VND) |
| :--- | ---: | ---: | ---: | ---: |
| `user_001` | 990,750 | 958,868 | **202,307** | 254,115 |
| `user_002` | 1,078,500 | 1,035,585 | **145,235** | 179,500 |
| `user_003` | 1,860,500 | 976,649 | **350,720** | 464,864 |
| `user_004` | 2,637,250 | 887,136 | **675,894** | 1,312,877 |
| `user_005` | 2,419,625 | 1,074,874 | **488,776** | 801,637 |
| `user_006` | 2,599,625 | 719,107 | **746,094** | 1,041,762 |
| `user_007` | 3,748,625 | 1,277,574 | **794,561** | 1,783,696 |
| `user_008` | 3,266,125 | 1,147,730 | **598,873** | 1,206,853 |

- **Kiểm chứng chéo cửa sổ mở rộng (`Expanding-Window Rolling CV` trong `train + validation`, `40` mẫu/fold):**
  - Fold 1 (`val: 2026-05-01 → 2026-06-09`): Baseline `2,684,650` · LR `1,220,618` · RF **`558,801 VND`**
  - Fold 2 (`val: 2026-06-10 → 2026-07-19`): Baseline `1,948,700` · LR `1,131,805` · RF **`498,556 VND`**
  - Fold 3 (`val: 2026-07-20 → 2026-08-28`): Baseline `1,975,200` · LR `872,450` · RF **`259,808 VND`**

### 3.2. Kết quả F4 tách biệt theo đúng bản chất nguồn dữ liệu
1. **Validation `synthetic` thường (`782` giao dịch chi tiêu không phải chuyển khoản nội bộ):** `threshold = 0.076514`, số cảnh báo `40 / 782` (**`5.12%`** — nằm giữa dải mục tiêu `1%–10%`).
2. **Tập benchmark chèn bất thường mô phỏng tách riêng (`anomaly_eval.csv`, `461` giao dịch):** `Precision = 0.652`, `Recall = 0.938`, `F1 = 0.769` (`69 / 461` cảnh báo). Chỉ số này chỉ phản ánh khả năng phát hiện các mẫu bất thường chèn theo quy tắc mô phỏng.
3. **Trạng thái phiếu rà thủ công 60 mẫu validation (`#14 D4-01`):**
   - Nhân đã xác nhận tính toàn vẹn SHA-256 của bộ 60 mẫu (`30 top_alert` + `30 random_sample`) tại [PR #55](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/55) và [comment trên #14](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/14#issuecomment-7655721440).
   - Hiện tại `qa/issue-14/review-sheet.csv` đang ở trạng thái chờ hai lượt gán nhãn độc lập của Duy (`0/60`) và Khoa (`0/60`).

---

## 4. Bảng Đề xuất Khóa Cấu hình Cuối Cùng (`Configuration Freeze`) Chờ `@KhoaTryHard` Xác nhận

Trước khi mở tập `test` độc lập (`2026-08-29` → `2026-10-27`), Nhân đề xuất **khóa cứng 100%** cấu hình sau (không thay đổi bất kỳ đặc trưng, siêu tham số hay ngưỡng nào nữa):

| Thành phần khóa | Giá trị khóa cố định | Mã kiểm chứng / Hash |
| :--- | :--- | :--- |
| Phiên bản Model Bundle | `v1.0.0` (`artifacts/synthetic/models/v1.0.0/bundle.joblib`) | SHA-256: `03ebf53ea3151afef3f019188c7d9d275d3895202ab31d7f627e1492bd21665f` |
| Tệp cấu hình & Seed | `configs/default.yaml` (`seed = 42`, `split_ratios = [0.6, 0.2, 0.2]`) | `config_hash = 1968cd04cb6f343d` |
| Mô hình F3 & Siêu tham số | `random_forest` (`n_estimators = 100`, `max_depth = 6`, `min_samples_leaf = 2`) | So sánh đồng thời với `baseline_last_7d` & `linear_regression` |
| Bộ đặc trưng F3 | 16 đặc trưng nhân quả `FORECAST_FEATURE_COLUMNS` (`min_history_days = 28`, `horizon_days = 7`) | Đã purge biên 7 ngày và giãn bước `origin_step_days = 7` |
| Mô hình F4 & Ngưỡng cảnh báo | `IsolationForest` (`n_estimators = 200`, `threshold = 0.07651422320743163`) | Khóa từ phân vị `0.95` Validation (`min_prior_tx = 5`) |
| Bộ kết xuất Model Card | `src/finance_ml/reporting/model_card.py` (đã sẵn sàng xuất bảng tổng thể + theo hồ sơ + F4 test + audit lock) | Đã kiểm chứng trên `tmp_path` tại `tests/test_reporting_and_contracts.py` |

### Quy trình thực thi 1-Shot ngay sau khi `@KhoaTryHard` xác nhận (và chốt `#14`)
Ngay khi `@KhoaTryHard` comment xác nhận khóa cấu hình trên `#17` / PR này, Nhân sẽ chạy đúng **1 lần duy nhất** trên chính nhánh PR:
```bash
uv run --python 3.12 --frozen --no-sync python scripts/evaluate.py \
  --dataset synthetic \
  --unlock-test \
  --reason "N3-01 (#17): One-shot final test evaluation after config freeze confirmed by Khoa"
```
và push bổ sung 4 tệp kết quả (`test_evaluation_lock.json`, `test_metrics.json`, `anomaly_manual_review_test.csv`, `docs/model_card.md`) để hoàn tất nghiệm thu đóng `#17`.
