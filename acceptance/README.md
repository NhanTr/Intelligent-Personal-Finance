# Nghiệm thu tích hợp Flutter và FastAPI

## E2E hiện hành: Flutter, SePay và MB thật

Từ gốc repo, dùng Python 3.12 và Flutter 3.50.2 (PATH hoặc `.cache/flutter`):

```powershell
uv run --python 3.12 --frozen --group acceptance python scripts/ci/run_e2e.py --mode auto
uv run --python 3.12 --frozen --group acceptance python scripts/ci/run_e2e.py --mode full
```

`auto` chạy Python, Flutter analyze/test/build, F1–F5, hồi quy
Flutter và đồng bộ SePay giả lập qua worker/gateway thật. Runner cài Chromium,
tạo database riêng và đóng các dịch vụ của lượt test. Desktop 1360×900 và mobile
390×844 được kiểm tra bằng Chromium; đây không phải nghiệm thu Android native.

`full` chạy tự động trước, rồi mở trình duyệt để anh nhập token SePay trực tiếp và
theo hướng dẫn nghiệm thu một MB thật. Runner dùng database mới trong
`.cache/e2e/<run-id>/live-private`; không dùng database đang làm việc. Anh tự
chuyển khoản vào/ra và nhập OTP trên app ngân hàng. Gateway có HTTPS tunnel qua
cloudflared; chỉ gateway được công khai. Xem [cấu hình SePay](../docs/SEPAY.md).

Không gửi password/token/khóa webhook qua chat. Không upload thư mục live-private:
DB, khóa, log và nội dung giao dịch thật chỉ được giữ tại máy. Phần live không
ghi ảnh/trace tự động. Chỉ `live-summary.json` đã ẩn định danh được chia sẻ.
Không thực hiện chuyển tiền lại khi runner đang chờ; kiểm tra MB/SePay trước.

Lượt MB hiện hành theo dõi một tài khoản, tài khoản đối ứng khác chủ: giao dịch
giữ là thu/chi thông thường. Đề xuất 10.000 VND mỗi chiều, anh xác nhận số tiền
trong terminal. Dùng nguyên nội dung runner cấp; khoản tiền ra có tiền tố `CAFE`
để kiểm tra tự phân loại Ăn uống, sau đó sửa sang Mua sắm và ghi chú qua UI.
Xác nhận số dư cả ví tiền mặt và MB trước khi chuyển, giữ nguyên các mốc này
trong suốt lượt test và khi resume. Phí thực tế vẫn phải được đối soát.

Runner lưu trạng thái trước khi hiển thị hướng dẫn chuyển. Nếu bị ngắt sau khi
đã thấy hướng dẫn, kiểm tra app ngân hàng rồi chọn `done` hoặc `not-sent`;
`not-sent` chỉ dùng khi chắc chắn khoản đó chưa được chuyển. Timeout giữ live
ở pending. Khóa cũ bị mất/đổi thì dừng, không tạo khóa thay thế cho database cũ.
Khi resume sau khi dừng backend, cập nhật callback SePay sang tunnel mới và dùng
chức năng gửi lại webhook thật nếu cần; không tạo lại khoản chuyển tiền.

Ca lấy bù chỉ đạt khi giao dịch chưa có trong sổ, webhook đã được lưu lúc backend
dừng, rồi worker nhập giao dịch sau restart. Giao dịch đã có sẵn không chứng minh
ca này. Bộ diễn tập tự động chạy cùng luồng live bằng HTTP/SQLite/Flutter thật
với provider giả lập; diễn tập không thay bằng chứng MB thật. Báo cáo công khai
không giữ kết quả live đạt từ lượt trước khi lượt mới chưa hoàn tất.

Mỗi lượt có `report.html`, `report.json`, JUnit tổng hợp và log/JUnit/collection
từng bộ. Ca thiếu, lọc mất, skip, lỗi collection hoặc teardown đều làm gate fail.
Ngân hàng giả lập không được tính là MB thật. `auto` đạt không đồng nghĩa `full`
đạt. Mã thoát 0: đạt phạm vi chọn; 1: lỗi; 2: chờ điều kiện/thao tác live.

Để tiếp tục phần MB trên cùng commit và bundle đã đạt tự động:

```powershell
uv run --python 3.12 --frozen --group acceptance python scripts/ci/run_e2e.py --mode full --resume .cache/e2e/<run-id>
```

`--non-interactive` giữ live ở pending để gọi từ agent/CI mà không hỏi mật khẩu.
Commit, nội dung hoặc bundle thay đổi thì không được dùng lại báo cáo cũ. Resume
không tự chuyển tiền; nội dung tham chiếu được lưu trước khi anh thao tác để tránh
nhân đôi giao dịch. Gõ `pause` ở lời nhắc để dừng an toàn.

Ca hiện hành ở `qa/e2e/`: validation, session/isolation, thống kê, biên 27/28 ngày,
model thiếu/hỏng, phản hồi cũ/offline, tiết kiệm, checkpoint/restart, theme và hai
viewport. SePay có lỗi phân trang/429, webhook lặp/sai chữ ký, restart lấy bù,
giữ phân loại, đối soát và chuyển nội bộ một phía/hai phía. Oracle đến từ hợp đồng
HTTP và yêu cầu SePay đã chấp nhận. Các ca nhập CSV cũ ngừng áp dụng vì tính năng
đã loại bỏ; kiểm tra không còn nhập CSV thay thế chúng, CSV feedback/seed giữ lại.

CI chia lệnh `auto` thành các job để không chạy trùng: `python-tests` và
`frontend-tests` chạy test Python, analyze, test và build Flutter;
`integrated-acceptance` chạy ba bộ trình duyệt song song trên ba máy, mỗi máy một
lệnh `run_e2e.py --lane <f1-f5|flutter-regression|sepay> --web-dir <bundle>`. Mỗi
bộ vẫn kiểm tra provenance của bundle, đủ ca bắt buộc và lưu artifact theo SHA.
Báo cáo của một bộ ghi `auto: partial`, không resume được và không thay cho
`--mode auto`/`--mode full` ở máy.

E2E chạy trên mọi PR, trên `main` và khi chạy workflow thủ công. Push vào `develop`
chỉ chạy `python-tests` và `frontend-tests`, vì `develop` chỉ nhận PR đã cập nhật
theo bản mới nhất. Kết quả nhánh công việc không tự chuyển thành nghiệm thu
develop: khi cần minh chứng E2E cho một SHA develop, chạy workflow thủ công trên
`develop`.

## Dữ liệu kiểm thử và lịch sử

Fixture giao dịch dùng chung ở `qa/fixtures/manual_transactions.json`; các ca
hiện hành ở `qa/e2e/`. Test F5 nằm trong `mobile/test/finance_test.dart` và các
ca trình duyệt Flutter. Seed/demo và xuất feedback CSV vẫn được hỗ trợ; ứng dụng
không có chức năng nhập giao dịch CSV.

Bộ giao diện và nghiệm thu trước Flutter đã được gỡ. Xem
[hồ sơ chuyển frontend](../docs/flutter-migration.md) để truy xuất nguồn lịch sử.
Hồ sơ nghiệm thu ML đã chốt giữ nguyên tại
[final-test](../docs/integration-review-20261215/final-test/README.md); chạy E2E
ứng dụng không mở lại tập ML test cuối kỳ.
