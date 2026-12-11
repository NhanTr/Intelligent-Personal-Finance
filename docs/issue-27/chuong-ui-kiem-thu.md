# Giao diện và kiểm thử Sổ Mây trên Flutter

Sổ Mây hỗ trợ ghi thu chi, theo dõi chênh lệch theo kỳ, xem dự báo chi, phản hồi cảnh báo và so sánh thời gian tiết kiệm. Flutter gọi FastAPI với Bearer token của tài khoản đang đăng nhập. FastAPI lấy giao dịch, giả định và phản hồi từ SQLite, đồng thời phục vụ dự báo và cảnh báo từ model v1.0.0. Bản web dùng giao diện và API cùng origin. Ảnh và số liệu dưới đây lấy từ Flutter Web tại commit `654e2a5b2dbd824cbc93b540b9196d9b8a9a7b53`. Dữ liệu demo tổng hợp có 1.191 giao dịch trước khi nhập CSV.

## F1 · Đăng nhập, thu chi và CSV

Lượt kiểm thử đăng nhập U001, thử mật khẩu sai, thêm giao dịch 123.456 VND, sửa ghi chú rồi xóa. Khi mở bộ chọn ngày giờ rồi xác nhận lại cùng phút, giao dịch vẫn giữ giây, sáu chữ số phần lẻ và múi giờ qua API và SQLite. Biểu mẫu từ chối giá trị chỉ có ngày. Chọn **Nhập CSV**, tải tệp mẫu tháng 11 và thấy xác nhận **7 giao dịch**. Lần nhập lại nhận HTTP 422 và báo trùng từng dòng. [Ảnh CSV](demo/f1-csv.png)

## F2 · Tổng quan và biểu đồ cột

Màn **Tổng quan** hiển thị khoản thu **8.000.000 VND**, chi **750.000 VND** và chênh lệch **7.250.000 VND** sau khi nhập tệp tháng 11. Kỳ mặc định chụp trong demo là 14/10–13/11/2026, chứa đủ bảy dòng nhập. Người trình bày có thể chọn kỳ 01–30/11 để xem đủ tháng. Chuyển nội bộ xuất hiện trong sổ và được loại khi cộng thu chi. Flutter hiển thị biểu đồ cột so sánh thu/chi theo tuần hoặc tháng. [Ảnh tổng quan](demo/f2-dashboard.png)

## F3 · Dự báo bảy ngày

Flutter lấy ngày gốc 21/08/2026 từ phiên demo U001. Model trả tổng chi dự kiến **709.187 VND** cho 22–28/08/2026. Giao diện đọc số ngày lịch sử và trạng thái dự báo cơ sở hoặc thiếu lịch sử từ API. [Ảnh dự báo](demo/f3-forecast.png)

## F4 · Cảnh báo và phản hồi

Màn **Cảnh báo** hiển thị điểm, ngưỡng và lý do theo giao dịch. Khi chọn **Đúng**, Flutter đối chiếu snapshot trước khi gửi phản hồi. API xác nhận HTTP 200 và SQLite có bản ghi phản hồi trên model v1.0.0. Khi dữ liệu thay đổi, Flutter yêu cầu tải lại để xác nhận lần nữa. [Ảnh phản hồi](demo/f4-feedback.png)

## F5 · Tiết kiệm

Mục tiêu 12 triệu VND, đã có 2 triệu, thu 8 triệu, chi thiết yếu 4 triệu và chi tùy chọn 3 triệu cho ba kịch bản **10, 8 và 7 tháng**. Chi tùy chọn sau giảm làm tròn lên tới VND nguyên, số tháng làm tròn lên tới tháng. Flutter hiển thị kết quả từ giả định đã được máy chủ lưu. Sau khi đổi sang U002, giao diện báo tài khoản này chưa có giả định tiết kiệm. [Ảnh tiết kiệm](demo/f5-savings.png)

## Kết quả kiểm thử và giới hạn

Chromium 145 chạy xuyên suốt **5/5 luồng F1–F5** trên Flutter Web với SQLite cách ly. Lượt chạy xác nhận từ chối mật khẩu sai, báo trùng CSV, tách giả định theo tài khoản và thu hồi token đăng xuất. Có thêm [ảnh Flutter ở chiều rộng 390 px](demo/flutter-390.png). Kiểm thử Android thiết bị thật và dữ liệu đánh giá ML cuối cần lượt xác nhận riêng.

Đo 20 yêu cầu HTTP liên tiếp sau nạp model cho mỗi API, trên cùng phiên U001 của bản tích hợp. P95 dự báo **72,1 ms**, cảnh báo **148,4 ms**. Lượt chậm nhất tương ứng **73,7 ms** và **185,9 ms**. Cả 40 lượt đều dưới 3 giây. Số liệu đo thời gian đáp ứng của backend trên máy chạy smoke, và không bao gồm thời gian Flutter render. [Biên nhận Flutter](demo/qa-flutter.json) · [Mẫu đo gốc](demo/latency.json)
