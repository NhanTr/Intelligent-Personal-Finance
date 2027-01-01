# Sổ Mây: Google login và thiết lập ví

## Phạm vi bản đồ án

Flutter Web và FastAPI chạy cùng origin. Người mới bấm **Đăng nhập với Google** → chọn tài khoản Google → chọn theo dõi tiền mặt, ngân hàng hoặc cả hai → thiết lập số dư đầu kỳ → xem thu chi. Có thể bỏ qua thiết lập và tiếp tục sau từ **Ví**; tổng tiền chưa đủ dữ liệu hiển thị chưa xác định.

Đây là tích hợp Google OIDC trực tiếp. Cloudflare chỉ cần nếu triển khai tên miền/HTTPS hoặc tunnel webhook; không dùng Cloudflare Access. Không cần SMTP. Không có đăng ký email/mật khẩu mới. Tài khoản cũ vẫn đăng nhập bằng mật khẩu để giữ dữ liệu, tài khoản demo vẫn tách riêng.

Liên kết ngân hàng bản đồ án dùng **SePay API v2 token riêng của mỗi user**. User cần có tài khoản SePay và hoàn thành kết nối MB trên SePay trước. Đây không phải Bank Hub/OAuth ngân hàng nhúng; không hứa chỉ bấm chọn MB trong Sổ Mây là liên kết xong.

## Google Cloud (cần cấu hình thật)

1. Tạo/chọn Google Cloud project cho Sổ Mây, cấu hình Google Auth Platform: Branding, Audience, Data Access với openid/email/profile. Nếu để Testing, thêm email thử nghiệm vào Test users.
2. Tạo OAuth Client loại **Web application**. Với cổng mặc định, origin là `http://localhost:8507`, Authorized redirect URI chính xác là `http://localhost:8507/auth/google/callback`.
3. Cấu hình biến môi trường ở terminal chạy backend: `FINANCE_GOOGLE_CLIENT_ID`, `FINANCE_GOOGLE_CLIENT_SECRET`. Giữ secret phía server; không đưa vào Dart, Git hoặc chat. Nếu đổi cổng/hostname phải đăng ký callback tương ứng; localhost và 127.0.0.1 là hai origin khác nhau.
4. Khởi động lại backend. `GET /auth/config` phải trả `google_enabled: true` trên database cá nhân. Database demo luôn tắt Google.
5. Bấm Google trên UI, chọn tài khoản, kiểm tra quay lại app, reload vẫn đăng nhập và logout mất phiên. Thử hủy màn hình Google rồi thử lại.

Khi Google chưa được bật, ứng dụng mở thẳng biểu mẫu đăng nhập và ẩn các nút Google. Test tự động dùng provider giả qua dependency injection trong test, không có endpoint bypass trong sản phẩm. Chưa thể coi test đó là Google live đã thành công.

## Chạy local

Cần uv, Python 3.12 và Flutter SDK theo phiên bản dự án. Từ PowerShell tại repository:

```powershell
./scripts/start_personal.ps1
# Hoặc chọn database hiện có và đường dẫn SDK:
./scripts/start_personal.ps1 -Database 'D:/path/personal.sqlite3' -Flutter 'D:/path/flutter/bin/flutter.bat'
```

Script giữ các biến FINANCE_GOOGLE_* và FINANCE_SEPAY_*, build Flutter, migrate DB rồi phục vụ cùng origin. Dừng bằng Ctrl+C. Không tự dừng process đang dùng cổng. Không seed/reset tài khoản. Database v1/v2 được sao lưu tự động trước migration v3; giữ file backup và khóa mã hóa cũ. Không mở cùng một DB bằng backend schema cũ và mới cùng lúc.

