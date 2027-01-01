# Thu chi: bộ lọc và danh mục cá nhân

## Trải nghiệm

Màn hình Thu chi mặc định tháng hiện tại theo UTC+7. Chọn thời gian hoặc dùng mũi tên để đổi tháng; tìm kiếm ghi chú, nội dung ngân hàng và mã giao dịch bằng tiếng Việt có/không dấu. Bộ lọc hỗ trợ Thu/Chi/Chuyển nội bộ, ví, nguồn, trạng thái phân loại, khoảng tiền và nhiều danh mục. Các nhóm điều kiện kết hợp AND, các danh mục kết hợp OR. Chọn nhóm chuẩn bao gồm danh mục cá nhân nằm trong nhóm đó.

Danh sách được chia trang 30 giao dịch; tổng thu/chi/chênh lệch tính trên toàn bộ kết quả, không cộng chuyển nội bộ. Các số tổng trả về dạng chuỗi số nguyên để không mất độ chính xác. Bộ lọc giữ khi đổi màn hình trong phiên; reload mở lại đúng trang nhưng bộ lọc trở về mặc định. Đóng bảng lọc không áp dụng bản nháp.

Bấm nhãn danh mục trên dòng giao dịch để đổi nhanh. Nhãn máy tự gán có nền xanh lá rất nhạt, nhãn bạn chọn giữ nền thường, nhãn cần phân loại có nền vàng. Danh mục cá nhân có tên, chiều Thu/Chi, nhóm chuẩn cố định, icon và màu. Có thể đổi tên/icon/màu, lưu trữ, khôi phục hoặc xóa. Danh mục lưu trữ giữ nguyên lịch sử, vẫn lọc được, không nhận giao dịch mới. Xóa là vĩnh viễn: giao dịch được giữ lại và trở về nhóm chuẩn (khoản máy tự gán mà nhóm là Khác thì quay lại **Cần phân loại**), quy tắc trỏ vào danh mục bị xóa theo, hộp xác nhận ghi rõ số lượng; 12 nhóm chuẩn không xóa được. Nhóm chuẩn có icon riêng (trừ Khác); danh mục cá nhân chưa chọn icon thì lấy icon theo tên, không khớp thì dùng icon mặc định. Cảnh báo và tổng quan vẫn dùng 12 nhóm chuẩn.

Sau khi phân loại giao dịch ngân hàng, thông báo **Ghi nhớ** cho phép tạo quy tắc. Người dùng phải nhập từ khóa, xác nhận chiều giao dịch và lưu; không tự tạo quy tắc từ một lần sửa. Với giao dịch ngân hàng, bảng chọn có thêm **Chuyển nội bộ**; lựa chọn này được nhớ theo người nhận, không cần quy tắc. Quy tắc áp dụng cho giao dịch mới và giao dịch đang **Cần phân loại**; giao dịch đã có danh mục không bị viết lại. Mâu thuẫn giữa các danh mục đưa về **Cần phân loại**. Quy tắc trỏ vào danh mục lưu trữ không áp dụng. Phân loại thủ công được giữ khi đồng bộ lại; sửa ghi chú không tự xác nhận phân loại.

Quản lý ở **Thu chi → Danh mục & quy tắc**; mục quản lý nâng cao trong Ví mở cùng giao diện. Thông tin gốc từ ngân hàng không được sửa/xóa; giao dịch chuyển nội bộ đã ghép phải hủy liên kết trước khi đổi phân loại.

## Tham khảo

Nguồn: [Quản lý chi tiêu MoMo](https://www.momo.vn/tai-chinh/quan-ly-chi-tieu), đọc ngày 18/12/2026. Tài liệu/ảnh chính thức xác nhận chọn tháng, nhóm ngày, nhãn danh mục có thể bấm, bảng chọn có tìm kiếm và tạo mới. MoMo mô tả phân loại AI dựa trên nội dung và phân loại trước đó. Sổ Mây dùng quy tắc từ khóa có giải thích; không tuyên bố đạt năng lực hoặc độ chính xác AI của MoMo. Các tiêu chí bộ lọc là thiết kế cho Sổ Mây; chưa xác minh trực tiếp toàn bộ bộ lọc trong ứng dụng MoMo hiện tại.

## API và migration

Contract **0.6.0**, SQLite **v4**. Migration tạo bảng danh mục cá nhân, liên kết danh mục/giao dịch và cột quy tắc; giữ nguyên các hàng giao dịch, chủ tài khoản, ví và dữ liệu mã hóa. Runner tự tạo backup trước migration; không chạy phiên bản cũ trên DB v4.

- `GET/POST /custom-categories`, `PATCH/DELETE /custom-categories/{category_id}`: danh mục theo chủ tài khoản, sửa tên/icon/màu/archived; không sửa nhóm/chiều sau khi tạo.
- Giao dịch có `custom_category_id`, tên/icon/màu tùy chọn. Gửi `custom_category_id: null` xóa gán danh mục riêng. Gửi mã nhóm chuẩn mà không gửi ID riêng chọn lại nhóm chuẩn. ID cá nhân phải thuộc người dùng và đúng chiều Thu/Chi.
- `GET /transactions` thêm `q`, `wallet_id`, `source`, `kind`, lặp `category_codes`, lặp `custom_category_ids`, `review_state`, `min_amount`, `max_amount`; giữ tham số cũ. `summary` gồm `income_vnd`, `expense_vnd`, `net_vnd` dạng chuỗi số nguyên.
- `PATCH /category-rules/{rule_id}` nhận cùng cấu trúc POST; thêm `custom_category_id` tùy chọn. Danh mục riêng yêu cầu chiều giao dịch cụ thể.
- Cookie mutations yêu cầu CSRF. Không chấp nhận user ID từ client; tài khoản khác không đọc hoặc gán danh mục của nhau.

## Test thủ công

1. Mở Thu chi, tìm `ca phe`, chọn ví MB, giới hạn tiền, kiểm tra tổng và Xem thêm.
2. Bấm danh mục của giao dịch → Tạo danh mục → chọn nhóm Ăn uống → lưu.
3. Với giao dịch ngân hàng, bấm Ghi nhớ → nhập từ khóa đủ cụ thể → lưu quy tắc; khoản đang chờ được phân loại theo, khoản đã có danh mục không đổi.
4. Mở Danh mục & quy tắc → đổi tên/lưu trữ → kiểm tra lịch sử và bộ lọc vẫn hiển thị danh mục đó.
5. Kiểm tra màn hình nhỏ, phóng chữ 200%, đóng bảng lọc không lưu, mất mạng khi ghi, và reload sau khi lưu.

Provider mô phỏng được dùng trong kiểm thử tự động. Live preview dùng bản sao riêng của database MB và khóa gốc; không seed/reset hoặc tạo giao dịch mẫu trong database cá nhân.
