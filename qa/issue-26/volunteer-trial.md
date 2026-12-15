# Phiếu thử Sổ Mây · Issue #26

**Trạng thái hiện tại** · Chưa có lượt thử tự nguyện. Các ô trống dùng để ghi số liệu quan sát được.

Dùng cùng SHA `d21ecc44dd6df92ca0ff077d7118fc852b03b97d` và bộ dữ liệu demo `k1_synthetic_three_users` v1.0.0. Mỗi người thử trên một bản SQLite demo mới hoặc bản sao cách ly. Ghi mã P01–P05 và nhóm nội bộ/bên ngoài. Không thu tên, email hoặc dữ liệu tài chính cá nhân.

## Hướng dẫn người điều phối

Mời 3–5 người tự nguyện. Đưa mục tiêu từng luồng, quan sát lần thử đầu và chỉ hỗ trợ khi người thử yêu cầu. Ghi **Tự hoàn thành**, **Hoàn thành có hỗ trợ** hoặc **Chưa hoàn thành** cho từng luồng. Chỉ đếm trạng thái đầu là hoàn thành độc lập. Ghi thao tác bị kẹt, lý do và phản hồi sát lời người thử.

## Nhiệm vụ

1. **F1 · Đăng nhập và thu chi.** Dùng tài khoản demo U001, mật khẩu demo. Thêm khoản chi thử vào 01/12, xem lại bằng bộ lọc rồi xóa giao dịch thử. Nhập `contracts/samples/http_stats_duy.csv` và đọc số dòng đã nhận.
2. **F2 · Thống kê.** Xem kỳ 01–30/11/2026, đọc tổng thu, tổng chi, chênh lệch và một danh mục chi. Nếu F1 chưa nhập thành công, điều phối viên nạp dữ liệu trước lượt F2 và ghi rõ hành động.
3. **F3 · Dự báo.** Mở dự báo, tìm tổng chi dự kiến, đơn vị và khoảng bảy ngày. Cho biết đó là dự báo cho khoảng nào.
4. **F4 · Cảnh báo.** Mở một cảnh báo, tìm lý do và chọn Đúng hoặc Sai. Nhận biết thông báo xác nhận đã lưu.
5. **F5 · Tiết kiệm.** Dùng mục tiêu 12 triệu, đã có 2 triệu, thu 8 triệu, chi thiết yếu 4 triệu và chi tùy chọn 3 triệu. Lưu và đọc kết quả của cả ba kịch bản.

## Ghi nhận mỗi người

- Mã người thử và loại đối tượng: ___
- SHA, ngày giờ, máy, trình duyệt: ___
- Trạng thái F1 · F2 · F3 · F4 · F5: ___
- Số luồng tự hoàn thành trên 5: ___
- Điểm vướng, hỗ trợ đã cung cấp và phản hồi ẩn danh: ___
- Link ảnh hoặc biên bản được phép lưu: ___

Tổng hợp số người thực tế, số luồng tự hoàn thành từng người, vướng mắc lặp lại và lỗi cần retest trước khi chốt #26.
