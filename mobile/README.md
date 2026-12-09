# Sổ Mây · Flutter

Bản chuyển từ mockup UI/UX và bàn giao [D1, issue #11](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/11). Màn Tiết kiệm dùng quy tắc của [D2, issue #13](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/13). Dữ liệu giao dịch và phản hồi lưu trong bộ nhớ của phiên chạy demo. Các màn đọc dữ liệu mẫu đóng gói cùng app.

## Mở bản Flutter khi review

Dùng Flutter 3.47 trở lên và Dart 3.13 trở lên để chạy với bộ phụ thuộc trong `pubspec.lock`. Với Android, thiết lập Android SDK và JDK 17. Với bản web, dùng Chrome.

```sh
cd mobile
flutter pub get
flutter run -d chrome
```

Trên Android, thay lệnh cuối bằng `flutter run -d <mã-thiết-bị>`. App có cấu hình cho Android và web. Lệnh kiểm tra khi review là `flutter analyze` và `flutter test`.

Đăng nhập **U001** với mật khẩu **demo** để xem đủ mẫu. **U002** dùng kịch bản dự báo thiếu lịch sử theo mặc định. **U003** là tài khoản trống ban đầu. Trên màn nhỏ, chuyển luồng bằng thanh điều hướng dưới. Trên màn rộng, chọn ở thanh bên trái.

## Các luồng đối chiếu với D1

- **F1 · Đăng nhập và Thu chi** — thử mật khẩu sai, thêm/sửa/xóa, rồi lọc theo loại, danh mục và khoảng ngày. Với U003, nhập ba tệp trong [sample_csv](sample_csv/). Mẫu hợp lệ nhập 7 dòng. Mẫu lỗi và mẫu trùng báo dòng cần sửa và nhập 0 dòng. Thao tác thêm, sửa, xóa và CSV áp dụng cho tài khoản đang mở.
- **F2 · Dashboard** — với CSV hợp lệ trên U003, chọn tháng 11/2026. Tổng thu là 8.000.000 VND, chi là 750.000 VND và chênh lệch là 7.250.000 VND. Chuyển nội bộ xuất hiện ở Thu chi và được loại khi cộng thu chi. Biểu đồ cột nhóm **Thu/Chi** so sánh tuần hoặc tháng trước trọn kỳ với kỳ này đến ngày kết thúc đã chọn. Chạm hoặc rê chuột lên cột để đọc số tiền. Thử thêm biểu đồ chi theo tuần, tỷ trọng danh mục và kỳ trống.
- **F3 · Dự báo** — ở U001, kết quả mô hình mẫu là 845.000 VND cho 7 ngày, từ 16 đến 22/09/2026. Kịch bản dự báo cơ sở tính từ sổ demo của tài khoản đang mở, chốt đến hết 15/09/2026. Với U001, tổng chi từ 09 đến 15/09 là 1.100.000 VND. Dự báo cơ sở yêu cầu đủ 28 ngày lịch sử.
- **F4 · Cảnh báo** — chỉ hiện những mục được đánh dấu trong mẫu. Chọn cảnh báo để xem điểm, ngưỡng và lý do rồi thử **Đúng**, **Sai** hoặc **Để sau**. Thử kịch bản rỗng và kịch bản mô hình chưa sẵn sàng.
- **F5 · Tiết kiệm** — bộ mẫu cho **10, 8 và 7 tháng** ở ba mức 0%, 10% và 20%. Sau giảm, chi tùy chọn được làm tròn lên đến đồng nguyên. Phần tiền còn thiếu chia cho tiết kiệm mỗi tháng rồi làm tròn lên đến tháng. Thử cả trường hợp đã đủ mục tiêu và trường hợp tiết kiệm mỗi tháng bằng 0 hoặc âm.

Mở **Kiểm thử bản demo** trong menu tài khoản để thử lỗi kết nối và nút **Thử lại**. Khi nhập CSV, dùng UTF-8 và định dạng ngày `YYYY-MM-DD`. Tệp mẫu theo định dạng của wireframe D1.

Mã kiểm thử nằm trong `test/`.
