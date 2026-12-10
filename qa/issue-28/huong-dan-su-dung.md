# Sổ Mây · Hướng dẫn sử dụng bản tích hợp

Hướng dẫn theo bản Streamlit trên `e025080`. Bộ demo dùng tài khoản U001 và dữ liệu mô phỏng. Khi bản ứng viên #23 được công bố, đối chiếu lại bước và ảnh với đúng phiên bản bàn giao.

## Khởi động

Cài Python 3.12 và uv. Mở PowerShell ở gốc repo. Dùng một đường dẫn SQLite riêng cho dữ liệu demo và chỉ seed cơ sở dữ liệu mới. Lần sau mở lại dữ liệu demo đã có, chạy bước serve.

```powershell
uv sync --python 3.12 --frozen --extra ui
$somayDemoDb = Join-Path (Get-Location) '.cache/somay-guide/finance.sqlite3'
uv run --no-sync python -m finance_api --db-path $somayDemoDb init-db
uv run --no-sync python -m finance_api --db-path $somayDemoDb seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --no-sync python -m finance_api --db-path $somayDemoDb serve
```

Mở PowerShell thứ hai tại gốc repo:

```powershell
$env:FINANCE_API_BASE_URL = 'http://127.0.0.1:8000'
uv run --no-sync python -m streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501
```

Vào [ứng dụng tại máy](http://127.0.0.1:8501). Giữ hai cửa sổ PowerShell trong lúc dùng. Nếu cổng mặc định đã có dịch vụ, kiểm tra đó có phải phiên Sổ Mây dự định sử dụng trước khi thao tác dữ liệu.

## F1 · Đăng nhập và quản lý giao dịch

1. Chọn **U001**, nhập mật khẩu demo `demo`.
2. Vào **Thu chi**, điền dấu thời gian kèm múi giờ, loại, danh mục và số tiền nguyên VND. Bấm **Lưu giao dịch**.
3. Dùng bộ lọc hoặc phân trang để xem lại. Trong **Sửa / xóa**, nhập mã giao dịch, lưu chỉnh sửa hoặc chọn xác nhận trước khi xóa.
4. Chọn **Nhập CSV**, dùng [mẫu HTTP tháng 11](../../contracts/samples/http_stats_duy.csv), rồi bấm **Nhập toàn bộ CSV**. Trên DB mới, tệp mẫu báo nhận 7 dòng. Màn hình báo dòng lỗi khi dữ liệu nhập sai. Nếu nhập lại cùng tệp, kiểm tra thông báo trùng và tổng trong dashboard.

## F2 · Xem thống kê

Vào **Dashboard**. Điền cả hai ngày theo định dạng `YYYY-MM-DD` và bấm **Xem thống kê**. Kỳ mẫu `2026-11-01` đến `2026-11-30` sau khi nhập tệp tháng 11 có thu 8.000.000 VND, chi 750.000 VND và chênh lệch 7.250.000 VND. Xem bảng chi theo danh mục và xu hướng tuần phía dưới.

## F3 · Xem dự báo

Vào **Dự báo**. Đọc ngày gốc và khoảng bảy ngày, sau đó đọc tổng chi dự kiến. Với manifest demo cố định, ngày gốc là 21/08/2026. Lịch sử thiếu sẽ có hướng dẫn điều kiện dữ liệu. Khi hiện baseline, đọc giải thích nguồn dữ liệu cùng giá trị dự kiến.

## F4 · Phản hồi cảnh báo

Vào **Cảnh báo**, chọn một giao dịch rồi bấm **Mở / tải lại chi tiết**. Đọc lý do, chọn **Đúng** hoặc **Sai** và đợi xác nhận đã lưu. Nếu giao diện yêu cầu tải lại chi tiết, kiểm tra phiên bản cảnh báo trước khi xác nhận lại. **Xuất feedback CSV** tải kết quả đã được API lưu.

## F5 · So sánh kế hoạch tiết kiệm

Vào **Tiết kiệm**, điền mục tiêu, số đã có, thu mỗi tháng, chi thiết yếu và chi tùy chọn. Bấm **Lưu và so sánh kịch bản**. Bộ giả định demo 12/2/8/4/3 triệu VND cho kết quả 10, 8 và 7 tháng. Khi đã đủ mục tiêu, kết quả là 0 tháng. Khi dòng tiền không đủ, giao diện báo chưa thể đạt.

Để kiểm tra tài khoản khác, dùng **Đăng xuất / đổi tài khoản**. Khi mất kết nối trong thao tác ghi, đọc thông báo lỗi và xác minh trạng thái sau khi kết nối lại.

[Hợp đồng HTTP](../../contracts/HTTP_API_CONTRACT.md) · [Bộ kiểm thử tích hợp](../../acceptance/README.md)
