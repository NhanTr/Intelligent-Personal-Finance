# Chương Dữ liệu, Tiền xử lý, Mô hình Học máy và Thực nghiệm Đánh giá

> **Cập nhật phương pháp 15/12/2026:** Khoa ủy quyền Codex làm thay hai phần rà mẫu. Hai lượt AI cùng có 58 `hop_ly`, 2 `khong_du_ngu_canh`; không phải hai đánh giá con người độc lập. Xem [phiếu và ngữ cảnh](../../qa/issue-14/ai-review-20261215/summary.json). Validation và model/ngưỡng giữ nguyên; Khoa đã chốt hồ sơ, test cuối đã đánh giá đúng một lần (`unlock_count=1`); nguồn ở mục 4.3.

> **Ghi chú ghép báo cáo tổng hợp:** Chương này do **Nhân (`@NhanTr`)** biên soạn và kiểm chứng số liệu từ mã nguồn khóa `uv.lock` (Python `3.12.11`, `seed = 42`, model bundle `v1.0.0`, `config_hash = 1968cd04cb6f343d`), đảm nhận phần **Dữ liệu, Tiền xử lý, Mô hình F3/F4, Thực nghiệm và Hạn chế** trong báo cáo cuối môn. Toàn bộ con số khớp trực tiếp với [`docs/model_card.md`](../model_card.md), [`docs/eda_report.md`](../eda_report.md) và chương giao diện/kiểm thử [`docs/issue-27/chuong-ui-kiem-thu.md`](../issue-27/chuong-ui-kiem-thu.md).

---

## 1. Nguồn Dữ liệu, Điều kiện Sử dụng và Khám phá Dữ liệu (EDA)

### 1.1. Nguồn dữ liệu và ranh giới sử dụng học thuật
Trong bài toán quản lý tài chính cá nhân tại Việt Nam, dữ liệu sao kê thật chứa thông tin định danh nhạy cảm (PII) không được phép lưu trữ công khai trong kho mã nguồn, trong khi các bộ dữ liệu mở quốc tế (như bộ Kaggle *Daily Household Transactions* tính bằng INR của 1 hộ gia đình đơn lẻ) thiếu cấu trúc đa người dùng bằng đồng Việt Nam (**VND**). Do đó, kiến trúc dữ liệu của hệ thống (`finance_ml.data`) được thiết kế tách biệt hoàn toàn thành hai luồng không trộn lẫn:

1. **Luồng A — Dữ liệu Mô phỏng Đa người dùng VND (`synthetic`, đang kích hoạt cho ứng dụng tích hợp):**
   - **Bộ sinh tái lập:** `finance_ml.data.synthetic.generate_synthetic_dataset` với `seed = 42` và múi giờ cố định `Asia/Ho_Chi_Minh` (`UTC+07:00`).
   - **Điều kiện sử dụng:** Chỉ dùng làm dữ liệu mô phỏng học thuật nội bộ để kiểm thử kỹ thuật toàn luồng đa người dùng, không chứa bất kỳ dữ liệu cá nhân thật nào chưa ẩn danh. **Mọi chỉ số đạt được trên tập `synthetic` chỉ mang ý nghĩa minh họa kỹ thuật và tuyệt đối không được diễn giải là bằng chứng hiệu quả thực tế bên ngoài.**
2. **Luồng B — Khung thích ứng dữ liệu công khai (`real_public`):**
   - Đã xây dựng sẵn adapter chuẩn hóa `scripts/prepare_public_data.py`, song tệp CSV thô từ Kaggle chưa được đưa vào kho mã nguồn và chưa huấn luyện mô hình cho luồng này; báo cáo giữ nguyên trạng thái trống trung thực thay vì gộp chung với dữ liệu mô phỏng.

