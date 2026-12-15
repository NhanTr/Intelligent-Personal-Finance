# Hồ sơ khóa cấu hình trước nghiệm thu ML cuối — 15/12/2026

**Trạng thái: đã đánh giá test đúng một lần sau xác nhận Khoa.** Audit `2026-12-15T18:39:52.772519+07:00`, `unlock_count=1`, không chạy lại. RandomForest MAE test **317,216.29 VND**, RMSE **428,210.33 VND**, cải thiện **86.40%** so baseline trên **64 cửa sổ** (8 hồ sơ × 8). F4: **44/779 cảnh báo (5.65%)**, ngưỡng cố định `0.07651422320743163`.

Kết quả và dấu vết đầy đủ tại [final-test/](final-test/README.md). Source thực thi `97b89ef` chỉ thêm bản ghi xác nhận vào ứng viên `e481f2c`; các hash model/config/data/evaluate/guard/renderer đã đối chiếu preflight. Model v1.0.0 giữ nguyên. PR #65 chờ review/CI trước tích hợp; các nội dung chuẩn bị dưới đây được giữ để truy vết.

## Cấu hình đề nghị giữ cố định

- Luồng synthetic: 4.182 giao dịch, 9 hồ sơ; seed 42, config `1968cd04cb6f343d`.
- Bundle v1.0.0: SHA-256 `03ebf53ea3151afef3f019188c7d9d275d3895202ab31d7f627e1492bd21665f`.
- F3 RandomForest: 100 cây, max_depth 6, min_samples_leaf 2; 16 đặc trưng nhân quả.
- F4 IsolationForest: 200 cây, ngưỡng `0.07651422320743163` từ validation.
- Train 01/01–29/06, validation 30/06–28/08, test 29/08–27/10/2026; purge biên
  mục tiêu 7 ngày. Giữ baseline/LR/RF để so sánh MAE/RMSE VND theo hồ sơ.

## Bằng chứng đã chuẩn bị

[Validation tái lập](validation_metrics.json) khớp MAE RF `500307.64846745215`
VND, cải thiện `78.48254831600657%`; F4 `40/782`. Benchmark chèn bất thường
được lưu riêng trong [synthetic_anomaly_eval.json](synthetic_anomaly_eval.json).
[25 lượt đo Windows/Python 3.12.10](latency_benchmark.json) có P95 241,55 ms,
max 272,95 ms; đây là máy/lượt đo khác bằng chứng macOS trước đó.

Hai phiếu [rà 60 mẫu](../../qa/issue-14/ai-review-20261215/summary.json) đều do
Codex thực hiện theo ủy quyền thay vai Khoa và Duy: 58 hợp lý, 2 thiếu ngữ cảnh
mỗi lượt. Đây là ngoại lệ đối với yêu cầu hai người độc lập; không dùng số đồng ý
để báo inter-rater reliability hay độ chính xác. Hai mẫu y tế giữ thiếu ngữ cảnh.
Các nhãn không đi vào retrain hoặc chọn lại model/ngưỡng.

Kiểm tra cây local, lịch sử refs đã fetch và hồ sơ Nhân bàn giao chưa tìm thấy
kết quả/audit test cuối kỳ. Giới hạn: không thể chứng minh mọi máy/Colab riêng
chưa từng chạy; nếu có bằng chứng cũ phải thu hồi trước khi chạy mới.

## Điều kiện cho lần mở test

**Cổng tự động đã đạt trên cây sạch `e6846c0`**: 546 Python, 90 hồi quy
Streamlit, 33 E2E; Flutter analyze/test/build, F1–F5 và SePay giả lập đều đạt.
[Báo cáo](automatic/report.json) gắn commit, tree, source hash và bundle Web;
`dirty=false`, `auto=passed`, `live=pending`, `full=pending_live`. Đây là venv
mới cài 73 gói frozen trên Windows/Python 3.12.10, SQLite riêng. Giới hạn:
kiểm chứng tự động bởi Codex trên máy Khoa; không thay bằng chứng một người
thứ hai cài trên máy khác, không chứng nhận Android hoặc MB thật.

Khoa đã xác nhận cấu hình/hash và chấp nhận phương pháp rà AI thay hai người; lần chạy được ghi ở final-test/. Phần quy trình sau là mô tả trước khi thực hiện.
Sau xác nhận, kiểm lại hash và audit trên đúng ứng viên, chạy lệnh ghi trong
`preflight.json` **một lần**. Nếu phát hiện lần chạy trước, dừng để đối chiếu.
Không đổi model, đặc trưng, ngưỡng, split hoặc seed từ kết quả test; mục tiêu không
đạt vẫn báo đúng. Lỗi triển khai phải giữ lần chạy lỗi và xin chốt lý do trước chạy lại.

Chạy ở `.cache/ml-final-evaluation`, vì evaluate sinh lại phiếu validation và xóa
các cột nhãn. Phiếu AI gốc/CSV nguồn vẫn giữ riêng. Sau chạy lưu audit, metrics,
hash và log vào hồ sơ Git; cập nhật model card/báo cáo/slide từ cùng kết quả.
CI chỉ kiểm tra guard bằng dữ liệu tạm, không mở tập test cuối kỳ.

PR #57 và live ngân hàng thật nằm ngoài đợt tích hợp này. #5 còn sai lệch approval
(thực tế 0, yêu cầu 1); #24/#25 chỉ được nghiệm thu trên bằng chứng đúng ứng viên.

## Bổ sung kiểm tra trạng thái audit

PR #65 bổ sung xử lý báo cáo khi audit đã tồn tại nhưng chưa có test metrics:
model card ghi rõ lần mở chưa hoàn chỉnh, không báo test chưa mở. Chín test
reporting/guard đạt sau sửa. Kết quả cổng tự động e6846c0 ở trên thuộc ứng viên
trước bổ sung renderer này; CI của PR #65 kiểm chứng commit cập nhật. Model,
đặc trưng, split, ngưỡng và mã tính metrics không thay đổi.
