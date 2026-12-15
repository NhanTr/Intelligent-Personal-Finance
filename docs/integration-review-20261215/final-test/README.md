# Đánh giá test cuối kỳ một lần — synthetic v1.0.0

Khoa xác nhận trong hội thoại: **“ok thực hiện đi em”** sau hồ sơ cấu hình/hash và ngoại lệ hai lượt AI. Codex thực hiện thay phần được ủy quyền; không ký thay Nhân/Duy hoặc tự tạo GitHub approval của họ.

- Source thực thi: `97b89ef73b8980fc8f13b8add876f20ac949a3d1`; mã thuật toán khớp ứng viên `e481f2c` và hash preflight `9cc4674`.
- Audit: `2026-12-15T18:39:52.772519+07:00`, `unlock_count=1`, `is_implementation_bugfix_rerun=false`; đúng một lần gọi, không retry.
- Model `v1.0.0`, seed 42, config `1968cd04cb6f343d`, RF (100,6,2); model/config/data sau chạy giữ nguyên hash.
- Train 01/01–29/06, validation 30/06–28/08, test 29/08–27/10/2026; target 7 ngày, purge biên; model/ngưỡng được chọn trước test.
- Runtime Windows AMD64, Python 3.12.10, scikit-learn 1.9.1, pandas 2.3.3, numpy 2.5.5, joblib 1.6.0 theo uv.lock.

## Kết quả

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

Mục tiêu giảm MAE tối thiểu 10% so baseline: **đạt trên tập test synthetic**. Đây là holdout theo thời gian trên cùng bộ sinh mô phỏng, chưa chứng minh hiệu quả trên sao kê ngoài thực tế. Không dùng kết quả này để đổi model, feature, ngưỡng hay seed.

F4 chỉ có tỷ lệ cảnh báo vì test thường không có nhãn gian lận độc lập. Precision/Recall/F1 từ benchmark chèn riêng không được gộp vào test thường. CSV `anomaly_manual_review_test.csv` là mẫu xuất sau đánh giá, các cột nhãn để trống; không phải 60 nhãn validation và không phải kết quả gán nhãn test.

## Dấu vết và kiểm chứng

- [Preflight trước mở test](approved-preflight.json), [xác nhận](authorization.json), [lệnh/exit code](execution.json), [log](evaluate.log), [audit](test_evaluation_lock.json), [metrics nguyên gốc](test_metrics.json), [hash output](outputs-sha256.json).
- [Model card sinh từ chính lượt chạy](model_card.md), [validation](validation_metrics.json), [benchmark chèn](synthetic_anomaly_eval.json), [độ trễ](latency_benchmark.json).
- 25 lần suy luận Python ML trong lượt này: mean 210.35 ms, P95 264.14 ms, max 267.96 ms — đạt SLA 3.000 ms. Các số macOS/HTTP trước đó là lượt khác.
- Bản audit/metrics canonical cũng được Git theo dõi tại `artifacts/synthetic/metrics/`. Guard dùng bản canonical sẽ chặn lần mở tiếp theo nếu không có lý do bugfix; không kiểm tra guard bằng cách chạy evaluate thật lần nữa.
- Hai phiếu validation AI có 58 hợp lý + 2 thiếu ngữ cảnh/lượt; Khoa chấp nhận ngoại lệ phương pháp, số người review độc lập vẫn là 0.

## Trạng thái bàn giao

Phần đánh giá được phép đã hoàn tất và tài liệu đã đối chiếu. PR #65 cần review độc lập và CI trước merge theo CONTRIBUTING. Issue #14/#17/#19/#25 chỉ đóng sau nghiệm thu PR; #24 vẫn cần xác nhận cài sạch độc lập theo đúng phạm vi, #5 và #57 xử lý riêng. Không suy ra nghiệm thu MB thật hoặc native Android.
