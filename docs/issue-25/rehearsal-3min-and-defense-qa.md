# Kịch bản Diễn tập Phần ML 3 Phút (`05:00–08:00`) và Cẩm nang Hỏi – Đáp Phản biện — `N4-03` (#25)

> **Mô tả mô hình v1.** Bản đang dùng cho tài khoản cá nhân là dự báo v3. Kịch bản và câu trả lời mới nằm ở [hồ sơ bảo vệ](../issue-29/README.md); trang này giữ để trả lời câu hỏi về v1.

> **Cập nhật phương pháp 15/12/2026:** mô tả rà 60 mẫu là hai lượt AI theo ủy quyền, không phải hai người đánh giá độc lập. Khi hỏi kết quả test, chỉ dùng audit/metrics đã được chốt; test đã đánh giá đúng một lần, `unlock_count=1`; nguồn final-test. Kết luận khả năng áp dụng ngoài dữ liệu mô phỏng cần đánh giá riêng.

Tài liệu này phục vụ diễn tập cá nhân của **Nhân (`@NhanTr`)** và tổng duyệt 10 phút cùng **Khoa** và **Duy** (khớp trực tiếp khung giờ `05:00–08:00` trong [`docs/issue-27/kich-ban-10-phut.md`](../issue-27/kich-ban-10-phut.md)).

---

## 1. Checklist Smoke 60 Giây Trước Khi Lên Trình Bày (Không mở khóa Tập `Test`)

1. Kiểm tra `artifacts/models/active.json` trỏ đúng `"version": "v1.0.0"`.
2. Trên ứng dụng Sổ Mây đã đăng nhập `U001` (`demo`):
   - Màn **Dự báo**: Ngày gốc `21/08/2026`, tổng chi dự kiến tuần `22–28/08/2026` hiển thị **`709.187 VND`**, mô hình `random_forest (v1.0.0)`, đủ `233 >= 28` ngày lịch sử.
   - Màn **Cảnh báo**: Danh sách cảnh báo có điểm, ngưỡng `0.0765`, lời giải thích tiếng Việt và nút xác nhận **Đúng / Sai**.
3. Mở sẵn Slide 6–8 (hoặc video dự phòng `docs/issue-27/demo/so-may-f1-f5.webm`).

---

## 2. Kịch bản Diễn tập Bấm giờ Đúng 3 Phút (`05:00–08:00` · ~405 từ · tốc độ 135 từ/phút)

### Phút 1 (`05:00–06:10` · 70 giây · Slide 6) — Dự báo 7 ngày (F3), Baseline & Chống rò rỉ
> "Tiếp nối con số dự báo **709.187 đồng** cho tuần 22 đến 28/08 trên tài khoản U001 mà Duy vừa thao tác, mình xin trình bày thiết kế học máy của hai luồng F3 và F4.
>
> Ở F3, hệ thống dự báo tổng chi tiêu **7 ngày tiếp theo bằng đồng Việt Nam** chỉ khi hồ sơ có đủ tối thiểu **28 ngày lịch sử đã xác nhận**, và tuyệt đối **không nhân hệ số quy đổi 7 ngày thành dự báo tháng**. Nếu tài khoản mới dưới 28 ngày, API trả trạng thái `insufficient_data` thay vì đoán số 0; nếu thiếu tệp mô hình, hệ thống tự động hạ về `baseline_last_7d` — tức tổng chi 7 ngày gần nhất — để ứng dụng luôn vận hành an toàn.
>
> Toàn bộ 4.182 giao dịch mô phỏng trên 9 hồ sơ được tách riêng chuyển khoản nội bộ, cắt theo thời gian 60/20/20 và **purge hoàn toàn các cửa sổ 7 ngày vắt qua ranh giới tập** để không rò rỉ tương lai. Trên 64 cửa sổ Validation, Random Forest giảm sai số MAE từ **2,33 triệu xuống còn 500 nghìn đồng**, cải thiện **78,48%** so với baseline và vượt ở cả 8/8 hồ sơ; sau khóa cấu hình, Test được đánh giá đúng một lần: RF MAE 317.216 VND, giảm 86,40% so baseline trên 64 cửa sổ synthetic; F4 test 44/779 cảnh báo (5,65%)."

