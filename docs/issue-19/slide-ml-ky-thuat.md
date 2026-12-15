# Nội dung Slide Kỹ thuật ML và Lời dẫn Trình bày 3 Phút (`05:00–08:00`) — `N4-01` (#19)

> **Cập nhật 15/12/2026:** khi trình bày 60 mẫu, ghi rõ hai lượt do AI theo ủy quyền Khoa: 58 hợp lý + 2 thiếu ngữ cảnh mỗi lượt. Không trình bày như hai người độc lập, không gọi tỷ lệ này là accuracy/precision. Test đã đánh giá một lần (`unlock_count=1`); RF MAE 317,216 VND, cải thiện 86.40%; nguồn [final-test](../integration-review-20261215/final-test/README.md).

> **Hướng dẫn ghép vào bộ Slide nhóm (`docs/issue-27/so-may-demo.pptx` & `kich-ban-10-phut.md`):**
> Phần trình bày của **Nhân (`@NhanTr`)** kéo dài **3 phút (`05:00–08:00`)**, nối tiếp ngay sau phần Demo trực tiếp `F1–F5` trên Flutter Web của Duy (`02:00–05:00`) và mở đường cho phần tổng kết QA & giới hạn của cả nhóm (`08:00–10:00`). Gồm **3 slide kỹ thuật gọn, trực quan (Slide 6, Slide 7, Slide 8)**.

---

## Slide 6 (`05:00–06:10` · 70 giây) — Dự báo Chi tiêu 7 Ngày (F3): Nhân quả & Chống Rò rỉ

### Nội dung hiển thị trên Slide (Bullet ngắn + Biểu đồ)
- **Bài toán & Ranh giới an toàn:**
  - Dự báo tổng chi **7 ngày tiếp theo (VND)** khi có **`>= 28` ngày** lịch sử xác nhận (`< 28` ngày trả `insufficient_data`; mất model tự chuyển `fallback_baseline`).
  - **Không quy đổi 7 ngày thành dự báo tháng**; tách chuyển khoản nội bộ (`116 / 4,182` giao dịch) và chỉ điền `0 VND` trong cửa sổ theo dõi.
- **Chia tập thời gian `60/20/20` (`seed = 42`) & Purge biên 7 ngày:**
  - `Train (01/01–29/06)` → `Validation (30/06–28/08)` → `Test (29/08–27/10 · đã đánh giá 1 lần, audit lưu Git)`.
  - `16` đặc trưng nhân quả (`date <= origin_date`); trọng số cao nhất: `days_to_month_end` (`56.8%`), `daily_std_28d` (`13.7%`).
- **Kết quả Validation (`synthetic`, `n = 64` mẫu = `8` hồ sơ × `8` cửa sổ, không dùng MAPE):**
  - `baseline_last_7d`: `MAE = 2,325,125 VND` (`RMSE = 3,281,353 VND`)
  - `linear_regression`: `MAE = 1,009,690 VND` (`+56.57%`)
  - **`random_forest` (`v1.0.0`)**: **`MAE = 500,308 VND`** (`RMSE = 1,024,847 VND`, **`+78.48%`**, vượt ở cả `8/8` hồ sơ & `3/3` fold Rolling CV).
  - *Khớp màn hình Demo `U001`:* Ngày gốc `21/08/2026` → dự báo `22–28/08/2026` = **`709.187 VND`**.
- **Test cuối synthetic (`n=64`, 8 hồ sơ):** baseline MAE `2,332,547 VND`; LR `761,424 VND`; RF **`317,216 VND`**, RMSE **`428,210 VND`**, giảm MAE **`86.40%`**. Model/ngưỡng đã khóa trước test; không tối ưu lại từ kết quả này.
- **Hình chèn vào Slide 6:** `artifacts/synthetic/figures/forecast_val_comparison.png`

