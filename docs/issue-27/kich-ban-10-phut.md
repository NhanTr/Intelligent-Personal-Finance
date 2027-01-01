# Kịch bản trình bày Flutter trong 10 phút

> **Bản cũ, giữ để tra cứu.** Buổi bảo vệ dùng [kịch bản mới](../issue-29/kich-ban.md): giao diện, mô hình dự báo và tài khoản demo đã thay đổi, và ứng dụng không còn chức năng nhập CSV.

Trình diễn Flutter Web tích hợp tại `5749bc3` với tài khoản U001 và SQLite demo mới. Chuẩn bị [CSV tháng 11](../../contracts/samples/http_stats_duy.csv), slide và video trước khi bấm giờ.

## 00:00–02:00 · Khoa · Bài toán và kiến trúc

- **00:00–00:40** · Slide 1. Giới thiệu bài toán theo dõi thu chi và mục tiêu tiết kiệm.
- **00:40–02:00** · Slide 2. Flutter nhận thao tác, FastAPI kiểm tra phiên, SQLite lưu dữ liệu theo tài khoản và model phục vụ dự báo/cảnh báo.

## 02:00–05:00 · Duy · Thao tác F1–F5

- **02:00–02:45** · Đăng nhập U001. Tạo một khoản chi, xem lại rồi xóa. Nhập CSV và chỉ xác nhận 7 giao dịch.
- **02:45–03:15** · Vào **Tổng quan**. Chỉ thu 8 triệu, chi 750 nghìn, chênh lệch 7,25 triệu VND và biểu đồ cột.
- **03:15–03:50** · Vào **Dự báo**. Chỉ mốc 21/08 và tổng chi dự kiến 709.187 VND cho 22–28/08/2026.
- **03:50–04:25** · Vào **Cảnh báo**, đọc lý do rồi chọn **Đúng**. Chỉ trạng thái đã xác nhận.
- **04:25–05:00** · Vào **Tiết kiệm**, lưu năm giả định mẫu và đọc 10, 8, 7 tháng.

## 05:00–08:00 · Nhân · Dự báo và cảnh báo

- **05:00–06:10** · Slide 6. Giải thích cửa sổ bảy ngày và khi nào API trả dự báo cơ sở.
- **06:10–07:10** · Nêu cách xem cảnh báo và lưu phản hồi. Khi ghép bản nhóm, dùng kết quả chất lượng ML đã xác nhận ở #19.
- **07:10–08:00** · Trình bày cách đo API sau nạp model. Mỗi API có 20 lần đo trên một phiên.

## 08:00–10:00 · Cả nhóm · QA và giới hạn

Nêu năm luồng đã chạy qua Flutter Web, ví dụ từ chối CSV trùng và tách ngân sách giữa U001, U002. Chốt phạm vi dữ liệu mô phỏng và các bước xác nhận còn lại. Dùng [video Flutter F1–F5](demo/so-may-f1-f5.webm) khi không thể mở demo trực tiếp. Trước buổi trình bày, kiểm tra video và ghi thời lượng thực tế trên máy chính và máy dự phòng.