### Phút 2 (`06:10–07:10` · 60 giây · Slide 7) — Cảnh báo bất thường (F4) & Vòng Feedback/Retrain
> "Ở F4, nhóm dùng **Isolation Forest** với các đặc trưng hoàn toàn nhân quả tính từ lịch sử trước thời điểm giao dịch. Với ngưỡng khóa tại phân vị 0,95 trên Validation (`0,0765`), tỷ lệ cảnh báo giữ ở mức **5,12%** — không gây quá tải thông báo — đồng thời phát hiện được **93,8%** mẫu bất thường trên tập chèn kiểm thử riêng.
>
> Nhóm nhấn mạnh điểm bất thường là độ lệch thống kê so với thói quen chi tiêu, **không phải xác suất gian lận**, và hệ thống không tự xóa hay chặn giao dịch — bởi các hóa đơn định kỳ giá trị lớn như tiền thuê nhà cũng có thể lệch mạnh so với trung vị ăn uống hằng ngày. Thay vào đó, người dùng xem lý do tiếng Việt và xác nhận **Đúng hoặc Sai** có đối chiếu `Transaction-Fingerprint`. Phản hồi xuất ra CSV 5 cột, qua bộ ánh xạ khóa đa người dùng `[user_id, transaction_id]` để huấn luyện ứng viên mới, và chỉ được kích hoạt khi vượt qua **Quality Gate**, giữ nguyên bản cũ để rollback nếu suy giảm."

### Phút 3 (`07:10–08:00` · 50 giây · Slide 8) — Hiệu năng SLA & Giới hạn trung thực
> "Về hiệu năng, nhờ nạp bundle `v1.0.0` một lần khi khởi động FastAPI, lượt macOS/HTTP lịch sử có P95 dưới 150 mili-giây. Lượt Windows mới 25 lần có P95 264,14 mili-giây; cả hai nguồn đều đạt mục tiêu 3 giây và được ghi riêng cấu hình máy.
>
> Cuối cùng, nhóm ghi nhận rõ ba giới hạn trung thực: thứ nhất, số liệu hiện tại đo trên bộ dữ liệu mô phỏng có tính chu kỳ nên không đồng nhất với hiệu quả trên sao kê ngân hàng thực tế; thứ hai, hồ sơ dưới 28 ngày và các khoản chi đột xuất phi chu kỳ vẫn là giới hạn tự nhiên của dự báo chuỗi thời gian ngắn; và thứ ba, việc huấn luyện lại chạy theo lô có kiểm định ngoại tuyến chứ không tự thay mô hình trực tuyến trên từng request."

---

## 3. Bộ Câu hỏi & Đáp án Phản biện Hội đồng Chuyên sâu (6 Chủ đề Bắt buộc)

### Câu 1 — Về Baseline: *Vì sao nhóm chọn `baseline_last_7d` mà không dùng trung bình toàn lịch sử, và khi nào hệ thống dùng baseline trong thực tế?*
- **Trả lời gọn:** Chi tiêu cá nhân biến thiên theo mức sống gần nhất của từng người; lấy tổng chi **7 ngày liền trước (`spend_last_7d`)** là baseline chuỗi thời gian trực quan, không cần huấn luyện và phản ánh ngay mặt bằng chi hiện tại. Trong hệ thống thực tế, `baseline_last_7d` đóng hai vai trò: (1) thước đo kiểm định bắt buộc (mô hình ML phải giảm MAE tối thiểu `>= 10%` trên Validation mới được chọn), và (2) **cơ chế dự phòng sống còn (`status = "fallback_baseline"`)** khi thiếu hoặc hỏng file `.joblib` để API `/forecast` vẫn trả kết quả hợp lệ mà không gây lỗi `500`.

