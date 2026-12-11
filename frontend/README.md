# Sổ Mây · Hồ sơ Streamlit D1 và bản tích hợp trước Flutter

Chạy bản hiện hành theo [hướng dẫn Flutter](../mobile/README.md). Tài liệu dưới đây giải thích cách tái lập các minh chứng đã thu từ ứng dụng Streamlit theo SHA của chúng.

## Ứng dụng nối HTTP thật

Tại thư mục gốc, dùng Python 3.12 và bộ phụ thuộc khóa:

```powershell
uv sync --python 3.12 --frozen --extra ui
uv run --python 3.12 --frozen --extra ui python -m finance_api init-db
uv run --python 3.12 --frozen --extra ui python -m finance_api seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --python 3.12 --frozen --extra ui python -m finance_api serve
```

Chỉ seed một DB mới đã khởi tạo; lệnh không ghi đè DB có dữ liệu. Mở PowerShell thứ hai tại thư mục gốc:

```powershell
$env:FINANCE_API_BASE_URL = "http://127.0.0.1:8000"
uv run --python 3.12 --frozen --extra ui python -m streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501
```

Vào http://127.0.0.1:8501, chọn U001/U002/U003 và mật khẩu `demo`. Bản tích hợp gọi API có Bearer token riêng theo phiên; backend gán owner. CRUD/lọc/phân trang và CSV canonical dùng SQLite thật. Mất kết nối hiển thị lỗi; thao tác ghi không tự gửi lại. CSV cũ của D1 chỉ có ngày cần bổ sung timestamp có giờ/múi giờ và chiều chuyển nội bộ trước khi dùng.

Dashboard lấy thống kê, tuần và hai kỳ cùng số ngày từ `/stats`; chênh lệch là thu trừ chi trong kỳ. Trang Tiết kiệm đọc/lưu năm giả định qua `/budget`, tính ba kịch bản 0%/10%/20% bằng Decimal. Các số tháng chỉ xuất hiện từ giả định đã được API xác nhận lưu; tài khoản chưa cấu hình được ghi rõ. Dự báo 7 ngày không được đổi thành giả định tháng.

Dự báo lấy ngày demo từ `/auth/me` (21/08/2026, khoảng 22–28/08). Model thiếu dùng baseline khi đủ lịch sử; không đủ lịch sử hiển thị trạng thái riêng. Cảnh báo dùng lịch sử cùng tài khoản. Chọn cảnh báo → Mở / tải lại chi tiết → Đúng hoặc Sai. Khi snapshot/version đổi, UI yêu cầu tải lại và xác nhận mới; chỉ báo đã lưu sau khi API xác nhận. CSV feedback tải từ backend, có đúng năm trường theo contract. Mất model không chặn thu chi.

Kiểm chứng xuyên suốt và hướng dẫn lưu bằng chứng: [bộ nghiệm thu #22](../acceptance/README.md).

Các hướng dẫn phía dưới dành riêng cho wireframe mock D1 ở cổng 8502.

## Cài lần đầu

Mở PowerShell tại thư mục gốc `Intelligent-Personal-Finance`. Cần có Python 3.12. Nếu đã có `.venv`, bỏ qua lệnh tạo môi trường.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r frontend\requirements.txt -c requirements-ml.txt
```

## Chạy và chọn màn

Nếu [127.0.0.1:8502](http://127.0.0.1:8502) đã mở được thì vào thẳng. Khi chưa chạy app, mở PowerShell tại thư mục gốc và chạy:

```powershell
cd frontend
..\.venv\Scripts\python.exe -m streamlit run .\wireframe_d1.py --server.address 127.0.0.1 --server.port 8502
```

Giữ PowerShell mở. Vào [127.0.0.1:8502](http://127.0.0.1:8502) và kiểm tra tab có tên **Sổ Mây · Wireframe D1**. Chọn `U001`, nhập mật khẩu `demo` và bấm **Vào không gian tài chính**.

Chọn màn ở thanh bên trái, ngay trong tab đang mở. Nếu thanh bên đang ẩn, bấm `»` ở góc trên bên trái.

- **Nghiệp vụ** — Dashboard, Thu chi. Muốn nhập CSV, vào **Thu chi → Thêm giao dịch hoặc nhập CSV → Nhập CSV**.
- **Thông minh** — Dự báo, Cảnh báo, Tiết kiệm.

## Rà soát

Nhân mở [phiếu bàn giao D1](docs/00-ban-giao-d1.md) để đối chiếu năm luồng, thử CSV và ghi góp ý. Đây là bản mock dùng dữ liệu giả lập trong phiên.
