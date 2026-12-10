# Kịch bản trình bày Sổ Mây trong 10 phút

Trình diễn bản tích hợp `e025080` với dữ liệu synthetic cố định và tài khoản U001. Mở ứng dụng, slide, video dự phòng và tệp CSV mẫu trước khi bấm giờ. Dùng SQLite demo mới để CSV báo đúng 7 dòng.

## 00:00–02:00 · Khoa · Bài toán và kiến trúc

- **00:00–00:40** · Mở slide 1. Nêu bài toán theo dõi thu chi và lên kế hoạch tiết kiệm.
- **00:40–02:00** · Slide 2. Giải thích Streamlit nhận thao tác, gọi FastAPI, SQLite lưu dữ liệu theo tài khoản và model phục vụ dự báo/cảnh báo. Chuyển sang màn đăng nhập.

## 02:00–05:00 · Duy · F1–F5

- **02:00–02:45** · Slide 3 hoặc ứng dụng. Đăng nhập U001. Thêm một khoản thử 123.456 VND, lọc theo ngày để thấy mã và xóa khoản thử. Nhập CSV hợp đồng tháng 11, chỉ hàng thông báo 7 dòng.
- **02:45–03:15** · Slide 3 hoặc dashboard. Chọn 01–30/11/2026, đọc 8 triệu thu, 750 nghìn chi và 7,25 triệu chênh lệch. Nêu rõ đơn vị VND.
- **03:15–03:50** · Slide 4 hoặc màn dự báo. Chỉ ngày gốc 21/08 và tổng 709.187 VND cho 22–28/08.
- **03:50–04:25** · Slide 4 hoặc màn cảnh báo. Mở lý do, chọn **Đúng**, chỉ thông báo đã lưu SQLite.
- **04:25–05:00** · Slide 5 hoặc màn tiết kiệm. Lưu giả định 12/2/8/4/3 triệu VND, đọc 10, 8 và 7 tháng.

## 05:00–08:00 · Nhân · Dự báo và cảnh báo

- **05:00–06:10** · Slide 6. Giải thích cửa sổ bảy ngày, thời điểm gốc và điều kiện dùng baseline.
- **06:10–07:10** · Nêu cách model tạo cảnh báo và cách lưu phản hồi. Chỉ trình bày các con số đánh giá mà Nhân đã xác nhận ở #19 khi ghép bản nhóm.
- **07:10–08:00** · Nêu phương pháp đo API sau khi nạp model. p95 73,4 ms dự báo và 136,1 ms cảnh báo trên máy QA #26, mỗi API 20 yêu cầu.

## 08:00–10:00 · Cả nhóm · QA và giới hạn

- **08:00–09:00** · Slide 7. Nêu 42/42 ca, 39/39 ca quan trọng và ví dụ CSV rollback hoặc tách tài khoản.
- **09:00–10:00** · Nêu dữ liệu tổng hợp, 0 lượt thử tự nguyện, phạm vi đo và giới hạn của kết quả. Khoa chốt phần demo.

## Phương án dự phòng

Nếu app không sẵn sàng trong phần thao tác, phát [video F1–F5](demo/so-may-f1-f5.webm) và đọc chú thích theo khung 3 phút của Duy. Nếu không phát được video, chuyển lần lượt qua ảnh CSV, dashboard, dự báo, cảnh báo và tiết kiệm trong [chương báo cáo](chuong-ui-kiem-thu.md). Trên máy dự phòng, thử mở tệp WebM và bấm seek tới phần cuối trước khi bắt đầu.

## Ghi lượt diễn tập

Ghi ngày, SHA, máy, trình duyệt, thời lượng thực tế theo người, trạng thái F1–F5, khả năng phát video và vướng mắc sau khi cả nhóm diễn tập. Bản kịch bản phân bổ đủ 10 phút. Lượt quay giao diện có biên nhận riêng.
