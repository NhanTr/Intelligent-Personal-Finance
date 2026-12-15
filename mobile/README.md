# Sổ Mây · Flutter tích hợp

Flutter là giao diện chính của Sổ Mây. Cả bản web và Android dùng hợp đồng HTTP 0.3.0 của FastAPI. API kiểm tra phiên theo tài khoản, lưu dữ liệu vào SQLite và phục vụ model dự báo/cảnh báo. Biểu đồ cột thu/chi và ba kịch bản tiết kiệm giữ thiết kế hiện có.

Adapter Flutter tiếp nối API đăng nhập và giao dịch [#20](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/20), thống kê [#12](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/12), tiết kiệm [#13](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/13) và ML [#21](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/21). Tùy chọn phục vụ Web cùng origin và CI Flutter hỗ trợ bàn giao demo [#27](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/27) và hồi quy [#28](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/28).

## Chạy Flutter Web cùng API

Dùng Flutter **3.50.2**, Python **3.12**, uv và Chromium. Chạy ở gốc repo bằng PowerShell. Chọn đường dẫn SQLite mới nếu cần đặt lại dữ liệu demo.

```powershell
uv sync --python 3.12 --frozen

Push-Location mobile
flutter pub get --enforce-lockfile
flutter build web --no-pub --no-web-resources-cdn
Pop-Location

$somayDb = Join-Path $PWD '.cache/somay-flutter/finance.sqlite3'
uv run --no-sync python -m finance_api --db-path $somayDb init-db
uv run --no-sync python -m finance_api --db-path $somayDb seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --no-sync python -m finance_api --db-path $somayDb serve --web-dir mobile/build/web
```

Mở [Sổ Mây trên máy](http://127.0.0.1:8000) và đăng nhập **U001** với mật khẩu demo `demo`. Dịch vụ phục vụ UI web và API cùng origin. Khi mở lại DB đã seed, chạy riêng lệnh `serve`. Dùng `--port 8506` nếu cổng mặc định đã được dùng.

macOS/Linux dùng cùng phiên bản Flutter **3.50.2** (revision
`7ba05ddf9b7af365a5d690bd7c42718d74a17a75`) để `--enforce-lockfile` khớp CI:

```bash
uv sync --python 3.12 --frozen
(cd mobile && flutter pub get --enforce-lockfile && flutter build web --no-pub --no-web-resources-cdn)
somay_db="$PWD/.cache/somay-flutter/finance.sqlite3"
uv run --no-sync python -m finance_api --db-path "$somay_db" init-db
uv run --no-sync python -m finance_api --db-path "$somay_db" seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --no-sync python -m finance_api --db-path "$somay_db" serve --web-dir mobile/build/web
```

Nếu Flutter khác phiên bản, cài đúng SDK trước; không cập nhật lockfile để bỏ
qua lỗi phụ thuộc. Khi dùng artifact Web từ CI, chọn artifact của đúng SHA ứng viên.

Demo SePay dùng database cá nhân riêng: chạy `seed-qa-accounts` trên đúng DB của
server để có `qa_a`, `qa_b` / `123456789123`, rồi bật **Tài khoản cá nhân** khi
đăng nhập. Xem [cấu hình tài khoản cố định](../docs/SEPAY.md#chạy-dữ-liệu-cá-nhân).

## Chạy Android

Bật API trên máy chạy Android Emulator và cài Flutter, Android SDK, JDK theo hướng dẫn SDK. Trong `mobile/`, chạy `flutter run -d <mã-emulator>`. Android debug dùng `http://10.0.2.2:8000` để truy cập máy chủ host. Có thể đặt địa chỉ riêng bằng `--dart-define=SOMAY_API_URL=https://<máy-chủ>`. Dùng HTTPS cho bản release.

## Luồng F1–F5

1. **Thu chi.** Nhập tay tiền mặt; ngân hàng đồng bộ tự động qua SePay. Chọn ngày và giờ (UTC+7), hoặc mở **Thời điểm nâng cao** để nhập ISO-8601 đầy đủ. Số tiền nguyên VND. Giao dịch ngân hàng chỉ cho sửa danh mục và ghi chú; đánh dấu chuyển nội bộ để loại khỏi thu chi.
2. **Tổng quan.** Xem số dư tiền mặt, ngân hàng và tổng tiền, tách biệt với chênh lệch thu chi trong kỳ. Thiết lập kết nối và số dư tại **Ví & NH**, theo [hướng dẫn SePay](../docs/SEPAY.md).
3. **Dự báo.** Dùng mốc từ phiên đăng nhập và kết quả API. U001 có mốc 21/08/2026 và dự báo cho 22–28/08. Giao diện hiển thị trạng thái thiếu dữ liệu hoặc dự báo cơ sở khi API trả về.
4. **Cảnh báo.** Đọc điểm, ngưỡng, lý do, rồi chọn **Đúng** hoặc **Sai**. App kiểm tra phiên bản và dấu vân tay giao dịch với API trước khi lưu. Có thể sao chép CSV phản hồi từ bản đã lưu.
5. **Tiết kiệm.** Nhập năm giả định và bấm **Lưu và so sánh kịch bản**. Ba kịch bản 0%, 10%, 20% giảm chi tùy chọn giữ quy tắc làm tròn VND nguyên và làm tròn lên số tháng. Mẫu 12/2/8/4/3 triệu VND cho 10, 8 và 7 tháng.

## Kiểm thử

Bộ nghiệm thu đầy đủ hiện hành có một lệnh cho tự động và một chế độ chờ MB thật:
[hướng dẫn E2E](../acceptance/README.md#e2e-hiện-hành-flutter-sepay-và-mb-thật).
CI chứng nhận phần tự động; báo cáo toàn bộ chỉ đạt khi phần live cùng phiên bản đạt.

Chạy `flutter analyze --no-fatal-infos` và `flutter test` trong `mobile/`. Bộ chạy xuyên suốt dùng Chromium, SQLite riêng và bản Flutter Web đã build.

```powershell
uv sync --python 3.12 --frozen --group acceptance
uv run --no-sync python -m playwright install chromium
uv run --no-sync python scripts/ci/run_flutter_acceptance.py --output .cache/flutter-acceptance
```

Thêm `--record` để quay video F1–F5. Bộ fixture trong `assets/demo/` phục vụ kiểm thử giao diện cô lập. Lượt chạy ứng dụng thông thường dùng backend. CI chạy bộ test Streamlit lưu trữ riêng trong job `legacy-frontend-tests`.
