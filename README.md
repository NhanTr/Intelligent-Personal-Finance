> **Bản SePay (hợp đồng HTTP 0.3.0):** Nhập tay tiền mặt và đồng bộ ngân hàng qua SePay, kèm ví/số dư. Xem [hướng dẫn chạy dữ liệu thật](docs/SEPAY.md). Các phần bàn giao cũ bên dưới phản ánh lịch sử dự án; CSV hiện chỉ dùng nội bộ cho seed/ML và xuất feedback.

# Intelligent Personal Finance Decision Support System — Data & ML Package (`N1–N4`)

Gói dữ liệu, đặc trưng nhân quả, huấn luyện/đánh giá mô hình (`F3` Dự báo chi tiêu cuối tháng & `F4` Phát hiện giao dịch bất thường bằng `IsolationForest`) và hợp đồng tích hợp cho dự án môn **Phát triển hệ thống thông minh**.

**Quy trình nhóm:** nhánh công việc → `develop` → `main`. Đọc
[hướng dẫn cộng tác](CONTRIBUTING.md) trước khi tạo nhánh hoặc PR;
[cấu hình GitHub dành cho Nhân](docs/contributing/github-settings.md) ghi các bước
bật bảo vệ nhánh và đổi nhánh mặc định. File cấu hình cần được chủ repo áp dụng.