### Lời dẫn trình bày (Speaker Notes — 70 giây)
> "Tiếp nối con số dự báo **709.187 đồng** cho tuần 22–28/08 mà Duy vừa mở trên tài khoản U001, mình xin giải thích cơ chế học máy phía sau F3. Hệ thống chỉ dự báo tổng chi **7 ngày tới bằng VND** khi người dùng có đủ tối thiểu **28 ngày lịch sử**, tuyệt đối không nhân quy đổi thành dự báo tháng; nếu chưa đủ 28 ngày API trả trạng thái thiếu lịch sử, còn nếu thiếu tệp mô hình hệ thống tự động hạ về baseline tổng chi 7 ngày gần nhất để không bao giờ sập luồng người dùng.
>
> Dữ liệu mô phỏng 9 hồ sơ với 4.182 giao dịch được tách riêng chuyển khoản nội bộ, cắt theo thời gian 60/20/20 và **purge hoàn toàn các cửa sổ 7 ngày vắt qua ranh giới tập** để chống rò rỉ tương lai. Trên 64 cửa sổ Validation, nhờ nắm bắt tương tác giữa số ngày còn lại tới cuối tháng và biến động chi tiêu 28 ngày, Random Forest giảm MAE từ **2,33 triệu xuống còn 500 nghìn đồng** — cải thiện **78,48%** trên dữ liệu mô phỏng có tính chu kỳ. Lưu ý đây là kết quả trên tập Validation mô phỏng, tập Test đã đánh giá đúng một lần sau khi khóa cấu hình: MAE RF 317.216 đồng, cải thiện 86,40% so baseline trên 64 cửa sổ synthetic."

---

## Slide 7 (`06:10–07:10` · 60 giây) — Cảnh báo Bất thường (F4) & Vòng Phản hồi Có Cổng Kiểm định

### Nội dung hiển thị trên Slide (Bullet ngắn + Sơ đồ luồng + Biểu đồ)
- **`IsolationForest` nhân quả (`timestamp < current_tx`):**
  - Ngưỡng khóa từ phân vị `0.95` Validation (`threshold = 0.076514`) → cảnh báo **`40 / 782` giao dịch (`5.12%`)** kèm lý do tiếng Việt.
  - Benchmark chèn bất thường mô phỏng tách riêng (`n = 461`, `48` mẫu chèn): `Precision = 0.652`, `Recall = 0.938`, `F1 = 0.769`.
  - **Ranh giới nghiệp vụ:** Điểm bất thường **không phải xác suất gian lận**; không tự xóa/chặn giao dịch (tránh cảnh báo nhầm các hóa đơn định kỳ giá trị lớn như tiền nhà/điện nước).
- **Vòng cải thiện an toàn (`Feedback → Retrain → Quality Gate`, `#18`):**
  - UI xác nhận **Đúng/Sai** có `Transaction-Fingerprint` chống dữ liệu cũ → xuất CSV 5 trường → adapter ánh xạ 1–1 `[user_id, transaction_id]` chống đụng mã đa user → huấn luyện ứng viên mới (`v1.1.0`).
  - **Cổng chất lượng (`Quality Gate`):** Chỉ cập nhật `active.json` khi đồng thời đạt `MAE`, tỷ lệ cảnh báo `[1%, 10%]` và smoke test; giữ nguyên bản `v1.0.0` để rollback nếu ứng viên suy giảm.
- **Hình chèn vào Slide 7:** `artifacts/synthetic/figures/anomaly_score_distribution.png`

- **Test F4 (nguồn riêng):** `44/779 = 5.65%` cảnh báo tại cùng ngưỡng `0.076514`; không có nhãn gian lận độc lập để báo precision/recall trên test thường.

