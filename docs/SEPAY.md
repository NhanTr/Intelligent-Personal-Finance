# SePay: tiền mặt nhập tay, ngân hàng tự đồng bộ

Flutter là giao diện chính. Mỗi tài khoản cá nhân dùng một token SePay riêng, có thể chọn nhiều tài khoản ngân hàng được SePay hỗ trợ. MB Bank nhận cả tiền vào và tiền ra. Ứng dụng chỉ đọc dữ liệu, không khởi tạo thanh toán/chuyển tiền. Không có luồng nhập giao dịch CSV hoặc luồng rút/nộp riêng.

## Chạy dữ liệu cá nhân

Dùng Python 3.12, uv, Flutter 3.50.2. Chạy tại gốc repo:

```powershell
uv sync --python 3.12 --frozen
$somayDb = Join-Path $PWD 'data/runtime/personal.sqlite3'
uv run --no-sync python -m finance_api --db-path $somayDb init-db
uv run --no-sync python -m finance_api --db-path $somayDb create-user nhan
```

Lệnh tạo tài khoản hỏi mật khẩu hai lần, nhập ẩn, tối thiểu 12 ký tự. Không dùng database đã seed-demo cho ngân hàng thật. Tạo một database mới cho sandbox, đặt `FINANCE_SEPAY_ENV=sandbox`; mặc định là `live`. Không đổi môi trường để dùng lại một kết nối đã lưu.

Để demo thủ công với tài khoản cố định, dùng cùng đường dẫn DB cho seed và server:

```powershell
$somayDb = Join-Path $PWD '.cache/manual-demo-20261213/personal.sqlite3'
uv run --no-sync python -m finance_api --db-path $somayDb init-db
uv run --no-sync python -m finance_api --db-path $somayDb seed-qa-accounts
```

Dùng biểu mẫu đăng nhập cá nhân. Nếu Google đã bật, chọn **Dùng tài khoản hiện có**. Hai tài khoản `qa_a`, `qa_b` dùng mật khẩu
demo `123456789123`. Lệnh tạo tài khoản thiếu hoặc đặt lại mật khẩu hai tài khoản
này, giữ giao dịch/ví/kết nối SePay và các user khác; khi đổi mật khẩu sẽ thu hồi
phiên cũ của user đó. Chạy lại với mật khẩu đã đúng không thay đổi dữ liệu.
Thông tin cố định chỉ dành cho demo cục bộ và chỉ được seed khi chạy lệnh này.
Lệnh in đường dẫn DB thực tế để tránh seed một nơi rồi chạy server ở nơi khác.
Nếu đang dùng `data/runtime/personal.sqlite3`, thay `$somayDb` cho khớp trước khi seed.

Tạo khóa mã hóa trên máy, giữ trong file riêng được Git bỏ qua; không đưa khóa vào Git, báo cáo hoặc tin nhắn:

```powershell
uv run --no-sync python -c "from cryptography.fernet import Fernet; from pathlib import Path; p=Path('.env.sepay.secret'); assert not p.exists(), 'Key already exists'; p.write_bytes(Fernet.generate_key())"
$env:FINANCE_SEPAY_KEY = (Get-Content -LiteralPath '.env.sepay.secret' -Raw).Trim()
```

Dùng cùng khóa khi khởi động lại và trong cả hai cửa sổ server. Sao lưu khóa riêng với database; mất khóa thì cần nhập lại token. Server từ chối kết nối nếu thiếu/sai khóa, không tự tạo khóa mới để ghi đè dữ liệu cũ.

```powershell
Push-Location mobile
flutter pub get --enforce-lockfile
flutter build web --no-pub --no-web-resources-cdn
Pop-Location
uv run --no-sync python -m finance_api --db-path $somayDb serve --web-dir mobile/build/web
```