**Bàn giao K1 cho backend/UI:** [hợp đồng HTTP và ERD](contracts/HTTP_API_CONTRACT.md)
và [OpenAPI](contracts/openapi.yaml) mô tả giao diện triển khai K2/K3. K2-01 đã có
health, login/me/logout và SQLite; K2-02 bổ sung danh mục, CRUD và lọc giao dịch.
K2-03 bổ sung nhập CSV nguyên tử; K2-04 thêm thống kê/ngân sách. K3 bổ sung API ML và feedback bền vững (#16). Xác nhận
giảng viên về dữ liệu mô phỏng tiếp tục theo dõi ở #6.
Hợp đồng 0.2.0 bổ sung kiểm tra feedback cũ, precision timestamp, lỗi/rate limit
đăng nhập và [manifest demo ba tài khoản](data/demo/k1_demo_manifest.json). Backend
seed và UI cùng dùng ngày gốc 21/08/2026 từ manifest; CSV demo 200 dòng giữ để thử
import. Lệnh tái lập snapshot ra thư mục mới nằm trong hợp đồng HTTP.

---

## Ứng dụng Sổ Mây bằng Flutter

Mở bản tích hợp Flutter Web hoặc Android theo [hướng dẫn chạy Flutter](mobile/README.md). Flutter gọi FastAPI để thực hiện F1–F5 trên SQLite và model hiện hành. Flutter là frontend duy nhất; xem [hồ sơ chuyển frontend](docs/flutter-migration.md) để tra cứu các bản trước.

## Backend local K2 — SQLite, đăng nhập, CRUD, SePay, thống kê và ngân sách

Tại thư mục gốc repo, chạy PowerShell:

```powershell
uv sync --python 3.12 --frozen
# Tùy chọn đổi DB; mặc định data/runtime/finance.sqlite3, tương đối với thư mục hiện tại
# $env:FINANCE_DB_PATH = 'D:\du-lieu-demo\finance.sqlite3'
uv run --frozen python -m finance_api init-db
uv run --frozen python -m finance_api seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --frozen python -m finance_api serve
```

Trên macOS/Linux (`bash`/`zsh`), chạy từ gốc repo với SQLite mới:

```bash
uv sync --python 3.12 --frozen
finance_db="$PWD/.cache/clean-demo/finance.sqlite3"
uv run --no-sync python -m finance_api --db-path "$finance_db" init-db
uv run --no-sync python -m finance_api --db-path "$finance_db" seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --no-sync python -m finance_api --db-path "$finance_db" serve
```

Server chạy tại `http://127.0.0.1:8000` với một worker, không tin proxy headers.
`init-db` chạy lại giữ nguyên dữ liệu. `seed-demo` chỉ nhận DB rỗng đã khởi tạo;
seed lại sẽ báo lỗi và giữ nguyên DB. Startup kiểm tra schema, không tự seed.
Để có demo độc lập, chọn một đường dẫn DB mới bằng `FINANCE_DB_PATH` hoặc
`python -m finance_api --db-path <đường-dẫn> init-db` (dùng cùng đường dẫn cho seed/serve).
DB và session lưu bền qua restart, phiên vẫn hết hạn tám giờ kể từ lúc login.

API 0.17.0 dùng SQLite phiên bản 11. Trước khi khởi động bản mới với DB cũ, chạy
`python -m finance_api --db-path <đường-dẫn> init-db`. Lệnh sao lưu DB trước khi nâng cấp,
giữ các bảng lịch sử đã có và kiểm tra các bảng, cột bắt buộc. DB mới chỉ tạo các bảng
của các bước khởi tạo còn hiệu lực. Cập nhật Flutter và API cùng lúc.

Nếu lệnh báo `Command failed`, kiểm tra theo các trường hợp sau.

- File DB chưa tồn tại: chạy `init-db` với đúng đường dẫn đã chọn.
- Thiếu bảng/cột hoặc sai version: thông báo chỉ rõ schema không tương thích;
  kiểm tra phiên bản ứng dụng/DB và bản sao lưu. Lệnh không tự xóa dữ liệu hoặc
  vá một schema bị hỏng.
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

OpenAPI runtime tại `/openapi.json` và `/docs` liệt kê các operation hiện hành:
health/auth, danh mục/CRUD, ví/số dư/SePay và thống kê/ngân sách/ML/feedback.
Backend tích hợp #8, #15, #9 và #16. Flutter dùng các API này cho F1–F5.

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
feedback thực đã có ở #16; kiểm thử K3 xác minh lưu, gửi lặp, chống phản hồi cũ,
export và bảo toàn/xóa nhãn trên SQLite thật.

Đăng nhập sai trả `401 INVALID_CREDENTIALS`; token thiếu/sai/hết hạn/thu hồi trả
`401 UNAUTHENTICATED`. Mỗi cửa sổ trượt 60 giây nhận tối đa 5 lượt/cặp ID–IP và
30 lượt/IP (tính cả thành công); vượt ngưỡng trả `429 RATE_LIMITED` và `Retry-After`.
Giới hạn dùng trong một tiến trình demo; restart xóa bộ đếm. Mật khẩu dùng scrypt
có salt riêng, session chỉ lưu hash token; không đưa token vào URL hoặc log.

Kiểm thử auth, tách owner ở lớp lưu trữ, migration, seed/rollback và bộ ML:

```powershell
python scripts/ci/run_tests.py
```

### Hai nguồn giao dịch

Nhập tay cho tiền mặt; ngân hàng tự đồng bộ qua SePay. Tính năng nhập giao dịch CSV đã được gỡ. Xem [thiết lập SePay, tài khoản cá nhân, số dư và tunnel](docs/SEPAY.md).

### Thống kê và ngân sách — bàn giao #9 cho Duy

Đăng nhập lại nếu đã chạy logout, dùng session của tài khoản cần xem:

```powershell
$session = Invoke-RestMethod "$apiUrl/auth/login" -Method Post -ContentType 'application/json' -Body $loginBody
$authHeaders = @{ Authorization = "Bearer $($session.access_token)" }
Invoke-RestMethod "$apiUrl/stats" -Headers $authHeaders | ConvertTo-Json -Depth 8
Invoke-RestMethod "$apiUrl/stats?start_date=2026-08-01&end_date=2026-08-21" -Headers $authHeaders | ConvertTo-Json -Depth 8
Invoke-RestMethod "$apiUrl/budget" -Headers $authHeaders | ConvertTo-Json -Depth 4
$budgetBody = @{
  monthly_income_vnd = 8000000
  essential_expense_vnd = 4000000
  discretionary_expense_vnd = 3000000
  target_vnd = 12000000
  current_savings_vnd = 2000000
} | ConvertTo-Json
Invoke-RestMethod "$apiUrl/budget" -Method Put -Headers $authHeaders -ContentType 'application/json' -Body $budgetBody | ConvertTo-Json -Depth 4
```

`/stats` chỉ nhận cặp `start_date`/`end_date`, bao gồm hai đầu theo UTC+7.
Bỏ cả hai lấy từ ngày giao dịch đầu đến cuối của user, kể cả thu/chuyển nội bộ.
Thiếu một đầu, ngày sai/đảo kỳ, query ngoài contract hoặc kỳ trước vượt miền ngày
trả `422 VALIDATION_ERROR`. Owner lấy từ Bearer session; không gửi `user_id`.
Thiếu/sai/hết hạn/thu hồi session trả `401 UNAUTHENTICATED`. Các response thành
công có `Cache-Control: no-store`; lỗi dịch vụ dùng envelope chung, không lộ DB.

Response `StatsResult` theo [OpenAPI](contracts/openapi.yaml):

- `totals.income_vnd`, `expense_vnd`, `balance_vnd` là số nguyên VND. Chênh lệch
  bằng thu trừ chi trong kỳ; chuyển nội bộ bị loại khỏi cả thu và chi.
- `categories` chỉ gồm các danh mục có chi trong kỳ, sắp theo mã. `share` là tỷ lệ
  từ 0–1; dùng nhãn từ `/categories` sau khi #8 tích hợp, không gửi nhãn làm mã API.
- `weeks` gồm đủ tuần ISO thứ Hai–Chủ nhật giao với kỳ, sắp tăng dần, tuần rỗng có
  tổng 0. `week_start_date` là thứ Hai kể cả nằm trước ngày bắt đầu; chỉ cộng phần
  giao với kỳ. Tổng các tuần/danh mục khớp tổng kỳ.
- `comparison` dùng kỳ liền trước **cùng số ngày**. `change_percent` là phần trăm
  tăng/giảm chi; trước >0 có `comparable`, trước=0 có phần trăm null và trạng thái
  `new_spending` hoặc `no_previous_spending`. So sánh danh mục dùng hợp hai kỳ;
  `is_strong_increase` chỉ đúng khi trước >0 và tăng ít nhất 20%.
- Chưa có giao dịch và không truyền kỳ: `period` có hai ngày null, tổng 0,
  `categories`/`weeks` rỗng, `comparison=null`. Truyền kỳ rỗng vẫn trả kỳ đã chọn,
  các tuần 0 và so sánh kỳ trước; đây là thống kê trên dữ liệu đã ghi nhận.

Dashboard mock còn có biểu đồ so sánh tuần/tháng theo lịch. Khi nối #20, gọi
`/stats` cho từng kỳ lịch tương ứng để lấy đủ thu/chi; không thay thế bằng
`comparison` của khoảng tùy chọn hoặc tự xem đây là kết quả ML.

`GET /budget` chưa lưu trả `{"status":"not_configured","budget":null}`.
`PUT /budget` bắt buộc đủ năm số nguyên không âm, tối đa 9.007.199.254.740.991;
không nhận boolean/float/chuỗi/null, trường lạ, `user_id` hoặc `updated_at`.
Lưu/đọc thành công trả `{"status":"configured","budget":{...}}`, trong đó budget
có đúng năm giá trị, owner và `updated_at` do server cấp theo UTC+7. PUT thay toàn
bộ, lưu nguyên tử và giữ qua restart. Chi vượt thu, mục tiêu 0 và đã có đủ mục
tiêu đều là giả định hợp lệ. Lưu budget không tạo giao dịch, không tự đổi số liệu
thống kê một kỳ thành giả định tháng. UI tiếp tục tính ba kịch bản theo F5.

Bộ đối soát cố định [CSV canonical mẫu Duy](contracts/samples/http_stats_duy.csv)
dùng cùng bộ bảy giao dịch với `qa/fixtures/manual_transactions.json`; chuyển nội bộ
được lưu `type=expense`, `category=transfer`, cờ true. Fixture dùng DB tạm riêng
và được kiểm chứng qua HTTP trong `tests/test_api_stats_budget.py`:

| Phạm vi | Expected = actual trong kiểm thử |
|---|---|
| Toàn bộ 01–13/11/2026 | Thu 8.000.000; chi 750.000; chênh lệch 7.250.000 VND |
| Danh mục | food 300.000/40%; shopping 300.000/40%; transport 150.000/20% |
| Tuần bắt đầu 26/10, 02/11, 09/11 | Thu/chi: 8.000.000/0; 0/170.000; 0/580.000 |
| Kỳ 09–15/11 so với 02–08/11 | 580.000 so với 170.000; tăng khoảng 241,17647% |
| Danh mục giữa hai kỳ trên | food tăng 50%; transport tăng 100%; shopping new_spending |
| Kéo dài đến 22/11 | Có tuần 16/11 thu/chi 0 |
| Budget ví dụ trên → hàm F5 của Duy | Giữ nguyên/giảm 10%/giảm 20%: 10/8/7 tháng |

Chạy lại bằng Python 3.12 đã khóa phụ thuộc:

```powershell
uv run --python 3.12 --frozen python -m pytest tests/test_api_stats_budget.py -q
```

CSV này là fixture để tái lập kiểm thử và bàn giao, không tự được seed vào DB demo
tháng 08. Có thể tạo từng giao dịch bằng JSON API trên DB kiểm thử riêng.
Luồng nhập tay/CRUD → thống kê có kiểm thử tích hợp HTTP/SQLite; UI HTTP thật thuộc #20.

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

## 2. Mô hình đang dùng và quy trình đánh giá

| Chức năng | Phiên bản mặc định | Tệp cấu hình |
|---|---|---|
| Phân loại thu chi | `svm-demo-v2` | `artifacts/categorization/active.json` |
| Dự báo cuối tháng | `month-v1.0.0` | `artifacts/month_outlook/active.json` |
| Cảnh báo bất thường | `v1.1.0` | `artifacts/models/active.json` |

Từ API `0.16.0`, tài khoản cá nhân và demo chỉ dùng dự báo cuối tháng. Các khoản đến hạn trong bảy ngày vẫn được liệt kê theo lịch.
Bảng `forecast_log` giữ dữ liệu cũ. Ứng dụng không ghi thêm dự báo tuần.

### Đánh giá trên dữ liệu mô phỏng

Thực hiện trong bản sao thử nghiệm. Bước huấn luyện bên dưới thay đổi mô hình cảnh báo đang kích hoạt sang bản synthetic. Để dùng ứng dụng với các phiên bản mặc định, bỏ qua quy trình này.

```bash
# Bước 1: Sinh dữ liệu mô phỏng đa người dùng VND (seed=42) + CSV demo cho Khoa & Duy
uv run python scripts/generate_data.py

# Bước 2 (Tùy chọn): Chuẩn hóa dataset Kaggle nếu đã tải data/raw/daily_household_transactions.csv
uv run python scripts/prepare_public_data.py

# Bước 3: Xuất báo cáo EDA & biểu đồ vào docs/eda_report.md và artifacts/synthetic/figures/
uv run python scripts/run_eda.py --dataset synthetic

# Bước 4: Huấn luyện F4 (IsolationForest) trên dữ liệu mô phỏng
uv run python scripts/train.py --dataset synthetic --version v1.0.0

# Bước 5: Đánh giá Validation, Benchmark bất thường mô phỏng, Độ trễ <=3s & cập nhật Model Card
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

## K3 — API dự báo, cảnh báo và feedback thật

Backend nạp bundle một lần khi khởi động. Mặc định dùng
`artifacts/models/active.json`; có thể chọn bundle tin cậy khác trước khi chạy:

```powershell
$env:FINANCE_MODEL_POINTER = "artifacts/models/active.json"
uv run --python 3.12 --frozen python -m finance_api serve
```

Đổi pointer cần restart. Bundle thiếu/hỏng hoặc không suy luận được chuyển sang
`model_unavailable` F4 (dự báo tháng có tệp mô hình riêng); auth/CRUD/SePay/stats/budget vẫn hoạt động.
Log server ghi version và nguyên nhân fallback; không train/promote trong request.
`/health` giữ nguyên schema 0.2.0. DB schema v1 đã có bảng feedback nên không cần migration.

Ví dụ PowerShell dưới đây tạo phiên đăng nhập riêng:

```powershell
$base = "http://127.0.0.1:8000"
$loginBody = @{ user_id = "user_001"; password = "demo" } | ConvertTo-Json
$session = Invoke-RestMethod "$base/auth/login" -Method Post -ContentType "application/json" -Body $loginBody
$headers = @{ Authorization = "Bearer $($session.access_token)" }
$me = Invoke-RestMethod "$base/auth/me" -Headers $headers
$forecast = Invoke-RestMethod "$base/forecast/month" -Headers $headers
$batch = Invoke-RestMethod "$base/anomalies" -Headers $headers
$alert = $batch.items | Where-Object is_anomaly | Select-Object -First 1
if ($null -ne $alert) {
    $id = [Uri]::EscapeDataString($alert.transaction_id)
    $detail = Invoke-WebRequest "$base/anomalies?transaction_id=$id" -Headers $headers
    $scored = $detail.Content | ConvertFrom-Json
    $body = @{
        is_confirmed_anomaly = $true
        model_version = $scored.model_version
        transaction_fingerprint = [string](@($detail.Headers["Transaction-Fingerprint"])[0])
    } | ConvertTo-Json
    Invoke-RestMethod "$base/anomalies/$id/feedback" -Method Post -Headers $headers -ContentType "application/json" -Body $body
}
Invoke-WebRequest "$base/feedback/export" -Headers $headers -OutFile "feedback.csv"
Invoke-RestMethod "$base/auth/logout" -Method Post -Headers $headers
```

F3 trả tổng chi dự kiến **cả tháng** bằng VND (giữa, thấp, cao) và khả năng vượt ngân sách. Tài khoản demo
lấy 21/08/2026 làm "hôm nay"; tài khoản khác dùng hôm nay Việt Nam. Chưa có tháng nào ghi đủ từ ngày 1 thì trả
`short_history` và `expected` null. Import/CRUD không tự xác nhận lịch sử.

F4 dùng toàn bộ lịch sử riêng của user để tính đặc trưng nhân quả, rồi mới lọc
ID. User mới có giao dịch vẫn dùng thống kê nền đã học. Điểm không phải xác suất
gian lận; hệ thống không tự chặn/xóa giao dịch. UI hiển thị nguyên disclaimer/lý do.

UI phải mở **đúng một ID** trước khi xác nhận, giữ `Transaction-Fingerprint`
cùng `model_version`. Danh sách/nhiều ID hoặc model thiếu không có fingerprint.
POST feedback nhận đúng ba trường trong ví dụ, owner và thời gian UTC+7 do server cấp.

| Kết quả | UI cần xử lý |
|---|---|
| 200 feedback | Đã lưu SQLite; gửi lại cùng lựa chọn giữ `created_at`, đổi lựa chọn cập nhật thời gian |
| 404 NOT_FOUND | Không có giao dịch trong phạm vi user |
| 409 MODEL_VERSION_CONFLICT | Tải lại cảnh báo/version |
| 409 STALE_TRANSACTION | Giao dịch đã đổi; tải lại và yêu cầu người dùng xác nhận mới |
| 409 NOT_AN_ALERT | Giao dịch hiện không phải cảnh báo |
| 503 MODEL_UNAVAILABLE | Chưa thể xác nhận cảnh báo; không hiển thị đã lưu |

Export UTF-8 chỉ của user phiên, gồm cả version cũ còn hợp lệ, đúng thứ tự năm cột:
`transaction_id,user_id,is_confirmed_anomaly,model_version,created_at`.
Boolean `true/false`; chưa có dữ liệu thì chỉ có header. Nhân đọc bằng
`FeedbackRecord`/CSV reader hiện có; **trước retrain nhiều user**, #18 phải ánh xạ
cả giao dịch và feedback từ cặp `(user_id, transaction_id)` theo contract để tránh
ghép chéo ID. Việc export không tự chạy retrain hoặc mở tập ML test cuối kỳ.

```powershell
uv run --python 3.12 --frozen python -m pytest tests/test_api_ml.py tests/test_api_ml_runtime.py -q
```

## 4. Tài liệu & Hồ sơ Bàn giao chính

- `docs/data_dictionary.md` — Từ điển dữ liệu và đặc trưng.
- `docs/eda_report.md` — Báo cáo EDA tách riêng 2 luồng `synthetic` và `real_public`.
- `docs/SMART_FORECAST.md` — Mô hình dự báo 7 ngày v3 (đã gỡ, chỉ giữ tài liệu lịch sử): phương pháp, số đo và giới hạn.
- `docs/issue-29/README.md` — Hồ sơ bảo vệ: bảng tiêu chí, kịch bản, hỏi đáp, nội dung slide và chương báo cáo.
- `docs/model_card.md` — Model Card cập nhật trực tiếp từ kết quả thực đo.
- `contracts/ML_INTEGRATION_CONTRACT.md` & `contracts/samples/` — Hợp đồng tích hợp FastAPI/Flutter và JSON mẫu.
- `notebooks/finance_ml_colab.ipynb` — Notebook Google Colab mỏng dùng chung mã nguồn `src/finance_ml`.