### 1.2. Đặc tả Schema chuẩn và Quy tắc Tiền xử lý Bảo toàn Nghiệp vụ
Mọi giao dịch đầu vào đi qua `finance_ml.data.cleaning.clean_transactions` theo schema 8 trường chuẩn (`CANONICAL_TX_COLUMNS`: `transaction_id`, `user_id`, `timestamp`, `type`, `amount_vnd`, `category`, `is_internal_transfer`, `note`):
- **Làm sạch và chuẩn hóa thời gian:** Loại bỏ các bản ghi thiếu khóa, sai kiểu `income/expense`, hoặc có `amount_vnd <= 0`; chuẩn hóa mọi dấu thời gian có múi giờ về `UTC+07:00` ở độ chính xác microsecond (`datetime64[us]`). Danh mục lạ ở thời điểm suy luận được ánh xạ an toàn về `"other"`.
- **Tách biệt giao dịch chuyển khoản nội bộ (`is_internal_transfer`):** Các thao tác nạp ví hoặc chuyển tiền giữa các tài khoản của cùng một người (`category == "transfer"` hoặc `is_internal_transfer == true`) được đánh dấu tách riêng: **không cộng trùng vào tổng chi tiêu ngày** và **không đưa vào tập chấm bất thường chi tiêu**.
- **Quy tắc điền ngày chi bằng `0 VND` có kiểm soát (`profile_windows`):** Khi tổng hợp bảng chi tiêu ngày `daily_spending` (`aggregate_daily_spending`), hệ thống chỉ điền `total_expense_vnd = 0` cho những ngày không phát sinh giao dịch nằm **bên trong** khoảng lịch sử đầy đủ đã xác nhận `[tracking_start_date, tracking_end_date]` của từng hồ sơ; tuyệt đối không tự suy diễn ngày `0 VND` ở giai đoạn trước khi người dùng bắt đầu ghi chép.

### 1.3. Thống kê Khám phá Dữ liệu (`EDA` trên tập `synthetic`)
Bộ dữ liệu `synthetic` (`seed = 42`) bao phủ từ `2026-01-01` đến `2026-10-27` trên **9 hồ sơ ẩn danh**: gồm **8 hồ sơ cốt lõi** (`user_001`..`user_008`, theo dõi liên tục `300` ngày/hồ sơ) và **1 hồ sơ lịch sử ngắn** (`user_short_001`, chỉ có `14` ngày nhằm kiểm thử biên từ chối dự báo khi `< 28` ngày). Tổng cộng có **`4,182` giao dịch hợp lệ** (`0.00%` lỗi định dạng), trong đó **`116` giao dịch là chuyển khoản nội bộ** được tách riêng và tỷ lệ ngày không phát sinh chi tiêu trong cửa sổ theo dõi là **`19.88%`**.

**Bảng 1 — Phân bố chi tiêu theo danh mục trên tập `synthetic` (đã loại `116` chuyển khoản nội bộ):**

| Danh mục (`category`) | Nhóm chi tiêu | Số giao dịch | Tổng chi tiêu (VND) | Đặc điểm phân phối |
| :--- | :---: | ---: | ---: | :--- |
| `housing` | Thiết yếu | 81 | 369,759,000 | Tần suất thấp (1 lần/tháng/hồ sơ), giá trị mỗi lần lớn |
| `food` | Thiết yếu | 2,869 | 304,273,000 | Tần suất dày hằng ngày, giá trị đơn lẻ nhỏ |
| `utilities` | Thiết yếu | 80 | 55,429,000 | Chu kỳ hóa đơn hằng tháng |
| `transport` | Thiết yếu | 696 | 49,554,000 | Tần suất thường xuyên theo tuần |
| `health` | Thiết yếu | 72 | 18,724,000 | Phát sinh không đều |
| `entertainment` | Tùy chọn | 70 | 16,663,000 | Tập trung dịp cuối tuần |
| `education` | Thiết yếu | 62 | 14,384,000 | Khoản chi định kỳ/theo đợt |
| `shopping` | Tùy chọn | 55 | 14,138,000 | Biến thiên biên độ rộng |

*(Biểu đồ minh họa tương ứng: `artifacts/synthetic/figures/daily_spending_trend.png`, `category_share.png`, `amount_log_distribution.png`).*

Phân phối số tiền giao dịch lệch phải rất mạnh (khoảng cách hàng chục lần giữa bữa ăn hằng ngày `food` và tiền thuê nhà `housing`), đồng thời có `19.88%` số ngày chi `0 VND`. Hai đặc điểm này quyết định trực tiếp việc: (i) **không sử dụng độ đo phần trăm `MAPE`** (do mẫu số gần `0` gây bùng nổ sai số), thay bằng **`MAE` và `RMSE` tính trực tiếp bằng VND**; và (ii) sử dụng biến đổi `ln(1 + amount_vnd)` cùng tỷ số theo lịch sử cá nhân cho bài toán phát hiện bất thường.

---

## 2. Thiết kế Chia tập Theo Thời gian, Chống Rò rỉ Nhân quả và Đặc trưng