Mở `http://127.0.0.1:8000`, đăng nhập tài khoản vừa tạo. Vào **Ví**, tạo ví tiền mặt và xác nhận số dư. Phần dashboard phân biệt số dư hiện có với thu trừ chi trong kỳ. Các giả định tiết kiệm F5 vẫn được nhập riêng.

## Kết nối SePay và tunnel

1. Kết nối ngân hàng tại SePay; OTP/mật khẩu ngân hàng chỉ nhập trên dịch vụ SePay/ngân hàng.
2. Tạo token tại API Access của SePay, nhập vào **Ví → Liên kết ngân hàng** theo hướng dẫn. Nếu đã có kết nối, mở **Quản lý kết nối** để cập nhật mã. Token có quyền rộng phía nhà cung cấp; ứng dụng chỉ dùng GET danh sách tài khoản/giao dịch. Token được mã hóa trong SQLite, không lưu trình duyệt hoặc trả lại từ API.
3. Chọn các tài khoản cần theo dõi. Việc chọn là bổ sung; lịch sử của tài khoản đã chọn được giữ lại. Xác nhận số dư của từng tài khoản và thời điểm bắt đầu. Mốc đầu kỳ bao gồm mọi giao dịch đến hết thời điểm đó, không tự nhập lịch sử 90 ngày.
4. Trong cửa sổ PowerShell thứ hai, dùng cùng DB và khóa, chạy cổng chỉ nhận webhook:

```powershell
$somayDb = Join-Path $PWD 'data/runtime/personal.sqlite3'
$env:FINANCE_SEPAY_KEY = (Get-Content -LiteralPath '.env.sepay.secret' -Raw).Trim()
uv run --no-sync python -m finance_api --db-path $somayDb serve-webhooks --port 8001
```

5. Cửa sổ thứ ba, chạy `cloudflared tunnel --url http://127.0.0.1:8001`. Cài `cloudflared` nếu máy chưa có. Trong **Ví → Quản lý nâng cao**, bật **Webhook nâng cao**, dán origin HTTPS vào **Địa chỉ HTTPS tunnel** rồi chọn **Cập nhật địa chỉ webhook**. Cổng này không phục vụ login, dữ liệu tài chính, UI hoặc OpenAPI.
6. Tạo webhook trên SePay: JSON; HMAC-SHA256; URL và khóa riêng do ứng dụng cung cấp. Mở **Khóa webhook mới** sau khi tạo hoặc đổi khóa và sao chép trước khi rời trang. Chọn đúng tài khoản, cả tiền vào và tiền ra; không lọc mã thanh toán, prefix hoặc nội dung; bật gửi lại khi phản hồi lỗi.
7. Chạy kiểm tra webhook trên SePay rồi kiểm tra trạng thái trong ứng dụng. Nếu nút test của nhà cung cấp sử dụng tài khoản mẫu khác, dùng sự kiện sandbox đúng tài khoản đã chọn; webhook tài khoản lạ bị từ chối. Bấm **Kiểm tra giao dịch mới**, đối chiếu với danh sách SePay.

Quick Tunnel có thể đổi URL mỗi lần chạy. Cập nhật origin trong ứng dụng và callback tại SePay, sau đó kiểm tra lại. Đổi khóa webhook cần cập nhật khóa mới trên SePay. Không đưa cổng ứng dụng `8000` qua tunnel.

## Số dư, giao dịch và chuyển nội bộ

