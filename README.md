# Intelligent Personal Finance Decision Support System — Data & ML Package (`N1–N4`)

Gói dữ liệu, đặc trưng nhân quả, huấn luyện/đánh giá mô hình (`F3` Dự báo chi tiêu 7 ngày & `F4` Phát hiện giao dịch bất thường bằng `IsolationForest`) và hợp đồng tích hợp cho dự án môn **Phát triển hệ thống thông minh**.

**Quy trình nhóm:** nhánh công việc → `develop` → `main`. Đọc
[hướng dẫn cộng tác](CONTRIBUTING.md) trước khi tạo nhánh hoặc PR;
[cấu hình GitHub dành cho Nhân](docs/contributing/github-settings.md) ghi các bước
bật bảo vệ nhánh và đổi nhánh mặc định. File cấu hình cần được chủ repo áp dụng.

**Bàn giao K1 cho backend/UI:** [hợp đồng HTTP và ERD](contracts/HTTP_API_CONTRACT.md)
và [OpenAPI](contracts/openapi.yaml) mô tả giao diện triển khai K2/K3. K2-01 đã có
health, login/me/logout và SQLite; K2-02 bổ sung danh mục, CRUD và lọc giao dịch.
API CSV, thống kê và ML tiếp tục theo các issue sau. Xác nhận
giảng viên về dữ liệu mô phỏng tiếp tục theo dõi ở #6.
Hợp đồng 0.2.0 bổ sung kiểm tra feedback cũ, precision timestamp, lỗi/rate limit
đăng nhập và [manifest demo ba tài khoản](data/demo/k1_demo_manifest.json). Backend
seed và UI cùng dùng ngày gốc 21/08/2026 từ manifest; CSV demo 200 dòng giữ để thử
import. Lệnh tái lập snapshot ra thư mục mới nằm trong hợp đồng HTTP.

---

## Wireframe và giao diện mock D1

Xem [hướng dẫn chạy và rà soát Wireframe D1](frontend/README.md).

## Backend local K2-01/K2-02 — SQLite, đăng nhập và CRUD thật

Tại thư mục gốc repo, chạy PowerShell:

```powershell
uv sync --python 3.12 --frozen
# Tùy chọn đổi DB; mặc định data/runtime/finance.sqlite3, tương đối với thư mục hiện tại
# $env:FINANCE_DB_PATH = 'D:\du-lieu-demo\finance.sqlite3'
uv run --frozen python -m finance_api init-db
uv run --frozen python -m finance_api seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --frozen python -m finance_api serve
```

Server chạy tại `http://127.0.0.1:8000` với một worker, không tin proxy headers.
`init-db` chạy lại giữ nguyên dữ liệu. `seed-demo` chỉ nhận DB rỗng đã khởi tạo;
seed lại sẽ báo lỗi và giữ nguyên DB. Startup kiểm tra schema, không tự seed.
Để có demo độc lập, chọn một đường dẫn DB mới bằng `FINANCE_DB_PATH` hoặc
`python -m finance_api --db-path <đường-dẫn> init-db` (dùng cùng đường dẫn cho seed/serve).
DB và session lưu bền qua restart, phiên vẫn hết hạn tám giờ kể từ lúc login.

Startup và `init-db` kiểm tra version, đủ năm bảng và tất cả cột schema v1,
kể cả các cột metadata demo nullable. Cách xử lý khi lệnh báo `Command failed`:

- File DB chưa tồn tại: chạy `init-db` với đúng đường dẫn đã chọn.
- Thiếu bảng/cột hoặc sai version: thông báo chỉ rõ schema không tương thích;
  kiểm tra phiên bản ứng dụng/DB và bản sao lưu. Lệnh không tự vá hay xóa DB cũ.
- File sai định dạng, DB bị khóa hoặc không có quyền truy cập: thông báo giữ
  nguyên nhân và mã lỗi SQLite (hoặc lỗi hệ điều hành); xử lý nguyên nhân đó.