### 2.1. Chia tập thời gian `60 / 20 / 20` và cơ chế Purge biên 7 ngày
Trên chuỗi 300 ngày của 8 hồ sơ cốt lõi, tập dữ liệu được cắt theo trục thời gian toàn cục (`artifacts/synthetic/split_manifest.json`):
- **Tập Huấn luyện (`train` — 60% · 180 ngày):** `2026-01-01` → `2026-06-29`
- **Tập Kiểm định (`validation` — 20% · 60 ngày):** `2026-06-30` → `2026-08-28`
- **Tập Kiểm tra Độc lập (`test` — 20% · 60 ngày):** `2026-08-29` → `2026-10-27`

Để ngăn chặn hoàn toàn rò rỉ nhãn tương lai qua biên giữa các tập trong bài toán dự báo tổng chi 7 ngày tới (`target_next_7d_vnd` tính trên `[t + 1, t + 7]`), hàm `assign_forecast_origins` áp dụng hai chốt chặn:
1. **Purge biên nghiêm ngặt:** Ngày gốc `origin_date = t` chỉ được gán vào một tập nếu toàn bộ cửa sổ nhãn `t + 7 ngày` nằm trọn bên trong ngày kết thúc của chính tập đó (`t <= 2026-06-22` cho `train`; `2026-06-30 <= t <= 2026-08-21` cho `validation`; `2026-08-29 <= t <= 2026-10-20` cho `test`). Mọi cửa sổ giao cắt qua ranh giới `train/validation` hoặc `validation/test` đều bị loại bỏ (`split = None`).
2. **Giãn bước đánh giá `origin_step_days = 7`:** Các mốc dự báo của cùng một hồ sơ trong một tập cách nhau tối thiểu 7 ngày để các cửa sổ mục tiêu không chồng lấn nhau, tạo ra đúng `8 hồ sơ × 8 mốc = 64` mẫu đánh giá độc lập trên `validation`.

*(Trong ứng dụng Demo tích hợp của nhóm, `k1_demo_manifest.json` chốt ngày gốc dự báo là `2026-08-21`, dự báo kỳ `2026-08-22` → `2026-08-28` — nằm hoàn toàn trước ngày bắt đầu tập `test` `2026-08-29`).*

### 2.2. Thiết kế đặc trưng hoàn toàn nhân quả (`Causal Feature Engineering`)
- **Bài toán F3 — Dự báo tổng chi 7 ngày tiếp theo (`16` đặc trưng `FORECAST_FEATURE_COLUMNS`):**
  - Chỉ tính cho hồ sơ có **tối thiểu `28` ngày lịch sử đã xác nhận** (`min_history_days = 28`; nếu `< 28` ngày, hệ thống trả `status = "insufficient_data"` và `predicted_total_vnd = null`, không đoán mò bằng số `0`).
  - Hệ thống trả dự báo riêng cho **7 ngày tiếp theo**, **tuyệt đối không tự nhân hệ số quy đổi dự báo 7 ngày thành dự báo tháng**.
  - Các nhóm đặc trưng tại ngày `t` chỉ dùng dữ liệu `<= t`: tổng chi trượt (`spend_last_7d`, `spend_last_14d`, `spend_last_28d`), thống kê biên độ ngày (`daily_mean_7d`, `daily_std_7d`, `daily_mean_28d`, `daily_std_28d`), nhịp giao dịch & ngày không chi (`tx_count_7d`, `tx_count_28d`, `zero_spend_days_28d`), cơ cấu chi thiết yếu (`essential_share_28d`), và đặc trưng chu kỳ lịch (`origin_day_of_week`, `origin_day_of_month`, `days_to_month_end`, cùng hai cờ `spans_month_start`, `spans_month_end` báo hiệu cửa sổ `[t+1, t+7]` có rơi vào kỳ đầu/cuối tháng hay không).
- **Bài toán F4 — Cảnh báo giao dịch chi tiêu bất thường:**
  - Trích xuất từ các giao dịch chi tiêu không phải chuyển khoản nội bộ có **`timestamp < current_tx.timestamp`** của chính người dùng đó (nếu người dùng mới có `< 5` giao dịch trước đó thì fallback về thống kê nền chỉ `fit` trên tập `train`): `log_amount`, tỷ số so với trung vị cá nhân (`user_amount_ratio`), điểm chuẩn hóa log cá nhân (`user_amount_zscore`), tỷ số so với trung vị cùng danh mục của cá nhân (`user_cat_amount_ratio`), mật độ giao dịch 24 giờ và 7 ngày liền trước (`tx_freq_24h`, `tx_freq_7d`), `hour_of_day`, `is_weekend` và One-Hot danh mục (`handle_unknown="ignore"`).