- Số dư tính toán = mốc xác nhận gần nhất + tiền vào − tiền ra sau mốc. Giá trị `accumulated=0` không được dùng để kết luận hết tiền. Trường accumulated được lưu để đối soát, chưa dùng thay thế số dư tính toán.
- Số dư thiếu mốc đầu kỳ hiển thị chưa xác định; dữ liệu ngắt kết nối, đồng bộ lỗi, đang chờ hoặc quá 120 giây hiển thị đang chờ cập nhật. Tổng tiền có nhãn chưa đầy đủ khi có ví thiếu dữ liệu. Không có tài khoản ngân hàng đã chọn thì tổng ngân hàng là 0; ví chưa biết số dư không được coi là 0.
- Xác nhận lại số dư ghi một checkpoint có thời điểm, lý do và lịch sử; không tạo thu/chi giả. Không đặt mốc trước thời điểm bắt đầu hoặc ở tương lai.
- SePay ghi biến động ngân hàng. Tiền mặt vẫn nhập tay, gồm biến động tiền mặt khi người dùng thực tế rút/nộp; không tự tạo giao dịch đối ứng tiền mặt.
- Chuyển giữa tài khoản cùng chủ: hệ thống gợi ý hai giao dịch cùng số tiền, ngược chiều trong 24 giờ và khác ví. Người dùng xác nhận; không suy đoán chủ sở hữu từ tên hoặc nội dung (tên trùng chỉ tạo gợi ý, phải xác nhận). Nạp ví điện tử, rút từ ví về và rút tiền mặt có mẫu cố định nên tự vào Chuyển nội bộ, sửa được. Mỗi giao dịch chỉ thuộc một cặp. Hủy liên kết đưa cả hai về Khác/cần xem lại. Có thể đánh dấu danh mục Chuyển nội bộ trên từng giao dịch nếu chỉ theo dõi một phía.
- Không tự tạo giao dịch ngân hàng hoặc ghép khoản chênh lệch phí. Phí tách riêng là chi tiêu; khoản chuyển gộp phí chưa khớp cần phân loại thủ công.
- Giao dịch SePay khóa số tiền, thời gian, chiều và thao tác xóa. Danh mục, ghi chú chỉnh được; phân loại đã sửa không bị ghi đè khi đồng bộ. Quy tắc riêng ưu tiên hơn quy tắc mặc định; mâu thuẫn/không khớp chuyển về Khác/cần xem lại. Quy tắc chỉ áp dụng giao dịch nhận mới.

## Đồng bộ, kiểm tra và phục hồi