- CSV seed lỗi cú pháp: thông báo ghi dòng vật lý parser đang đọc, thoát mã 1,
  không in traceback và không ghi dữ liệu. Kiểm tra header/dấu ngoặc kép của
  snapshot cùng manifest; trường CSV nhiều dòng đúng cú pháp vẫn được hỗ trợ.

Seed tin cậy kiểm tra hash/schema/count/khoảng ngày của snapshot rồi ghi nguyên tử
ba tài khoản `user_001`, `user_002`, `user_003` với mật khẩu demo `demo` và lần lượt
388/389/414 giao dịch. Snapshot synthetic chỉ phục vụ demo kỹ thuật; không phải
bằng chứng đánh giá độc lập. Metadata lịch sử lấy từ manifest, không suy từ ngày tạo tài khoản.

Mở PowerShell thứ hai để kiểm tra HTTP thật:

```powershell
$apiUrl = 'http://127.0.0.1:8000'
Invoke-RestMethod "$apiUrl/health"
$loginBody = @{ user_id = 'user_001'; password = 'demo' } | ConvertTo-Json
$session = Invoke-RestMethod "$apiUrl/auth/login" -Method Post -ContentType 'application/json' -Body $loginBody
$session.user | ConvertTo-Json -Depth 4
$authHeaders = @{ Authorization = "Bearer $($session.access_token)" }
Invoke-RestMethod "$apiUrl/auth/me" -Headers $authHeaders
Invoke-WebRequest "$apiUrl/auth/logout" -Method Post -Headers $authHeaders -UseBasicParsing
```

Login và `/auth/me` trả user có `tracking_window` 01/01–21/08/2026 và
`demo_context.forecast_as_of_date = 2026-08-21`. Duy dùng metadata này khi nối
adapter dự báo ở đầu việc UI tiếp theo. User không seed demo nhận `demo_context: null`.
JSON `user` nhận từ smoke test HTTP thật ngày 02/12/2026 (token đã bỏ khỏi minh chứng):

```json
{
  "user_id": "user_001",
  "tracking_window": { "start_date": "2026-01-01", "end_date": "2026-08-21" },
  "demo_context": {
    "dataset_id": "k1_synthetic_three_users",
    "dataset_version": "1.0.0",
    "forecast_as_of_date": "2026-08-21"
  }
}
```

OpenAPI runtime tại `/openapi.json` và `/docs` liệt kê **10 operation đã triển khai**:
bốn operation health/auth và sáu operation danh mục/CRUD bên dưới. UI D1 hiện vẫn
dùng mock; Duy nối HTTP thật ở #20. CSV #15, stats/ngân sách #9 và ML #16 chưa có API runtime.

### CRUD và lọc giao dịch — bàn giao #8 cho Duy

Trong cùng PowerShell, đăng nhập lại nếu đã chạy logout ở ví dụ trên rồi thử CRUD:

```powershell
$session = Invoke-RestMethod "$apiUrl/auth/login" -Method Post -ContentType 'application/json' -Body $loginBody
$authHeaders = @{ Authorization = "Bearer $($session.access_token)" }
Invoke-RestMethod "$apiUrl/categories" -Headers $authHeaders
$transactionBody = @{
  transaction_id = 'http_crud_demo_001'
  timestamp = '2026-08-21T12:00:00+07:00'
  type = 'expense'
  amount_vnd = 500000
  category = 'food'
  is_internal_transfer = $false
  note = 'Chi tieu demo'
} | ConvertTo-Json
Invoke-RestMethod "$apiUrl/transactions" -Method Post -Headers $authHeaders -ContentType 'application/json' -Body $transactionBody
Invoke-RestMethod "$apiUrl/transactions/http_crud_demo_001" -Headers $authHeaders
Invoke-RestMethod "$apiUrl/transactions?start_date=2026-08-21&end_date=2026-08-21&type=expense&category=food&limit=50&offset=0" -Headers $authHeaders
$patchBody = @{ note = 'Da kiem tra' } | ConvertTo-Json
Invoke-RestMethod "$apiUrl/transactions/http_crud_demo_001" -Method Patch -Headers $authHeaders -ContentType 'application/json' -Body $patchBody
Invoke-WebRequest "$apiUrl/transactions/http_crud_demo_001" -Method Delete -Headers $authHeaders -UseBasicParsing
```