---

## 3. Lý do Lựa chọn Mô hình cho F3 và F4

1. **Mô hình cơ sở `baseline_last_7d` (F3):** Lấy trực tiếp tổng chi tiêu 7 ngày gần nhất (`spend_last_7d`) làm dự báo cho 7 ngày kế tiếp. Đây là mốc tham chiếu bắt buộc để kiểm chứng liệu mô hình học máy có thực sự mang lại giá trị vượt trội (`>= 10%` cải thiện MAE) hay không, đồng thời đóng vai trò **cơ chế dự phòng an toàn (`status = "fallback_baseline"`)** khi thiếu tệp mô hình.
2. **Hồi quy tuyến tính `LinearRegression` có chuẩn hóa & chặn dưới không âm (F3):** Đại diện cho lớp mô hình tuyến tính đơn giản, dễ giải thích, kiểm tra mức đóng góp cộng tính của trung bình trượt 28 ngày và cờ chu kỳ tháng.
3. **`RandomForestRegressor` (F3):** Chi tiêu cá nhân có quan hệ phi tuyến và tương tác bậc cao giữa **vị trí ngày trong tháng** (`days_to_month_end`) với **quy mô chi tiêu nền của từng người** (`spend_last_28d`, `daily_std_28d`) — ví dụ khoản tiền thuê nhà chỉ phát sinh khi sắp sang đầu tháng mới *và* tỷ lệ thuận với mức chi nền của hồ sơ đó. Tổ hợp cây quyết định nắm bắt tự nhiên tương tác ngưỡng này mà không bị nhạy cảm quá mức với ngoại lệ đơn lẻ, phù hợp cỡ mẫu vài trăm cửa sổ thời gian.
4. **`IsolationForest` không giám sát kèm hiệu chỉnh ngưỡng trên Validation (F4):** Trong thực tế quản lý thu chi cá nhân, người dùng không có sẵn bộ nhãn "bất thường/bình thường" đầy đủ ngay từ đầu và các khoản chi lạ rất đa dạng (chi số tiền vọt cao, chi sai danh mục quen thuộc, hoặc tần suất quẹt dày bất thường trong 24 giờ). `IsolationForest` (`n_estimators = 200`, `random_state = 42`) cô lập các điểm nằm ở vùng thưa của không gian đặc trưng nhân quả mà không cần nhãn huấn luyện ban đầu; ngưỡng cảnh báo `threshold` được khóa tại phân vị `0.95` của điểm bất thường trên tập `validation` và kết hợp bộ quy tắc giải thích tiếng Việt (`_build_reasons`) để người dùng hiểu rõ nguyên nhân cảnh báo.

---

## 4. Kết quả Thực nghiệm Đánh giá

### 4.1. Kết quả Dự báo Chi tiêu 7 Ngày (F3) trên Validation và Rolling CV
Lưới siêu tham số của `RandomForestRegressor` được chọn hoàn toàn trên `validation`, chốt cấu hình tối ưu `n_estimators = 100, max_depth = 6, min_samples_leaf = 2`.

**Bảng 2 — So sánh kết quả F3 trên tập Validation `synthetic` (`2026-06-30` → `2026-08-28`, `n = 64` mẫu):**

| Mô hình | MAE (VND) | RMSE (VND) | Số mẫu | Cải thiện MAE so với Baseline | Mục tiêu `>= 10%` |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `baseline_last_7d` | 2,325,125 | 3,281,353 | 64 | — | — |
| `linear_regression` | 1,009,690 | 1,446,200 | 64 | `+56.57%` | Đạt |
| **`random_forest` (`v1.0.0`)** | **`500,308`** | **`1,024,847`** | **64** | **`+78.48%`** | **Đạt** |

*(Nguồn số liệu: `artifacts/synthetic/metrics/validation_metrics.json`; biểu đồ: `artifacts/synthetic/figures/forecast_val_comparison.png`).*

**Bảng 3 — Chi tiết F3 theo từng hồ sơ trên tập Validation (`8` mẫu / hồ sơ, đơn vị: VND):**

