# Intelligent Personal Finance Decision Support System — Data & ML Package (`N1–N4`)

Gói dữ liệu, đặc trưng nhân quả, huấn luyện/đánh giá mô hình (`F3` Dự báo chi tiêu 7 ngày & `F4` Phát hiện giao dịch bất thường bằng `IsolationForest`) và hợp đồng tích hợp cho dự án môn **Phát triển hệ thống thông minh**.

**Quy trình nhóm:** nhánh công việc → `develop` → `main`. Đọc
[hướng dẫn cộng tác](CONTRIBUTING.md) trước khi tạo nhánh hoặc PR;
[cấu hình GitHub dành cho Nhân](docs/contributing/github-settings.md) ghi các bước
bật bảo vệ nhánh và đổi nhánh mặc định. File cấu hình cần được chủ repo áp dụng.

**Bàn giao K1 cho backend/UI:** [hợp đồng HTTP và ERD](contracts/HTTP_API_CONTRACT.md)
và [OpenAPI](contracts/openapi.yaml) mô tả giao diện triển khai K2/K3. K2-01 đã có
health, login/me/logout và SQLite; K2-03 bổ sung nhập CSV nguyên tử. Xác nhận
giảng viên về dữ liệu mô phỏng tiếp tục theo dõi ở #6.
Hợp đồng 0.2.0 bổ sung kiểm tra feedback cũ, precision timestamp, lỗi/rate limit
đăng nhập và [manifest demo ba tài khoản](data/demo/k1_demo_manifest.json). Backend
seed và UI cùng dùng ngày gốc 21/08/2026 từ manifest; CSV demo 200 dòng giữ để thử
import. Lệnh tái lập snapshot ra thư mục mới nằm trong hợp đồng HTTP.

---

## Wireframe và giao diện mock D1

Xem [hướng dẫn chạy và rà soát Wireframe D1](frontend/README.md).

## Backend local K2-01/K2-03 — SQLite, đăng nhập và nhập CSV thật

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

OpenAPI runtime tại `/openapi.json` và `/docs` của nhánh #15 liệt kê **5 operation**:
health/auth và `POST /transactions/import`. Nhánh được phát triển song song từ
develop; CRUD #8/PR #34 và stats/ngân sách #9/PR #35 chờ review/tích hợp.
UI D1 hiện dùng mock; adapter HTTP thật thuộc #20.

Đăng nhập sai trả `401 INVALID_CREDENTIALS`; token thiếu/sai/hết hạn/thu hồi trả
`401 UNAUTHENTICATED`. Mỗi cửa sổ trượt 60 giây nhận tối đa 5 lượt/cặp ID–IP và
30 lượt/IP (tính cả thành công); vượt ngưỡng trả `429 RATE_LIMITED` và `Retry-After`.
Giới hạn dùng trong một tiến trình demo; restart xóa bộ đếm. Mật khẩu dùng scrypt
có salt riêng, session chỉ lưu hash token; không đưa token vào URL hoặc log.

Kiểm thử auth, tách owner ở lớp lưu trữ, migration, seed/rollback và bộ ML:

```powershell
python scripts/ci/run_tests.py
```

### Nhập CSV — bàn giao #15 cho Duy và Nhân

Đăng nhập lại nếu đã chạy logout. Mẫu canonical có bốn giao dịch, dùng ID riêng
để có thể thử trên DB đã seed:

```powershell
$session = Invoke-RestMethod "$apiUrl/auth/login" -Method Post -ContentType 'application/json' -Body $loginBody
$authHeaders = @{ Authorization = "Bearer $($session.access_token)" }
# curl.exe làm việc trên Windows PowerShell 5.1 và PowerShell 7
curl.exe --silent --show-error --fail-with-body --request POST "$apiUrl/transactions/import" --header "Authorization: Bearer $($session.access_token)" --form 'file=@contracts/samples/http_transactions_valid.csv;type=text/csv'
# Lặp lại lệnh trên: HTTP 422, accepted=0; không thêm hoặc ghi đè giao dịch
```

Không đặt `Content-Type` multipart bằng tay; curl cấp boundary phù hợp. Endpoint
chỉ nhận đúng một phần file tên `file`. Server xác thực trước khi đọc body, đếm
byte thực của file khi nhận và kiểm tra boundary kết thúc trước khi xử lý CSV.
Giới hạn là **5 MiB (5.242.880 byte, tính BOM)** và **10.000 dòng dữ liệu**, không
tính header. Upload chia chunk/không có Content-Length vẫn chịu cùng giới hạn.
File vượt byte được dừng đọc sớm; file lỗi không ghi một phần vào DB.