### Lời dẫn trình bày (Speaker Notes — 60 giây)
> "Ở chức năng F4, nhóm dùng Isolation Forest chấm điểm từng khoản chi chỉ dựa trên lịch sử trước thời điểm giao dịch đó. Với ngưỡng khóa từ Validation, tỷ lệ cảnh báo giữ ở mức **5,12%** — vừa đủ để người dùng kiểm tra mà không gây nhiễu, đồng thời bắt được **93,8%** các mẫu bất thường chèn trong tập benchmark riêng.
>
> Phân tích lỗi cho thấy các hóa đơn định kỳ giá trị lớn như tiền thuê nhà rất dễ có điểm lệch cao so với trung vị ăn uống hằng ngày. Vì vậy, chúng mình khẳng định rõ điểm bất thường **không phải xác suất gian lận** và không tự chặn giao dịch, mà đưa quyền xác nhận Đúng/Sai kèm lý do tiếng Việt cho người dùng. Phản hồi này được đối chiếu fingerprint, xuất thành CSV 5 cột, ánh xạ khóa đa người dùng và đưa qua cổng kiểm định chất lượng: ứng viên mới chỉ được kích hoạt lên `v1.1.0` nếu không làm suy giảm MAE và giữ tỷ lệ cảnh báo trong ngưỡng an toàn, ngược lại hệ thống giữ nguyên `v1.0.0`."

---

## Slide 8 (`07:10–08:00` · 50 giây) — Hiệu năng Đáp ứng SLA & Giới hạn Trung thực

### Nội dung hiển thị trên Slide (Bảng số đo thực tế + 3 giới hạn cốt lõi)
- **Độ trễ suy luận sau khi nạp model lúc khởi động (`Mục tiêu SLA <= 3,000 ms`):**
  - **Tầng Python ML (`25` lượt đo, Apple Silicon `arm64`, Python `3.12.11`):** `Mean = 71.0 ms` · **`P95 = 75.6 ms`** · `Max = 103.5 ms`.
  - **Tầng HTTP API tích hợp (`20` lượt đo/endpoint trên phiên `U001`):**
    - `GET /forecast`: `Median = 72.7 ms` · **`P95 = 78.6 ms`** · `Max = 82.3 ms`.
    - `GET /anomalies`: `Median = 134.8 ms` · **`P95 = 147.4 ms`** · `Max = 196.9 ms`.
  - → Nhanh hơn ngưỡng `3 giây` hơn **20 lần**.
- **Lượt Windows bổ sung 15/12 (25 lần, Py3.12.10):** mean `210.35 ms`, P95 `264.14 ms`, max `267.96 ms`; số macOS/HTTP phía trên thuộc lượt lịch sử khác.
- **Giới hạn ghi nhận trung thực:**
  1. Số liệu hiện tại đo trên dữ liệu **mô phỏng (`synthetic`)** phục vụ kiểm chứng kỹ thuật đa user VND, không thay thế kiểm chứng trên sao kê thực tế bên ngoài.
  2. Hồ sơ mới `< 28` ngày chưa dự báo ML; các cú sốc chi tiêu đột xuất phi chu kỳ vẫn tạo sai số lớn hơn hồ sơ chi đều.
  3. Huấn luyện lại chạy theo lô có kiểm định ngoại tuyến, không tự train trực tuyến trên mỗi request.

### Lời dẫn trình bày (Speaker Notes — 50 giây)
> "Cuối cùng về hiệu năng vận hành: nhờ nạp bundle `v1.0.0` một lần duy nhất khi khởi động FastAPI, cả 25 lượt đo trực tiếp ở tầng Python ML lẫn 40 lượt đo HTTP thực tế từ phiên U001 đều đạt độ trễ P95 dưới **150 mili-giây** — tức nhanh hơn ngưỡng yêu cầu 3 giây hơn 20 lần.
>
> Nhóm cũng nêu rõ ba giới hạn trung thực: thứ nhất, bộ dữ liệu hiện tại là dữ liệu mô phỏng học thuật nên mức cải thiện cao không được đồng nhất với hiệu quả ngoài đời thực; thứ hai, người dùng mới dưới 28 ngày cần tích lũy đủ lịch sử trước khi mở dự báo; và thứ ba, việc huấn luyện lại luôn đi qua quy trình kiểm định theo lô chứ không tự thay mô hình trực tuyến. Tiếp theo xin mời nhóm tổng kết phần kiểm thử tích hợp F1–F5."