| Hồ sơ | Baseline MAE | LinearReg MAE | RandomForest MAE | RandomForest RMSE |
| :--- | ---: | ---: | ---: | ---: |
| `user_001` | 990,750 | 958,868 | **202,307** | 254,115 |
| `user_002` | 1,078,500 | 1,035,585 | **145,235** | 179,500 |
| `user_003` | 1,860,500 | 976,649 | **350,720** | 464,864 |
| `user_004` | 2,637,250 | 887,136 | **675,894** | 1,312,877 |
| `user_005` | 2,419,625 | 1,074,874 | **488,776** | 801,637 |
| `user_006` | 2,599,625 | 719,107 | **746,094** | 1,041,762 |
| `user_007` | 3,748,625 | 1,277,574 | **794,561** | 1,783,696 |
| `user_008` | 3,266,125 | 1,147,730 | **598,873** | 1,206,853 |

**Bảng 4 — Kiểm chứng chéo cửa sổ mở rộng (`Expanding-Window Rolling CV` bên trong `train + validation`, `n = 40` mẫu/fold):**

| Fold | Mốc kết thúc Train | Cửa sổ Đánh giá CV | Baseline MAE (VND) | LinearReg MAE (VND) | RandomForest MAE (VND) |
| :---: | :---: | :---: | ---: | ---: | ---: |
| Fold 1 | `2026-04-30` | `2026-05-01` → `2026-06-09` | 2,684,650 | 1,220,618 | **558,801** |
| Fold 2 | `2026-06-09` | `2026-06-10` → `2026-07-19` | 1,948,700 | 1,131,805 | **498,556** |
| Fold 3 | `2026-07-19` | `2026-07-20` → `2026-08-28` | 1,975,200 | 872,450 | **259,808** |

Khi cửa sổ huấn luyện mở rộng dần từ Fold 1 sang Fold 3, sai số MAE của `random_forest` giảm ổn định từ `558,801 VND` xuống `259,808 VND` và vượt xa `baseline_last_7d` ở cả 8/8 hồ sơ lẫn 3/3 fold thời gian.

### 4.2. Kết quả Phát hiện Bất thường (F4) — Tách biệt rõ 3 nguồn đánh giá
Để tránh ngộ nhận học thuật, kết quả của `IsolationForest` (`v1.0.0`, ngưỡng khóa từ Validation `threshold = 0.076514`) được báo cáo tách rời thành ba phần độc lập:

**Bảng 5 — Tổng hợp đánh giá F4 tách biệt theo bản chất dữ liệu và nhãn:**

| Nguồn đánh giá | Quy mô mẫu | Chỉ số thực đo | Ý nghĩa và giới hạn diễn giải |
| :--- | ---: | :--- | :--- |
| **1. Tập Validation `synthetic` thường** (`validation_metrics.json`) | `782` giao dịch chi tiêu (đã loại chuyển nội bộ) | Số cảnh báo: **`40 / 782`** (**`5.12%`**), `threshold = 0.076514` | Phù hợp dải vận hành mục tiêu `1%–10%` để không gây quá tải thông báo cho người dùng. |
| **2. Nhánh chèn bất thường mô phỏng tách riêng** (`synthetic_anomaly_eval.json`) | `461` giao dịch (`48` bất thường chèn thật, `413` bình thường) | Báo `69` cảnh báo (`45` TP, `24` FP, `3` FN): **`Precision = 0.652`**, **`Recall = 0.938`**, **`F1 = 0.769`** | Chỉ đo khả năng bắt các mẫu đột biến chèn theo kịch bản mô phỏng; không đại diện độ chính xác ngoài thực tế. |
| **3. Rà 60 mẫu bằng AI theo ủy quyền** (`qa/issue-14/ai-review-20261215/`) | `60` dòng Validation (`30 top_alert` + `30 random_sample` trên 8 hồ sơ) | Nguồn SHA-256 đã xác nhận; mỗi lượt AI: 58 hợp lý, 2 thiếu ngữ cảnh. Nhóm top_alert: 28 hợp lý, 2 thiếu ngữ cảnh; nhóm ngẫu nhiên: 30 hợp lý | Nhận xét kỹ thuật của cùng AI trên ngữ cảnh trước giao dịch; không phải ground truth hay hai người độc lập, tách biệt nhãn chèn. |

*(Biểu đồ phân phối điểm: `artifacts/synthetic/figures/anomaly_score_distribution.png`).*

### 4.3. Đánh giá Tập `Test` Độc lập Cuối kỳ (`2026-08-29` → `2026-10-27`)

