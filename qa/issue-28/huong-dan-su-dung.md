# Sổ Mây · Hướng dẫn Flutter cho người dùng

Cài và chạy bản tích hợp theo [hướng dẫn Flutter](../../mobile/README.md). Mở Sổ Mây, chọn **U001** và nhập mật khẩu demo **demo**. Điều hướng bằng thanh bên trái trên máy tính hoặc thanh dưới cùng trên màn hình hẹp.

## Thu chi

Bấm **Thêm giao dịch**. Ngày và giờ được điền sẵn theo lúc này; gõ lại (ví dụ `14/11/2026` và `12:34`) hoặc bấm biểu tượng lịch, đồng hồ để đổi. Chọn loại và danh mục. Nhập số tiền VND nguyên dương và bấm **Lưu**. Bạn có thể kết hợp lọc theo loại, danh mục và khoảng ngày. Mở menu của từng giao dịch để sửa hoặc xóa.

Bấm **Nhập CSV** và chọn [tệp mẫu UTF-8](../../contracts/samples/http_stats_duy.csv). Bản SQLite mới sẽ nhận 7 giao dịch. Nếu có dòng sai hoặc trùng, hộp thoại chỉ ra các dòng cần sửa và cả tệp được từ chối. Nếu tệp có cột người dùng, các dòng hợp lệ vẫn thuộc tài khoản đang mở.

## Tổng quan

Chọn kỳ tháng 11/2026 sau khi nhập mẫu. Số liệu demo là **8.000.000 VND thu**, **750.000 VND chi** và **7.250.000 VND chênh lệch**. Giao dịch chuyển nội bộ được loại khỏi tổng thu và tổng chi. Dùng lựa chọn theo tuần hoặc tháng để xem biểu đồ cột.

## Dự báo

Vào **Dự báo** và xem mốc dữ liệu cùng khoảng bảy ngày. Với U001, dữ liệu mẫu dùng mốc 21/08/2026, dự báo **709.187 VND** cho 22–28/08/2026. Khi lịch sử dưới 28 ngày, ứng dụng hiển thị số ngày đã có và số ngày cần thiết. Nếu máy chủ dùng phương án dự phòng, màn hình ghi **Dự báo cơ sở**.

## Cảnh báo

Chọn giao dịch được đánh dấu, đọc lý do rồi bấm **Đúng · cần xem xét** hoặc **Sai · bình thường**. Kiểm tra trạng thái sau khi máy chủ xác nhận. Nếu giao dịch đã thay đổi, bấm **Tải lại cảnh báo** và đọc lại trước khi gửi phản hồi. Vào **Cài đặt**, mục **Hệ thống đã học gì từ bạn**, để xem mức đúng theo thời gian và sao chép CSV phản hồi.

## Tiết kiệm

Khi đã có ba tháng ghi trọn vẹn, mục **Theo lịch sử** đưa ba phương án tính từ chi tiêu thật và đề xuất một. Nhập mục tiêu để xem số tháng, rồi bấm **Áp dụng** để đặt ngân sách tháng.

Muốn tự thử số liệu, chọn **Tự nhập**, điền mục tiêu, số đã tiết kiệm, thu nhập, chi thiết yếu và chi tùy chọn. Bấm **Lưu và so sánh kịch bản**. Bộ mẫu 12/2/8/4/3 triệu VND cho kết quả **10 tháng** khi giữ nguyên chi, **8 tháng** khi giảm chi tùy chọn 10% và **7 tháng** khi giảm 20%.

Dùng **Đổi tài khoản** để kết thúc phiên. Nếu mất kết nối lúc lưu, kiểm tra lại trạng thái tại máy chủ sau khi kết nối phục hồi. [Video minh họa F1–F5](../../docs/issue-27/demo/so-may-f1-f5.webm)
