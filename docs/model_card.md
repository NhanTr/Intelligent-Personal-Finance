# Model Card — Hệ thống Dự báo Chi tiêu (F3) & Cảnh báo Bất thường (F4)

> **Từ 01/01/2027:** ứng dụng dùng F4 `v1.1.0`, xem [kết quả và giới hạn](vietnam-population/ALERTS.md). Các số F4 bên dưới là của
> `v1.0.0`. Báo cáo dưới đây lưu kết quả lịch sử tại commit `49e85e9`. Từ API `0.16.0`, cả hai gói F4 chỉ chứa bộ phát hiện bất thường.
> Ứng dụng dùng [dự báo cuối tháng](../artifacts/month_outlook/active.json) và đã gỡ dự báo tuần.

## 1. Mục tiêu và Phạm vi Sử dụng
- **F3 (Hồi quy):** Dự báo tổng chi tiêu (VND) trong **7 ngày tiếp theo** cho người dùng có tối thiểu **28 ngày lịch sử**.
- **F4 (Isolation Forest):** Chấm điểm mức độ bất thường cho từng giao dịch chi tiêu (không tính chuyển khoản nội bộ) kèm lời giải thích ngữ cảnh để người dùng tự kiểm tra.
- **Giới hạn quan trọng:**
  - Không dự đoán cho người dùng `< 28 ngày` lịch sử (`status = insufficient_data`).
  - Không tự động quy đổi dự báo 7 ngày thành dự báo tháng.
  - Điểm bất thường **không phải** xác suất gian lận; hệ thống tuyệt đối không tự xóa hay chặn giao dịch.
  - Kết quả trên dữ liệu mô phỏng (`synthetic`) chỉ mang tính minh họa kỹ thuật, không chứng minh hiệu quả thực tế bên ngoài.

## Luồng A — Mô phỏng Đa người dùng VND (`synthetic` — Minh họa kỹ thuật)

- **Phiên bản đang kích hoạt (`active`):** `v1.0.0`
- **Thời điểm huấn luyện:** `2026-11-25T13:03:19.368894+07:00` | **scikit-learn:** `1.9.1` | **Seed:** `42` | **Config hash:** `1968cd04cb6f343d`
- **Mốc chia tập (60/20/20):** `{"train_start": "2026-01-01", "train_end": "2026-06-29", "val_start": "2026-06-30", "val_end": "2026-08-28", "test_start": "2026-08-29", "test_end": "2026-10-27"}`
- **Mô hình F3 được chọn trên Validation:** `random_forest` (Fallback cơ sở: `False`)

### Kết quả F3 trên Validation (Đơn vị: VND — Không dùng MAPE)

| Mô hình | MAE (VND) | RMSE (VND) | Số mẫu | Cải thiện vs Baseline (%) | Đạt mục tiêu >= 10%? |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `baseline_last_7d` | 2,325,125 | 3,281,353 | 64 | — | — |
| `linear_regression` | 1,009,690 | 1,446,200 | 64 | +56.57% | Đạt |
| `random_forest` | 500,308 | 1,024,847 | 64 | +78.48% | Đạt |

#### Chi tiết F3 theo từng hồ sơ trên Validation (Đơn vị: VND)

| Hồ sơ | Số mẫu | Baseline MAE | LinearReg MAE | `random_forest` MAE | `random_forest` RMSE |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `user_001` | 8 | 990,750 | 958,868 | 202,307 | 254,115 |
| `user_002` | 8 | 1,078,500 | 1,035,585 | 145,235 | 179,500 |
| `user_003` | 8 | 1,860,500 | 976,649 | 350,720 | 464,864 |
| `user_004` | 8 | 2,637,250 | 887,136 | 675,894 | 1,312,877 |
| `user_005` | 8 | 2,419,625 | 1,074,874 | 488,776 | 801,637 |
| `user_006` | 8 | 2,599,625 | 719,107 | 746,094 | 1,041,762 |
| `user_007` | 8 | 3,748,625 | 1,277,574 | 794,561 | 1,783,696 |
| `user_008` | 8 | 3,266,125 | 1,147,730 | 598,873 | 1,206,853 |

#### Kiểm chứng chéo cửa sổ mở rộng (Expanding-Window Rolling CV trong Train+Validation)