Sau xác nhận Khoa trong hội thoại, Codex chạy đúng một lần trên source `97b89ef`, audit `2026-12-15T18:39:52.772519+07:00`, `unlock_count=1`, không retry. Model/config/ngưỡng giữ nguyên; kết quả này không dùng để chọn lại tham số.

RandomForest MAE test **317,216.29 VND**, RMSE **428,210.33 VND**, cải thiện **86.40%** so baseline trên **64 cửa sổ** (8 hồ sơ × 8). F4: **44/779 cảnh báo (5.65%)**, ngưỡng cố định `0.07651422320743163`.

| Mô hình | MAE test (VND) | RMSE test (VND) | Số mẫu | Cải thiện MAE so baseline |
| --- | ---: | ---: | ---: | ---: |
| `baseline_last_7d` | 2,332,546.88 | 3,322,519.50 | 64 | — |
| `linear_regression` | 761,424.06 | 974,599.45 | 64 | 67.36% |
| `random_forest` | 317,216.29 | 428,210.33 | 64 | 86.40% |

| Hồ sơ | Số mẫu | Baseline MAE | LinearReg MAE | RF MAE | RF RMSE |
| --- | ---: | ---: | ---: | ---: | ---: |
| `user_001` | 8 | 975,750.00 | 640,276.38 | 229,939.05 | 304,358.23 |
| `user_002` | 8 | 1,122,000.00 | 509,949.60 | 177,655.00 | 202,232.15 |
| `user_003` | 8 | 1,816,125.00 | 493,362.45 | 300,644.91 | 391,244.28 |
| `user_004` | 8 | 2,849,750.00 | 1,008,653.74 | 610,234.12 | 747,148.46 |
| `user_005` | 8 | 2,507,000.00 | 665,108.72 | 278,488.68 | 366,751.85 |
| `user_006` | 8 | 2,384,625.00 | 660,844.53 | 262,977.00 | 309,674.62 |
| `user_007` | 8 | 3,721,500.00 | 1,049,733.47 | 373,230.85 | 409,791.27 |
| `user_008` | 8 | 3,283,625.00 | 1,063,463.59 | 304,560.70 | 473,015.69 |

Nguồn số đầy đủ: [test_metrics.json](../integration-review-20261215/final-test/test_metrics.json), [audit](../integration-review-20261215/final-test/test_evaluation_lock.json), [lệnh/log và hash](../integration-review-20261215/final-test/README.md). Mục tiêu giảm MAE 10% đạt trên holdout synthetic theo thời gian. Không suy ra hiệu quả ngoài thực tế; tỷ lệ cảnh báo F4 không phải precision/recall hoặc xác suất gian lận.

---

## 5. Phân tích Lỗi, Cảnh báo Sai, Vòng Phản hồi/Retrain và Hiệu năng

### 5.1. Phân tích nguyên nhân sai số F3 và độ quan trọng đặc trưng
Trích xuất trọng số `feature_importances_` từ cây `RandomForestRegressor` trong `bundle.joblib` (`v1.0.0`) cho thấy 6 đặc trưng đứng đầu chiếm **`85.59%`** tổng mức giảm phương sai:
- `days_to_month_end` (**`56.79%`**) và `origin_day_of_month` (**`5.88%`**): Xác định thời điểm sắp bước qua chu kỳ thanh toán hóa đơn lớn đầu/cuối tháng.
- `daily_std_28d` (**`13.73%`**), `spend_last_28d` (**`3.56%`**), `daily_mean_28d` (**`3.40%`**) và `spend_last_14d` (**`2.23%`**): Phản ánh quy mô và biên độ dao động chi tiêu nền của từng cá nhân.

**Nguyên nhân sai số còn lại:**
1. *Vì sao `baseline_last_7d` sai số cao (`2,325,125 VND`):* Ngay tuần vừa đóng tiền nhà (`housing`), `baseline_last_7d` dự báo tuần kế tiếp vẫn cao tương đương (dự báo lố); ngược lại ngay tuần trước kỳ đóng tiền nhà, nó lại dự báo thấp như tuần thường (dự báo hụt).
2. *Phân hóa sai số giữa các hồ sơ:* Trên `random_forest`, các hồ sơ có mức chi thuê nhà/hóa đơn lớn và biến động mua sắm tùy chọn cao như `user_007` (`MAE = 794,561 VND`, `RMSE = 1,783,696 VND`) và `user_006` (`MAE = 746,094 VND`) có sai số tuyệt đối lớn gấp ~4–5 lần hồ sơ chi tiêu nhỏ và đều như `user_002` (`MAE = 145,235 VND`). Khoảng chênh giữa `RMSE` và `MAE` ở `user_007` cho thấy các khoản chi đột xuất không theo chu kỳ lịch vẫn là nguồn lỗi chính không thể đoán trước chỉ từ lịch sử quá khứ.