Nghiệm thu tự động kết hợp MB thật dùng [runner E2E](../acceptance/README.md#e2e-hiện-hành-flutter-sepay-và-mb-thật).
Phần live dùng một MB, anh thực hiện giao dịch ngân hàng và xác nhận đối soát;
ghép hai ngân hàng chỉ được kiểm chứng bằng giả lập khi chỉ theo dõi MB.

Webhook ký `{timestamp}.{raw_body}`, HMAC-SHA256, timestamp trong ±300 giây. Server trả `200 {"success":true}` sau khi lưu inbox và yêu cầu đồng bộ trong một transaction SQLite. Inbox gửi trùng không tạo thêm job hoặc giao dịch.

ID webhook là số nguyên; API v2 dùng UUID. Vì vậy webhook chỉ kích hoạt đọc API v2; API v2 là nguồn duy nhất ghi giao dịch. Đồng bộ đọc hết trang (100 dòng/trang), quét lại từ mốc bắt đầu đến thời điểm mở lượt quét. Không dùng số tiền/thời gian làm khóa chống trùng. Mỗi lượt hoàn tất mới công bố dữ liệu và thời điểm đồng bộ; lỗi giữa trang giữ dữ liệu lượt trước. Cơ chế quét toàn khoảng phù hợp demo; cần chuyển sang đồng bộ tăng dần có đối soát nếu dữ liệu lớn.

Worker bền vững chạy trong backend một tiến trình. Nhận webhook, khởi động, thao tác đồng bộ và lịch 15–60 giây kích hoạt lấy dữ liệu (chờ gấp 10 lần thời gian lượt quét trước, nên lịch sử dài thì hỏi thưa hơn). Dùng chung giới hạn 2 yêu cầu/giây, timeout và retry; `429` tuân thủ Retry-After. UI hỏi phiên bản sổ 5 giây/lần, tải lại ngay khi có thay đổi và tải lại toàn bộ 15 giây/lần khi hoạt động. Provider có thể cập nhật giao dịch trễ hơn webhook, khi đó lượt định kỳ tiếp theo lấy bù. Khi tắt backend hoặc tunnel, không có cam kết nhận tức thời; mở backend sẽ lấy bù qua API.

Nếu token mất hiệu lực, trạng thái báo lỗi và giữ lịch sử; cập nhật token. Ngắt kết nối xóa token/khóa/inbox, dừng job, giữ các ví/giao dịch và đánh dấu chưa cập nhật. Kết nối lại giữ ID và ánh xạ cũ để tránh nhân đôi lịch sử. Giao dịch gốc thay đổi số tiền/ngày/chiều hoặc biến mất khỏi kết quả SePay dừng lượt quét và báo cần đối soát, không tự sửa sổ. Cấu hình live/sandbox phải khớp database trước khi gửi token. Các thao tác đồng bộ/checkpoint/webhook không bỏ qua Retry-After đã nhận.

Database schema v2 tự migration bằng `init-db`; khi nâng từ v1, tự tạo backup `.v1-<timestamp>.bak` bằng SQLite backup. Giao dịch cũ giữ nguyên, nguồn legacy, không tự gán vào ví tiền mặt. Sao lưu dữ liệu khi đã dừng cả hai server. Phục hồi: dừng server, giữ riêng DB hiện tại, copy backup sang đường dẫn DB mới và dùng phiên bản ứng dụng phù hợp (backup v1 cần phiên bản cũ hoặc chạy migration lại). Không xóa database để nâng phiên bản.

Sau khi kiểm tra cả tiền mặt và ngân hàng, chọn **Xác nhận khoảng lịch sử đầy đủ**. Lịch sử này dùng để so sánh chi tiêu và đề xuất tiết kiệm. Không tự coi ngày trống là ngày không chi tiêu. F4 không tự huấn luyện hoặc thay mô hình từ dữ liệu thật. Dữ liệu nguồn và khóa không trở thành đặc trưng.

Kiểm thử không dùng ngân hàng thật:

```powershell
uv run --no-sync python -m pytest tests/test_sepay.py -v
uv run --no-sync python -m pytest
Push-Location mobile
flutter analyze --no-fatal-infos
flutter test
Pop-Location
```

API công khai được mô tả trong `contracts/openapi.yaml` (0.3.0), API chạy tại `/openapi.json`. Các nhóm mới: `/wallets`, `/balances`, `/integrations/sepay`, `/category-rules`, `/transfers`, `/tracking-window`. Gỡ `/transactions/import`. Các endpoint dữ liệu xác thực bằng session; webhook xác thực bằng HMAC. Migration, tenant isolation, khóa tiền ngân hàng, gửi trùng, phân trang, restart, sửa phân loại và checkpoint được kiểm tra trong `tests/test_sepay.py`. Kiểm thử adapter dùng HTTP transport giả; nghiệm thu live cần người dùng nhập token an toàn trong ứng dụng và kiểm tra với SePay/MB.

Hồ sơ kiểm chứng lịch sử theo SHA đã ghi: [sepay-validation.json](sepay-validation.json) (manifest có thể liệt kê file đã được gỡ ở phiên bản mới). Ảnh từ dữ liệu giả lập: [desktop 1360px](sepay-settings-1360.png), [mobile 390px](sepay-settings-390.png). Chạy kiểm thử trình duyệt bằng `uv run --no-sync python scripts/ci/run_sepay_acceptance.py --output .cache/sepay-acceptance` sau khi build Flutter Web. Bộ này kiểm tra cấu hình token/tài khoản/số dư, webhook HMAC, đồng bộ API v2, ghép chuyển nội bộ và ngắt kết nối qua giao diện thực; không truy cập ngân hàng thật.

Tham khảo: [API v2](https://developer.sepay.vn/vi/sepay-api/v2/giao-dich/danh-sach), [HMAC webhook](https://developer.sepay.vn/vi/sepay-webhooks/xac-thuc), [kết nối MB](https://docs.sepay.vn/ket-noi-mb-api.html).