| Fold | Train kết thúc | Cửa sổ CV | Số mẫu | Baseline MAE | LinearReg MAE | RandomForest MAE |
| :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| 1 | `2026-04-30` | `2026-05-01` → `2026-06-09` | 40 | 2,684,650 | 1,220,618 | 558,801 |
| 2 | `2026-06-09` | `2026-06-10` → `2026-07-19` | 40 | 1,948,700 | 1,131,805 | 498,556 |
| 3 | `2026-07-19` | `2026-07-20` → `2026-08-28` | 40 | 1,975,200 | 872,450 | 259,808 |

### Kết quả F4 (Isolation Forest) trên Validation
- **Ngưỡng bất thường (`threshold`):** `0.076514`
- **Tỷ lệ cảnh báo trên Validation:** `5.12%` (`40/782` giao dịch)
- **Lưu ý nghiệp vụ:** Điểm bất thường không phải xác suất gian lận; chỉ cảnh báo để người dùng xem xét và xác nhận đúng/sai.

### Kết quả Nhóm Kiểm thử Chèn Bất thường Mô phỏng (Tách riêng)
- **Precision:** `0.652` | **Recall:** `0.938` | **F1:** `0.769` | **Số cảnh báo:** `69/461`

### Hiệu năng Suy luận (1 người dùng sau khi nạp mô hình)
- **Số lần đo:** `25` | **Mean:** `210.35 ms` | **P95:** `264.14 ms` | **Max:** `267.96 ms` (Mục tiêu `<= 3.0s`: `Đạt`)
- **Cấu hình máy:** `Windows-11-10.0.26300-SP0 (AMD64) — Python 3.12.10`

### Kết quả trên Tập Test Độc lập
- **Số lần mở khóa Test (`unlock_count`):** `1`
- **Dấu vết kiểm toán (`test_evaluation_lock.json`):** thời điểm `2026-12-15T18:39:52.772519+07:00` | `config_hash = 1968cd04cb6f343d` | lý do: `Khoa approved final frozen v1.0.0 evaluation, AI review exception documented (#17)`

| Mô hình | Test MAE (VND) | Test RMSE (VND) | Số mẫu | Cải thiện vs Baseline (%) |
| :--- | ---: | ---: | ---: | ---: |
| `baseline_last_7d` | 2,332,547 | 3,322,520 | 64 | — |
| `linear_regression` | 761,424 | 974,599 | 64 | +67.36% |
| `random_forest` | 317,216 | 428,210 | 64 | +86.40% |

#### Chi tiết F3 theo từng hồ sơ trên Test Độc lập (Đơn vị: VND)

| Hồ sơ | Số mẫu | Baseline MAE | LinearReg MAE | `random_forest` MAE | `random_forest` RMSE |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `user_001` | 8 | 975,750 | 640,276 | 229,939 | 304,358 |
| `user_002` | 8 | 1,122,000 | 509,950 | 177,655 | 202,232 |
| `user_003` | 8 | 1,816,125 | 493,362 | 300,645 | 391,244 |
| `user_004` | 8 | 2,849,750 | 1,008,654 | 610,234 | 747,148 |
| `user_005` | 8 | 2,507,000 | 665,109 | 278,489 | 366,752 |
| `user_006` | 8 | 2,384,625 | 660,845 | 262,977 | 309,675 |
| `user_007` | 8 | 3,721,500 | 1,049,733 | 373,231 | 409,791 |
| `user_008` | 8 | 3,283,625 | 1,063,464 | 304,561 | 473,016 |

#### Kết quả F4 (Isolation Forest) trên Tập Test Độc lập
- **Ngưỡng bất thường đã khóa từ Validation (`threshold`):** `0.076514`
- **Tỷ lệ cảnh báo trên Test:** `5.65%` (`44/779` giao dịch chi tiêu không phải chuyển khoản nội bộ)
- **Ranh giới diễn giải:** Kết quả trên dữ liệu `synthetic` chỉ mang tính minh họa kỹ thuật; điểm bất thường **không phải xác suất gian lận** và được báo cáo tách biệt khỏi nhóm chèn bất thường mô phỏng cũng như phiếu rà thủ công.

---

## Luồng B — Dữ liệu Công khai Kaggle (`real_public` — Benchmark thực tế 1 hộ gia đình)

*Chưa có mô hình huấn luyện cho luồng `real_public`.*