### 5.2. Phân tích cảnh báo sai (False Positives) trong F4 và vai trò Vòng Phản hồi (`#18`)
Kiểm tra chi tiết 60 dòng trong `artifacts/synthetic/anomaly_manual_review_validation.csv` chỉ ra một hiện tượng kỹ thuật rất đáng chú ý:
- Trong `30` giao dịch có điểm bất thường cao nhất (`top_alert`, toàn bộ đều vượt ngưỡng `0.076514`), có tới **`16/30` giao dịch thuộc `housing`** (ví dụ `syn_user_008_00408`, `6,511,000 VND`, điểm `0.1768`, lý do *"Số tiền gấp 54.0 lần mức chi tiêu trung vị lịch sử của bạn"*) và **`11/30` giao dịch thuộc `utilities`** (còn lại `2 health`, `1 entertainment`). Ngược lại, `30` dòng lấy mẫu ngẫu nhiên (`24 food`, `6 transport`) có `0/30` cảnh báo.
- **Giải thích cơ chế gây cảnh báo giả cấu trúc:** Do giao dịch ăn uống/đi lại nhỏ lẻ (`food` + `transport` chiếm `3,565 / 4,182` giao dịch) kéo trung vị tổng thể của người dùng xuống thấp, các khoản chi định kỳ hằng tháng có giá trị lớn như tiền thuê nhà luôn có `log_amount` và `user_amount_ratio` rất cao (`> 50` lần trung vị chung), khiến cây cô lập dễ xếp chúng vào nhóm ngoại lệ dù tỷ số trong cùng danh mục `housing` (`user_cat_amount_ratio ≈ 1.0`) là bình thường. Trên tập chèn mô phỏng `anomaly_eval.csv`, cơ chế này giúp bắt được **`45/48` (`93.75%`)** bất thường thật nhưng cũng sinh ra **`24/69` (`34.78%`)** cảnh báo nhầm.