POST trả `201`, header `Location: /transactions/http_crud_demo_001` và JSON:

```json
{
  "transaction_id": "http_crud_demo_001",
  "timestamp": "2026-08-21T12:00:00.000000+07:00",
  "type": "expense",
  "amount_vnd": 500000,
  "category": "food",
  "is_internal_transfer": false,
  "note": "Chi tieu demo",
  "user_id": "user_001"
}
```

Danh sách trả `{items,total,limit,offset}`; lọc ngày bao gồm hai đầu theo UTC+7,
sắp timestamp giảm dần rồi transaction_id tăng dần. `total` là số bản ghi thỏa
bộ lọc trước phân trang, cùng snapshot với `items`; mặc định limit=50/offset=0,
limit từ 1–100. `/categories` trả đủ 12 mã cùng nhãn Việt và cờ thiết yếu.

Server lấy owner từ phiên. Request JSON không nhận user_id; PATCH không đổi ID/owner,
phải có ít nhất một trường và chỉ note được null. Tiền phải là số nguyên VND dương,
không nhận chuỗi/boolean/float. Timestamp có timezone và tối đa sáu chữ số phần giây;
chuẩn hóa UTC+7. Danh mục transfer và cờ is_internal_transfer phải đi cùng nhau.
Thêm/sửa/xóa giao dịch không tự xác nhận hoặc kéo dài tracking_window.

Các tình huống để Duy nối client:

| Tình huống | HTTP / mã lỗi |
|---|---|
| Tiền 0, timestamp sai, PATCH rỗng, trường lạ hoặc lọc sai | 422 VALIDATION_ERROR |
| Tạo lại cùng transaction_id của chính tài khoản | 409 DUPLICATE_TRANSACTION |
| GET/PATCH/DELETE ID không tồn tại hoặc của tài khoản khác | Cùng 404 NOT_FOUND |
| Phiên thiếu/sai/hết hạn/thu hồi | 401 UNAUTHENTICATED |
| DELETE thành công | 204, body rỗng |

Ví dụ tiền không hợp lệ: `{"error":{"code":"VALIDATION_ERROR","message":"Dữ liệu không hợp lệ.","details":[{"field":"amount_vnd","message":"Trường không hợp lệ."}]}}`.
Client dùng status/code để xử lý, không phụ thuộc câu chữ message. Hai tài khoản
có thể dùng cùng transaction_id; đọc/sửa/xóa chỉ tác động owner của phiên.
Bộ tham chiếu cho form/adapter là [CSV canonical](contracts/samples/http_transactions_valid.csv):
có thể gửi từng dòng bằng POST với các trường JSON cùng tên; API nhập cả file
được triển khai riêng ở #15.

PATCH đổi nội dung chấm điểm xóa feedback của giao dịch ở mọi model version trong
cùng transaction SQLite. Sửa note, giá trị không đổi hoặc timezone tương đương
giữ feedback. DELETE cascade xóa feedback; lỗi ghi rollback toàn bộ. API gửi
feedback thực sẽ được triển khai ở #16; kiểm thử #8 dùng fixture feedback để
xác minh việc bảo toàn/xóa nhãn trên SQLite thật.

