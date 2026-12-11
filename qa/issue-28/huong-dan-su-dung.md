# Sổ Mây · Hướng dẫn Flutter cho người dùng

Chạy bản tích hợp theo [hướng dẫn Flutter](https://github.com/NhanTr/Intelligent-Personal-Finance/blob/5749bc37eaf4b35984e9c3384ffa95cfd8474cef/mobile/README.md). Chọn **U001**, mật khẩu demo `demo`. Trên máy tính dùng thanh bên trái. Ở màn hẹp dùng thanh điều hướng dưới.

## Thu chi

Bấm **Thêm giao dịch**. Chọn loại và danh mục, nhập dấu thời gian ISO-8601 kèm múi giờ và số tiền VND nguyên. Bấm **Lưu**. Dùng lọc theo loại, danh mục hoặc khoảng ngày. Mở menu giao dịch để sửa hoặc xóa. Dùng **Nhập CSV** và [tệp mẫu UTF-8](../../contracts/samples/http_stats_duy.csv). Bản SQLite demo mới báo 7 dòng đã nhập.

## Tổng quan

Chọn kỳ tháng 11/2026 sau khi nhập mẫu. Số liệu demo là 8.000.000 VND thu, 750.000 VND chi và 7.250.000 VND chênh lệch. Dùng lựa chọn theo tuần hoặc tháng để xem biểu đồ cột.

## Dự báo

Vào **Dự báo**. Đọc ngày gốc và khoảng bảy ngày trước khi đọc tổng chi dự kiến. U001 có ngày gốc 21/08/2026 trên manifest demo.

## Cảnh báo

Chọn giao dịch được đánh dấu, đọc lý do và bấm **Đúng** hoặc **Sai**. Kiểm tra trạng thái đã xác nhận sau khi máy chủ lưu. Nếu cảnh báo thay đổi, dùng **Tải lại cảnh báo** trước khi xác nhận lại. Dùng **Sao chép CSV phản hồi** để lấy nội dung CSV đã lưu.

## Tiết kiệm

Điền mục tiêu, số đã tiết kiệm, thu nhập, chi thiết yếu và chi tùy chọn. Bấm **Lưu và so sánh kịch bản**. Ví dụ 12/2/8/4/3 triệu VND cho 10, 8 và 7 tháng.

Dùng **Đổi tài khoản** để kết thúc phiên. Khi kết nối bị gián đoạn, kiểm tra trạng thái giao dịch đã lưu trước khi gửi lại.