Đây chính là lý do hệ thống **không tự động khóa/xóa giao dịch** mà thiết kế **vòng phản hồi khép kín** đã được kiểm chứng thực nghiệm tại [`docs/issue-18/feedback-retrain-evidence.md`](../issue-18/feedback-retrain-evidence.md) ([PR #56](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/56)):

**Bảng 6 — Kết quả kiểm chứng vòng `HTTP Feedback → CSV 5 trường → Retrain → Quality Gate` (`#18`):**

| Kịch bản thực nghiệm | Đầu vào & Điều kiện kiểm định | Quyết định của `Quality Gate` | Trạng thái `active.json` & Lịch sử |
| :--- | :--- | :--- | :--- |
| ** Đa user trùng `transaction_id` công khai** | Hai user cùng mã giao dịch nhưng phản hồi trái ngược (`true` vs `false`) | Adapter ánh xạ 1–1 `[user_id, transaction_id]` trên bản sao pipeline; không mất giao dịch, không ghép chéo nhãn | Giữ nguyên ID công khai trên SQLite / HTTP / CSV |
| **Candidate `v1.1.0` hợp lệ** | CSV phản hồi 5 trường xuất từ `GET /feedback/export`; loại 2 bất thường đã xác nhận khỏi nền `train` | `f3_gate_ok=true` (`MAE 500,307.65 <= active * 1.02`), `f4_gate_ok=true` (`alert_rate 5.12%` trong `[1%, 10%]`), `smoke_test=true` → **`promoted = true`** | Chuyển atomic sang `v1.1.0`, bảo toàn nguyên vẹn `v1.0.0`, FastAPI nạp lại trả `v1.1.0` |
| **Candidate `v1.2.0-candidate` suy giảm** | Ngưỡng cổng chất lượng F4 không đạt (`f4_gate_ok = false`) | **`promoted = false`** (tự động từ chối thay thế mô hình đang chạy) | Giữ nguyên bản ổn định trước đó; lưu `retrain_report.json` để kiểm toán |

### 5.3. Kết quả Đo Hiệu năng Suy luận và Cấu hình Máy Đo
Hệ thống yêu cầu thời gian phản hồi suy luận `<= 3.0 giây` cho 1 người dùng sau khi nạp mô hình vào bộ nhớ (`lifespan` startup). Cả hai phép đo ở tầng thư viện Python ML trực tiếp và tầng HTTP API tích hợp đều vượt xa mục tiêu SLA:

**Bảng 7 — Kết quả đo độ trễ suy luận sau khi nạp mô hình (`SLA <= 3,000 ms`):**

| Tầng đo & Nguồn biên nhận | Cấu hình môi trường đo | Số lần đo | Trung vị / Mean | P95 | Chậm nhất (Max) | Kết luận SLA |
| :--- | :--- | ---: | ---: | ---: | ---: | :---: |
| **Python ML trực tiếp (`F3 + F4`)**<br>Biên bản Nhân ngày 13/12 (số đo lịch sử) | `macOS-27.2.1-arm64-arm-64bit` (`Apple Silicon arm64`), `Python 3.12.11` | `25` lượt | `Mean = 71.00 ms`<br>(`P50 = 69.41 ms`) | **`75.60 ms`** | `103.50 ms` | **Đạt** (`< 3,000 ms`) |
| **Python ML trực tiếp — lượt final-test 15/12/2026**<br>[latency_benchmark.json](../integration-review-20261215/final-test/latency_benchmark.json) | Windows 11 AMD64, Python 3.12.10 | 25 lượt | Mean = 210.35 ms | **264.14 ms** | 267.96 ms | **Đạt** |
| **HTTP `GET /forecast?as_of_date=2026-08-21`**<br>`docs/issue-27/demo/latency.json` | FastAPI + SQLite phiên `U001` tích hợp trên máy chạy smoke QA (`#27`) | `20` lượt | `Median = 72.65 ms` | **`78.63 ms`** | `82.32 ms` | **Đạt** (`< 3,000 ms`) |
| **HTTP `GET /anomalies`**<br>`docs/issue-27/demo/latency.json` | FastAPI + SQLite phiên `U001` (`365` giao dịch chi tiêu) trên máy chạy smoke QA (`#27`) | `20` lượt | `Median = 134.75 ms` | **`147.39 ms`** | `196.94 ms` | **Đạt** (`< 3,000 ms`) |

---

## 6. Giới hạn Hệ thống và Hướng Phát triển

1. **Giới hạn về dữ liệu mô phỏng:** Mô hình `v1.0.0` hiện được huấn luyện và đánh giá trên dữ liệu mô phỏng `synthetic` có tính chu kỳ rõ rệt; mức cải thiện `+78.48%` so với baseline trên Validation không đại diện cho sai số trên sao kê ngân hàng thực tế vốn chịu nhiều cú sốc chi tiêu ngoại sinh (ốm đau, du lịch, hiếu hỉ). Luồng dữ liệu thực công khai (`real_public`) và thử nghiệm người dùng dài hạn là bước cần bổ sung tiếp theo.
2. **Giới hạn khởi động lạnh (`Cold-start < 28 ngày`):** Người dùng mới sử dụng dưới `28` ngày lịch sử chưa thể nhận dự báo F3 bằng học máy (`status = "insufficient_data"`), và dưới `5` giao dịch chi tiêu thì F4 phải dựa vào thống kê nền chung của tập huấn luyện thay vì thói quen cá nhân.
3. **Ranh giới nghiệp vụ bắt buộc:**
   - Dự báo F3 chỉ ước lượng tổng chi **7 ngày tiếp theo** bằng VND, **không tự quy đổi thành dự báo chi tiêu tháng** (các kịch bản tiết kiệm tháng ở F5 dùng giả định ngân sách tường minh do người dùng kiểm soát, còn thống kê F2 là thống kê mô tả thuần túy không gắn nhãn AI/ML).
   - Điểm bất thường F4 là độ lệch thống kê so với lịch sử chi tiêu, **tuyệt đối không phải xác suất gian lận tài chính** và chỉ đóng vai trò gợi ý để người dùng xem xét, xác nhận **Đúng / Sai**.
4. **Cơ chế huấn luyện lại an toàn:** Việc cập nhật mô hình từ phản hồi được thực hiện theo lô ngoại tuyến (`scripts/retrain.py`) có cổng kiểm định `Quality Gate` và quản lý phiên bản rollback, không tự động huấn luyện trực tuyến trên từng HTTP request để đảm bảo tính ổn định và khả năng kiểm toán.