Để đọc token SePay đã lưu, phải giữ nguyên `FINANCE_SEPAY_KEY` của DB đó. Nếu DB mới cần kết nối SePay, tạo khóa Fernet một lần, lưu kín ngoài repo và dùng lại khi restart. Không thay khóa cho DB hiện có. Khi rollback: dừng backend mới, khôi phục backup DB cùng khóa gốc, rồi chạy phiên bản cũ; không trỏ mã cũ vào DB v3.

## Giữ tài khoản MB cũ

Đăng nhập bằng **Dùng tài khoản hiện có** trước → **Cài đặt → Liên kết Google — giữ ví hiện tại** → xác nhận mật khẩu → chọn Google. User ID, ví và giao dịch giữ nguyên. Nếu đăng nhập Google trước sẽ tạo một user mới; app không tự ghép tài khoản theo email. Google đã thuộc user khác bị từ chối liên kết.

## Thiết lập và kiểm tra ngân hàng

1. Chọn kiểu theo dõi. Tạo ví tiền mặt nếu cần, xác nhận số dư và thời điểm.
2. Trên SePay, liên kết ngân hàng và xác nhận đã nhìn thấy tài khoản/giao dịch. Lấy API v2 token, nhập vào Sổ Mây. Token được mã hóa phía backend.
3. Chọn tài khoản ngân hàng cần theo dõi; xác nhận số dư tại thời điểm bắt đầu. Không cộng lại các giao dịch đã nằm trong số dư mốc.
4. Bấm đồng bộ; chờ kết quả thực tế, kiểm tra thời điểm kiểm tra thành công và giao dịch mới nhất theo từng tài khoản. Lưu token hay xếp hàng job không đồng nghĩa đồng bộ thành công.
5. Polling API v2 là luồng chính. Webhook nâng cao không bắt buộc, chỉ giúp kích hoạt đồng bộ; cần URL HTTPS công khai trỏ đúng gateway và cấu hình xác thực. Flutter local không tự nhận webhook từ Internet.
6. Nếu MB nhận tiền mà SePay chưa có giao dịch: kiểm tra kết nối MB và lịch sử trên SePay trước. Nếu SePay đã có: kiểm tra đúng user/token/tài khoản được chọn, mốc số dư, lỗi và lần đồng bộ. Sổ Mây không thể nhập giao dịch chưa được SePay cung cấp.

## Checklist nghiệm thu

- Google mới/cũ, hủy, sai state/nonce/chữ ký/audience, hết hạn và replay.
- Tài khoản cũ liên kết Google giữ ví; từ chối Google đã thuộc user khác.
- Reload giữ session cookie HttpOnly; logout vô hiệu hóa session; mutation cookie yêu cầu Origin + CSRF; user B không thấy dữ liệu A.
- Tiền mặt / ngân hàng / cả hai; bỏ qua, reload và tiếp tục; chưa có ví không báo tổng bằng 0.
- Token sai/hết hạn, chọn tài khoản, số dư mốc, sync không có tài khoản đủ điều kiện, sync thành công/lỗi, ngắt kết nối, webhook trùng/sai chữ ký.
- Test live cuối: dùng Google credentials thật và một giao dịch MB tự thực hiện; đối chiếu MB → SePay → Sổ Mây. Không dùng kết quả mô phỏng để tuyên bố live đã qua.

## API và bảo mật

Phiên bản API 0.19.0, schema DB v12. `/auth/login` giữ bearer cho client cũ; Web dùng `/auth/web/login` và `/auth/session`. Session 8 giờ, flow OAuth 10 phút, Authorization Code + PKCE S256, state một lần và nonce, xác minh JWT RS256. Không lưu Google access/refresh token. Cookie host-only, HttpOnly, SameSite=Lax, Secure khi HTTPS. CLI tắt access log để không ghi OAuth code/query vào log; reverse proxy triển khai thật cũng cần bỏ query callback khỏi access log.

Luồng liên kết ngân hàng mới và cách chạy bản sao MB live: [GUIDED_BANK_LINK.md](GUIDED_BANK_LINK.md).
