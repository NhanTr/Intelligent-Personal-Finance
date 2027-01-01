# Đối chiếu màn hình Flutter với FastAPI

## Kết quả

Cả **42 đường dẫn** Flutter dùng đều có trong FastAPI. Sau khi gộp các giá trị ID, ứng dụng dùng **53 cặp phương thức và đường dẫn**. FastAPI có 58 cặp trên 47 đường dẫn. Không phát hiện màn hình gọi đường dẫn thiếu ở máy chủ.

**Để sau** trong Cảnh báo từng đổi trạng thái trên màn hình đến khi đóng phiên. Máy chủ không có thao tác lưu hẹn hoặc nhắc lại. Đã bỏ nút này. Hai lựa chọn **Đúng · cần xem xét** và **Sai · bình thường** vẫn lưu phản hồi. **Thiết lập sau** trong hướng dẫn tạo ví vẫn hoạt động và ghi lựa chọn qua `PUT /onboarding`.

## Thao tác đã tinh gọn

| Màn hình | Thao tác và điều kiện hiển thị |
|---|---|
| Đăng nhập | Chỉ hiện Google trên web cá nhân khi máy chủ bật tính năng. Trường hợp khác mở thẳng biểu mẫu phù hợp với tài khoản mẫu hoặc cá nhân. |
| Tổng quan | Giữ số dư, hạn mức, thêm giao dịch và số liệu trên thẻ. **Vì sao?** giải thích danh mục tăng chi. **Xem phân tích chi tiết** mở biểu đồ, nhóm dịch vụ và giao dịch gốc của hai kỳ. |
| Thu chi | **Danh mục & quy tắc** có một nơi quản lý. Giao dịch đã ghép chuyển nội bộ phải hủy liên kết trước khi đổi danh mục. Người chỉ theo dõi ngân hàng có thể chọn **Mở Ví** khi muốn ghi tiền mặt. |
| Ví | Nhập mã và chọn tài khoản dùng chung hướng dẫn từ lúc thiết lập đến khi quản lý kết nối. Chỉ hiện kiểm tra giao dịch khi kết nối sẵn sàng và không có yêu cầu đang chạy. Ngắt kết nối cần xác nhận. |
| Ví → Quản lý nâng cao | Tài khoản cá nhân có thể ghép chuyển nội bộ và xác nhận khoảng lịch sử. Cấu hình webhook cần kết nối đang hoạt động. Ẩn liên kết SePay và phần nâng cao trên tài khoản mẫu. |
| Phân tích → Cảnh báo | Phân biệt giao dịch bị đánh dấu có tính định kỳ với danh sách khoản lặp lại hằng tháng. Phản hồi cảnh báo và xác nhận khoản định kỳ lưu riêng. |
| Phân tích → Tiết kiệm | Giữ cả kịch bản tự nhập và đề xuất theo lịch sử. Mở **Cách tính** để xem căn cứ. |
| Cài đặt | Chỉ hiện liên kết Google cho phiên web cá nhân đủ điều kiện, có mật khẩu và chưa liên kết. Mở **Hệ thống đã học gì?** mới tải báo cáo. **Sao chép phản hồi cảnh báo** lấy đúng CSV của cảnh báo. |

Đổi giao diện, giảm hiệu ứng, đóng hộp thoại, xem biểu đồ đã tải và sao chép vào bộ nhớ tạm là thao tác trên thiết bị. Các thao tác này không yêu cầu API lưu trạng thái nghiệp vụ. Dữ liệu mô phỏng trong kiểm thử Flutter tách biệt với tài khoản mẫu đăng nhập qua máy chủ.

## Bảng đối chiếu API

Mỗi dòng liệt kê các phương thức theo đường dẫn. `{id}` đại diện cho định danh tài nguyên. Một số đường dẫn được nhiều màn hình dùng chung.

| Màn hình hoặc thao tác | Phương thức và đường dẫn |
|---|---|
| Cấu hình, khôi phục phiên | `GET /auth/config`, `GET /auth/session` |
| Đăng nhập web, ứng dụng và đăng xuất | `POST /auth/web/login`, `POST /auth/login`, `POST /auth/logout` |
| Đăng nhập Google, liên kết trong Cài đặt | `GET /auth/google/start`, `POST /auth/google/link` |
| Thiết lập ban đầu, tiếp tục hoặc bỏ qua | `GET PUT /onboarding` |
| Tổng quan, hạn mức, thay đổi chi tiêu | `GET /stats`, `GET /advice/today`, `GET /stats/spending-drivers` |
| Thu chi, tìm kiếm, lọc, thêm, xem, sửa, xóa | `GET POST /transactions`, `GET PATCH DELETE /transactions/{id}` |
| Gợi ý và phân loại giao dịch | `GET /categories`, `POST /classification/preview`, `GET /transactions/{id}/classification` |
| Tạo, sửa, lưu trữ, khôi phục hoặc xóa danh mục | `GET POST /custom-categories`, `PATCH DELETE /custom-categories/{id}` |
| Quản lý quy tắc cá nhân | `GET POST /category-rules`, `PATCH DELETE /category-rules/{id}` |
| Ví, tạo ví tiền mặt, xem số dư | `GET POST /wallets`, `GET /balances` |
| Xác nhận số dư và xem lịch sử | `PUT /wallets/{id}/opening-balance`, `GET /wallets/{id}/checkpoints` |
| SePay, xem trạng thái, lưu mã, ngắt kết nối | `GET PUT DELETE /integrations/sepay` |
| Làm mới, chọn tài khoản và kiểm tra giao dịch | `POST /integrations/sepay/refresh-accounts`, `POST /integrations/sepay/accounts`, `POST /integrations/sepay/sync` |
| Thiết lập webhook và đổi khóa | `POST /integrations/sepay/webhook-url`, `POST /integrations/sepay/rotate-secret` |
| Gợi ý, xác nhận và hủy ghép chuyển nội bộ | `GET /transfers/suggestions`, `POST /transfers`, `DELETE /transfers/{id}` |
| Xác nhận khoảng lịch sử đầy đủ | `PUT /tracking-window` |
| Cảnh báo và hai lựa chọn phản hồi | `GET /anomalies`, `POST /anomalies/{id}/feedback` |
| Khoản định kỳ, xác nhận hoặc loại bỏ | `GET /recurring`, `PUT /recurring/{id}` |
| Ngân sách, kịch bản và kế hoạch tiết kiệm | `GET PUT /budget`, `GET /advice/savings` |
| Báo cáo phản hồi cá nhân và sao chép CSV cảnh báo | `GET /learning`, `GET /feedback/export` |

Năm đường dẫn không được Flutter gọi trực tiếp gồm `GET /auth/google/callback` do Google chuyển hướng về, `POST /webhooks/sepay/{connection_id}` do SePay gửi đến, cùng `GET /auth/me`, `GET /classification/feedback/export` và `GET /health`.

## Phạm vi kiểm tra

Đối chiếu chuỗi đường dẫn và phương thức gọi trong [Flutter](../mobile/lib/src) với các khai báo route trong [FastAPI](../src/finance_api). Kiểm tra cả phương thức chọn theo điều kiện và URL mở bằng trình duyệt. Kết quả cho biết API nào tồn tại trong mã nguồn. Quyền theo tài khoản, dữ liệu trả về và dịch vụ bên ngoài cần kiểm tra riêng khi chạy.

Xem [bố cục, ảnh minh họa và cách kiểm tra nhanh](GLASS_UI.md).