### Câu 2 — Về Độ đo (`Metrics`): *Tại sao nhóm chỉ báo cáo `MAE` và `RMSE` bằng VND mà tuyệt đối không dùng `MAPE` (% sai số)?*
- **Trả lời gọn:** Qua EDA trên dữ liệu thu chi cá nhân, có tới **`19.88%` số ngày không phát sinh chi tiêu (`0 VND`)** và nhiều tuần chi tiêu rất thấp. Với `MAPE`, mẫu số tiến về `0` làm sai số phần trăm tiến ra vô cùng hoặc lệch nặng về các tuần chi ít, trong khi người dùng quản lý ngân sách quan tâm trực tiếp **lệch bao nhiêu tiền đồng (`VND`)**. Vì vậy, nhóm dùng **`MAE (VND)`** để đo sai số tuyệt đối trung bình trực quan và **`RMSE (VND)`** để phạt nặng các tuần dự báo lệch lớn (như kỳ đóng tiền thuê nhà).

### Câu 3 — Về Chống rò rỉ dữ liệu (`Data Leakage`): *Nhóm đã làm gì để đảm bảo kết quả giảm 78,48% MAE trên Validation không phải do rò rỉ tương lai?*
- **Trả lời gọn:** Nhóm khóa 4 lớp chống leakage đã được kiểm thử tự động trong `tests/test_split_and_leakage.py` và `tests/test_causal_features.py`:
  1. **Chia tập theo trục thời gian cố định `60/20/20`** (`train <= 29/06`, `val 30/06–28/08`, `test >= 29/08`), không bao giờ `shuffle` ngẫu nhiên giao dịch.
  2. **Purge biên 7 ngày (`assign_forecast_origins`):** Mọi ngày gốc `t` ở cuối tập `train` (`23–29/06`) có cửa sổ mục tiêu `[t+1, t+7]` tràn sang `validation`, hoặc cuối `validation` (`22–28/08`) tràn sang `test`, đều bị loại bỏ hoàn toàn (`split = None`).
  3. **Đặc trưng nhân quả nghiêm ngặt:** Đặc trưng F3 tại ngày `t` chỉ nhìn dữ liệu `<= t`; đặc trưng F4 của giao dịch lúc `ts` chỉ tính trên giao dịch có `timestamp < ts` (thống kê fallback chỉ `fit` trên `train`, và chuyển khoản nội bộ `is_internal_transfer` đã bị loại trước khi tính tổng chi).
  4. **Khóa tập `Test` một chiều (`TestLockGuard`):** Toàn bộ chọn mô hình, lưới siêu tham số RF và ngưỡng F4 chỉ làm trên `train + validation` (kèm 3-fold Expanding-Window Rolling CV kết thúc `<= 28/08`); tập `test` bị khóa bằng file kiểm toán, CI không bao giờ mở.

### Câu 4 — Về `anomaly_score` và Cảnh báo sai: *Điểm `anomaly_score` được tính thế nào, có phải xác suất gian lận không, và mô hình hay báo nhầm ở trường hợp nào nhất?*
- **Trả lời gọn:** Trong `IsolationForest`, các điểm dị biệt dễ bị cô lập ở độ sâu cây ngắn hơn; nhóm lấy `anomaly_score = -decision_function(X)` (giá trị càng dương càng lệch khỏi phân phối nền) và khóa ngưỡng `threshold = 0.076514` tại **phân vị `0.95` của tập Validation** (tạo tỷ lệ cảnh báo `5.12%` = `40/782`).
- Đây là **điểm độ lệch thống kê không giám sát, hoàn toàn KHÔNG phải xác suất gian lận đã hiệu chỉnh xác suất**. Phân tích 30 cảnh báo cao nhất trên Validation chỉ ra trường hợp dễ báo nhầm nhất là **hóa đơn định kỳ giá trị lớn (`housing` chiếm 16/30, `utilities` chiếm 11/30)**: do bữa ăn/đi lại hằng ngày (`food`, `transport`) chiếm đa số giao dịch nên trung vị chung của user rất thấp, làm tiền nhà hằng tháng gấp `> 50` lần trung vị chung. Nhờ chỉ hiển thị cảnh báo kèm lý do tiếng Việt để người dùng xác nhận chứ không tự chặn giao dịch, thiết kế này vừa an toàn vừa thực tế.

