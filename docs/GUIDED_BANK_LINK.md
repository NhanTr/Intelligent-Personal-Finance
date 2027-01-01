# Sổ Mây — liên kết ngân hàng có hướng dẫn

## Trải nghiệm

Sau khi đăng nhập, người mới chọn **Liên kết ngân hàng**, **Dùng ví tiền mặt** hoặc **Thiết lập sau**. Người đang sử dụng mở **Ví → Liên kết ngân hàng / Quản lý kết nối**. Liên kết ngân hàng vào tài khoản có tiền mặt giữ ví cũ và chuyển sang theo dõi cả hai.

Luồng ngân hàng dùng chung cho onboarding và quản lý ví:

1. Chuẩn bị: chọn hướng dẫn MB hoặc ngân hàng khác, mở SePay trong tab mới để liên kết tài khoản chính. OTP và xác thực ngân hàng diễn ra trên SePay.
2. Kết nối: lấy API token ở chế độ thật của SePay, dán vào ô che nội dung. Máy chủ kiểm tra trước khi lưu; token không lưu trong browser storage và được xóa khỏi ô sau khi lưu/rời bước.
3. Tài khoản: chọn tài khoản cần theo dõi; làm mới danh sách bằng token đã lưu. Tài khoản đã theo dõi không bị bỏ chọn ngầm. Tài khoản có metadata ngừng hoạt động hoặc chỉ nhận VA không được thêm vào luồng theo dõi đầy đủ thu–chi.
4. Số dư: nhập số nguyên VND, chấp nhận dấu chấm phân nhóm (ví dụ `1.000.000`). Xác nhận mốc giờ Việt Nam bằng date/time picker. Không tự điền số dư 0; không cộng lại giao dịch trước hoặc đúng mốc.
5. Kiểm tra: yêu cầu sync và theo dõi `request_id/completed`, trạng thái từng tài khoản. Chỉ báo sẵn sàng sau khi server đọc xong. Không có giao dịch sau mốc vẫn là kết quả hợp lệ. Quá 30 giây cho phép về Ví, không báo lỗi giả hoặc thành công giả.

Tiến độ khôi phục từ dữ liệu server. Các lựa chọn và số dư chưa xác nhận không lưu qua reload; các bước đã lưu được giữ. Polling nền không ghi đè lựa chọn đang chỉnh. Khi máy chủ cấp khóa mới, mở **Khóa webhook mới** và chọn **Sao chép khóa webhook** nếu cần. Khóa chỉ hiển thị tạm thời. Cấu hình địa chỉ và đổi khóa ở **Ví → Quản lý nâng cao → Webhook nâng cao** khi kết nối đang hoạt động.

Màn hình dùng Inter, màu trắng–xanh/navy và bề mặt kính sẵn có. Khung wizard tối đa 960px; hai cột khi vùng nội dung đủ 900px, dưới ngưỡng đó dùng một cột. Trạng thái có icon và chữ, các nút chính tối thiểu 48px. Giữ theme tối và giảm hiệu ứng.

## API và dữ liệu

Phiên bản API **0.19.0**, cơ sở dữ liệu **schema v12**.

`POST /integrations/sepay/refresh-accounts` không cần request body, trả `ConnectionResult`. Cần phiên sở hữu kết nối và CSRF với cookie. Backend giải mã token đã lưu, đọc `/bank-accounts`, kiểm tra toàn bộ phản hồi rồi cập nhật nguyên tử. Lỗi không làm mất tài khoản/khóa hiện có. Không trả token hoặc webhook secret. Refresh, thay token, disconnect và sync được tuần tự hóa.

Thêm lỗi `BANK_ACCOUNT_NOT_READY` cho tài khoản mới có `active=false/0` hoặc `va_only=true/1`. SePay không cung cấp metadata thì không tự suy diễn là ngừng hoạt động. Phản hồi giới hạn API có header `Retry-After`; Flutter giữ `error.code` để đưa hướng xử lý đúng.

API v2 chỉ được app sử dụng để đọc dữ liệu. Token SePay có quyền rộng, không phải token được SePay giới hạn chỉ đọc. Dữ liệu mỗi user vẫn được cách ly; không ghép user Google với chủ ví chỉ dựa trên email.

## Chạy bản sao MB live

Build `mobile/build/web`, rồi dùng Python trong `.venv` chạy:

```powershell
python scripts/start_bank_preview.py --source-db <database-MB-goc> --database <database-ban-sao> --key-file <file-khoa-ma-hoa-goc> --port 8509
```

Lệnh sử dụng SQLite backup, giữ user ID, ví, giao dịch, token đã mã hóa và khóa gốc. Không sửa database nguồn, không seed/reset mật khẩu, không ghi đè bản sao đã tồn tại. Dùng `--reuse` khi khởi động lại đúng bản sao; `--prepare-only` để chỉ chuẩn bị và kiểm tra dữ liệu. File khóa và database luôn ngoài Git. Dịch vụ nghe ở loopback, không public dữ liệu cá nhân.

Google cần `FINANCE_GOOGLE_CLIENT_ID` và `FINANCE_GOOGLE_CLIENT_SECRET`, callback `http://localhost:8509/auth/google/callback`. Chưa cấu hình thì dùng tài khoản cũ. Để giữ ví MB: đăng nhập tài khoản cũ → Cài đặt → Liên kết Google — giữ ví hiện tại. Không tạo user Google mới rồi tự chuyển ví sang user đó.

## Nghiệm thu

- Test tự động dùng provider mô phỏng, không phát sinh chuyển tiền: Google/cookie, khôi phục wizard, token sai, làm mới tài khoản, số dư, thu/chi, retry lỗi, chống trùng và responsive.
- Kiểm tra bản sao live bằng lần đồng bộ mới, không nhầm số giao dịch đã lưu với giao dịch vừa nhận.
- User tự thực hiện giao dịch ngân hàng để nghiệm thu giao dịch mới; đối chiếu MB → SePay → Sổ Mây. Sandbox không chứng minh live thành công.
- Nếu MB có tiền nhưng SePay chưa có giao dịch, không tự bổ sung dữ liệu giả vào Sổ Mây. Kiểm tra kết nối SePay trước.