Đăng nhập sai trả `401 INVALID_CREDENTIALS`; token thiếu/sai/hết hạn/thu hồi trả
`401 UNAUTHENTICATED`. Mỗi cửa sổ trượt 60 giây nhận tối đa 5 lượt/cặp ID–IP và
30 lượt/IP (tính cả thành công); vượt ngưỡng trả `429 RATE_LIMITED` và `Retry-After`.
Giới hạn dùng trong một tiến trình demo; restart xóa bộ đếm. Mật khẩu dùng scrypt
có salt riêng, session chỉ lưu hash token; không đưa token vào URL hoặc log.

Kiểm thử auth, tách owner ở lớp lưu trữ, migration, seed/rollback và bộ ML:

```powershell
python scripts/ci/run_tests.py
```

---

## 1. Yêu cầu Hệ thống & Cài đặt trên Môi trường Sạch (`M4`)

- **Python:** `3.12`
- **Quản lý gói:** `uv` (hoặc `pip` với `requirements-ml.txt`)

```bash
# Cài đặt môi trường khóa phiên bản 100% từ uv.lock
uv sync --python 3.12 --frozen

# Chạy toàn bộ kiểm thử tự động (schema, chống rò rỉ dữ liệu, đặc trưng nhân quả, mô hình, contract)
uv run pytest -v
```

---

## 2. Quy trình Tái lập Toàn bộ Kết quả (Validation Ready — Giữ khóa Test theo `2A`)

```bash
# Bước 1: Sinh dữ liệu mô phỏng đa người dùng VND (seed=42) + CSV demo cho Khoa & Duy
uv run python scripts/generate_data.py

# Bước 2 (Tùy chọn): Chuẩn hóa dataset Kaggle nếu đã tải data/raw/daily_household_transactions.csv
uv run python scripts/prepare_public_data.py

# Bước 3: Xuất báo cáo EDA & biểu đồ vào docs/eda_report.md và artifacts/synthetic/figures/
uv run python scripts/run_eda.py --dataset synthetic

# Bước 4: Huấn luyện F3 (Baseline, LinearRegression, RandomForestRegressor) & F4 (IsolationForest)
uv run python scripts/train.py --dataset synthetic --version v1.0.0

# Bước 5: Đánh giá Validation, Rolling CV, Benchmark bất thường mô phỏng, Độ trễ <=3s & cập nhật Model Card
uv run python scripts/evaluate.py --dataset synthetic

# Bước 6: Đóng gói Notebook mỏng & gói mã nguồn cho Google Colab
uv run python scripts/build_colab_notebook.py
```

---

## 3. Mở khóa Tập Test Đúng 1 Lần Duy nhất (Sau khi chốt cấu hình với Khoa)

Tập `test` mặc định bị khóa bởi `TestLockGuard` để ngăn tối ưu tham số dựa trên tập kiểm tra cuối. Chỉ chạy lệnh dưới đây **1 lần duy nhất** khi cấu hình đã khóa:

```bash
uv run python scripts/evaluate.py \
  --dataset synthetic \
  --unlock-test \
  --reason "Khóa cấu hình cuối kỳ cùng Khoa và mở tập test lần đầu"
```

Lệnh này ghi dấu vết kiểm toán vào `artifacts/synthetic/metrics/test_evaluation_lock.json`, xuất `test_metrics.json`, `anomaly_manual_review_test.csv` và tự động cập nhật `docs/model_card.md`.

---

## 4. Tài liệu & Hồ sơ Bàn giao chính

- `docs/data_dictionary.md` — Từ điển dữ liệu và đặc trưng.
- `docs/eda_report.md` — Báo cáo EDA tách riêng 2 luồng `synthetic` và `real_public`.
- `docs/model_card.md` — Model Card cập nhật trực tiếp từ kết quả thực đo.
- `contracts/ML_INTEGRATION_CONTRACT.md` & `contracts/samples/` — Hợp đồng tích hợp FastAPI/Streamlit & JSON mẫu.
- `notebooks/finance_ml_colab.ipynb` — Notebook Google Colab mỏng dùng chung mã nguồn `src/finance_ml`.