### Câu 5 — Về Vòng `Feedback → Retrain → Quality Gate`: *Phản hồi Đúng/Sai của người dùng cải thiện mô hình ra sao và làm sao tránh việc người dùng bấm nhầm hoặc hai user trùng mã giao dịch làm hỏng mô hình đang chạy?*
- **Trả lời gọn:** Nhóm bảo vệ ở cả 3 chặng:
  1. **Tại tầng HTTP/SQLite (`K3`):** Trước khi lưu phản hồi, API kiểm tra `model_version` đang active và đối chiếu SHA-256 `Transaction-Fingerprint` (`[timestamp, type, amount_vnd, category]`); nếu giao dịch vừa bị sửa nội dung thì trả `409 STALE_TRANSACTION`, không gắn nhãn cũ vào dữ liệu mới.
  2. **Tại tầng Adapter Retrain (`#18`):** Vì hai user khác nhau có thể trùng `transaction_id` công khai, `scripts/retrain.py` ánh xạ một-một sang khóa nội bộ `["user_id","transaction_id"]` trên bản sao dữ liệu pipeline và kiểm tra chặt 5 cột CSV hợp đồng. Các giao dịch `train` được xác nhận đúng là bất thường được loại khỏi nền huấn luyện `IsolationForest`; các cảnh báo báo nhầm (`false`) trên `validation` (khi đủ ngưỡng mẫu tối thiểu `>= 10` dòng) được dùng để nâng nhẹ ngưỡng cảnh báo giảm false positives.
  3. **Tại Cổng Chất lượng (`Quality Gate`):** Mô hình ứng viên mới (`v1.1.0`) phải đồng thời vượt qua smoke test, không làm MAE Validation xấu đi quá `2%` (`max_mae_regression_ratio = 1.02`) và giữ tỷ lệ cảnh báo trong `[1%, 10%]` mới được cập nhật atomic vào `active.json`; nếu trượt gate, hệ thống giữ nguyên `v1.0.0` và lưu `retrain_report.json` để kiểm toán.

### Câu 6 — Về Giới hạn và Hướng phát triển: *Tại sao MAE của Random Forest giảm tới 78,48% trên tập này, ra thực tế có giữ được mức đó không, và tại sao không dùng dự báo 7 ngày nhân 4 để làm mô phỏng tiết kiệm tháng ở F5?*
- **Trả lời gọn:**
  - Mức cải thiện `+78,48%` đạt được vì dữ liệu `synthetic` có chu kỳ hóa đơn đầu/cuối tháng rõ rệt (`days_to_month_end` đóng góp `56.79%` độ quan trọng đặc trưng của RF, trong khi `baseline_last_7d` luôn bị lệch pha ngay trước và sau tuần đóng tiền nhà). Ngoài đời thực, sao kê cá nhân có nhiều khoản chi đột xuất phi chu kỳ (y tế, hiếu hỉ, du lịch), nên sai số thực tế có thể khác đáng kể và cần đánh giá riêng — nhóm trình bày rõ đây là minh họa kỹ thuật đa user VND, không phải cam kết độ chính xác thương mại.
  - Nhóm **cấm nhân dự báo 7 ngày lên thành tháng** vì 1 tuần cụ thể (có hoặc không có kỳ đóng tiền thuê nhà) không đại diện tuyến tính cho cả tháng 30 ngày; việc nhân 4 sẽ khuếch đại sai số chu kỳ lên 4 lần. Do đó F3 chỉ báo đúng tầm ngắn hạn 7 ngày, còn F5 mô phỏng tiết kiệm dài hạn dựa trên giả định thu nhập/chi thiết yếu/chi tùy chọn tháng tường minh của người dùng.
