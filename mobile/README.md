# Sổ Mây · Flutter tích hợp

Flutter là giao diện chính của Sổ Mây. Cả bản web và Android dùng hợp đồng HTTP 0.2.0 của FastAPI. API kiểm tra phiên theo tài khoản, lưu dữ liệu vào SQLite và phục vụ model dự báo/cảnh báo. Biểu đồ cột thu/chi và ba kịch bản tiết kiệm giữ thiết kế hiện có.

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

## Chạy Android

Bật API trên máy chạy Android Emulator và cài Flutter, Android SDK, JDK theo hướng dẫn SDK. Trong `mobile/`, chạy `flutter run -d <mã-emulator>`. Android debug dùng `http://10.0.2.2:8000` để truy cập máy chủ host. Có thể đặt địa chỉ riêng bằng `--dart-define=SOMAY_API_URL=https://<máy-chủ>`. Dùng HTTPS cho bản release.

## Luồng F1–F5

1. **Thu chi.** Tạo, sửa, xóa và lọc giao dịch. Chọn ngày và giờ (UTC+7). Mở **Thời điểm nâng cao** khi cần nhập ISO-8601 đầy đủ. Số tiền dùng số nguyên VND. Chọn **⋮ → Nhập CSV** theo [mẫu hợp đồng HTTP](../contracts/samples/http_stats_duy.csv). Bản demo mới nhận 7 dòng trong mẫu và báo lỗi theo dòng nếu dữ liệu không hợp lệ.
2. **Tổng quan.** Chọn kỳ tháng 11/2026 sau khi nhập mẫu để xem thu 8.000.000 VND, chi 750.000 VND và chênh lệch 7.250.000 VND. Biểu đồ cột vẫn hiển thị thu/chi theo tuần hoặc tháng.
3. **Dự báo.** Dùng mốc từ phiên đăng nhập và kết quả API. U001 có mốc 21/08/2026 và dự báo cho 22–28/08. Giao diện hiển thị trạng thái thiếu dữ liệu hoặc dự báo cơ sở khi API trả về.
4. **Cảnh báo.** Đọc điểm, ngưỡng, lý do, rồi chọn **Đúng** hoặc **Sai**. App kiểm tra phiên bản và dấu vân tay giao dịch với API trước khi lưu. Có thể sao chép CSV phản hồi từ bản đã lưu.
5. **Tiết kiệm.** Nhập năm giả định và bấm **Lưu và so sánh kịch bản**. Ba kịch bản 0%, 10%, 20% giảm chi tùy chọn giữ quy tắc làm tròn VND nguyên và làm tròn lên số tháng. Mẫu 12/2/8/4/3 triệu VND cho 10, 8 và 7 tháng.

## Kiểm thử

Chạy `flutter analyze --no-fatal-infos` và `flutter test` trong `mobile/`. Bộ chạy xuyên suốt dùng Chromium, SQLite riêng và bản Flutter Web đã build.

```powershell
uv sync --python 3.12 --frozen --group acceptance
uv run --no-sync python -m playwright install chromium
uv run --no-sync python scripts/ci/run_flutter_acceptance.py --output .cache/flutter-acceptance
```

Thêm `--record` để quay video F1–F5. Bộ fixture trong `assets/demo/` phục vụ kiểm thử giao diện cô lập. Lượt chạy ứng dụng thông thường dùng backend. CI chạy bộ test Streamlit lưu trữ riêng trong job `legacy-frontend-tests`.