Quy tắc CSV theo [hợp đồng HTTP](contracts/HTTP_API_CONTRACT.md#5-csv-atomic-và-mapping-d1):

- UTF-8 hoặc UTF-8 BOM, phân cách phẩy; LF/CRLF đều được. Có thể quote dấu phẩy
  và dấu nháy trong ô; cấm newline trong ô để số dòng lỗi là dòng vật lý.
- Bắt buộc `transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer`;
  `user_id,note` tùy chọn, thứ tự cột tự do. Thiếu/thừa/lặp cột, rỗng, chỉ header,
  dòng trống giữa file hoặc sai số ô đều bị từ chối.
- Timestamp phải có `T`, timezone và tối đa sáu chữ số phần giây, chuẩn hóa UTC+7.
  Không cắt/làm tròn phần giây. Ngày/offset sai hoặc tràn miền datetime đều lỗi.
- Tiền dương nguyên VND tối đa 9.007.199.254.740.991; chấp nhận `80000`, `80000.0`,
  `80000.000`, không qua float. Không nhận dấu phân cách nghìn, ký hiệu tiền,
  khoa học hoặc phần lẻ khác 0. `1.000` có nghĩa một VND; không dùng nó để ghi 1.000 VND.
- Boolean chỉ `true/false/True/False`. Loại phải `income/expense`; danh mục canonical
  và cờ chuyển phải khớp nhau. Note thiếu/rỗng lưu null, tối đa 2.000 ký tự.
- Owner luôn từ Bearer session. `user_id` khác phiên (kể cả rỗng) chỉ tạo warning
  `USER_ID_IGNORED` ở đúng dòng. ID trùng xét theo owner của phiên, không theo file.
  Hai giao dịch cùng tiền/thời điểm nhưng khác ID vẫn là hai bản ghi hợp lệ.

Thành công trả HTTP 200:

```json
{"accepted":4,"errors":[],"warnings":[]}
```

Ví dụ một dòng 3 sai timestamp:

```json
{"accepted":0,"errors":[{"line":3,"field":"timestamp","code":"VALIDATION_ERROR","message":"timestamp requires timezone and at most six fractional digits"}],"warnings":[]}
```

Client dựa vào status/code/line/field, không phụ thuộc câu chữ message. Header/lỗi
toàn file dùng line=1; dữ liệu bắt đầu line=2. Lỗi được gom và sắp theo dòng/trường.

| Tình huống | HTTP / phản hồi |
|---|---|
| CSV hoặc multipart không hợp lệ; trùng nội file hoặc đã có trong DB | 422, CsvImportResult, accepted=0 |
| Constraint trùng phát sinh khi ghi đồng thời | 409, CsvImportResult, DUPLICATE_TRANSACTION, accepted=0 |
| Vượt dung lượng/số dòng | 413, ErrorResponse với CSV_TOO_LARGE |
| Phiên thiếu/sai/hết hạn/thu hồi | 401 UNAUTHENTICATED, WWW-Authenticate: Bearer |
| Lỗi DB khác | 500 INTERNAL_ERROR; không lộ chi tiết DB |

Đọc/kiểm tra trùng theo owner trước ghi, query chia nhóm để hỗ trợ 10.000 ID.
Ghi toàn bộ trong một SQLite transaction; lỗi ở dòng cuối cũng rollback các dòng
đã ghi trước đó. Không dùng REPLACE/IGNORE, không tự xóa hoặc ghi đè giao dịch.
Import giữ nguyên ngân sách, feedback, tracking_window và demo_context; lịch sử
nhập vào không tự được xác nhận là đầy đủ cho dự báo ML.

Mẫu nghiệm thu và kết quả kỳ vọng, được đối soát HTTP/SQLite trong
`tests/test_api_csv_import.py`:

| Mẫu | Số dòng / expected |
|---|---|
| [Canonical bốn dòng](contracts/samples/http_transactions_valid.csv) | accepted=4; thu 8.000.000, chi 750.000, chênh lệch 7.250.000; một chuyển nội bộ |
| [Canonical demo 200 dòng](contracts/samples/http_demo_transactions_200.csv) | accepted=200; thu 18.228.000, chi 16.643.000, chênh lệch 1.585.000; bảy chuyển nội bộ |
| Nhập lại hoặc file trộn mới/trùng | accepted=0, DB trước/sau giống nhau |
| Ba CSV D1 gốc trong frontend/data | Từ chối vì schema chưa canonical; giữ nguyên file để Duy thử mapping #20 |

Bản canonical 200 dòng là bản sao của `data/demo/demo_transactions_valid.csv`,
**chỉ đổi dấu cách giữa ngày/giờ thành T**, giữ nguyên giá trị và không sửa bản gốc.
Nhân review mapping tại #10; dữ liệu synthetic dùng cho demo kỹ thuật. Khi thử
trên DB đã seed, các ID của mẫu 200 dòng có thể đã tồn tại; dùng DB test riêng
để kiểm chứng accepted=200. API không tự đổi CSV D1 chỉ có ngày/transfer sang
canonical; người nhập cần xác nhận thời điểm và chiều chuyển trước.

Chạy test bằng Python 3.12/uv.lock (bao gồm python-multipart 0.0.34):

```powershell
uv sync --python 3.12 --frozen
uv run --frozen python -m pytest tests/test_api_csv_import.py -q
```

Nhánh #15 chứng minh API import trên SQLite thật. Luồng import → CRUD và thống kê
trên develop phải được nghiệm thu sau khi #34/#35 tích hợp; nối UI HTTP thật ở #20.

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
