# Intelligent Personal Finance Decision Support System — Data & ML Package (`N1–N4`)

Gói dữ liệu, đặc trưng nhân quả, huấn luyện/đánh giá mô hình (`F3` Dự báo chi tiêu 7 ngày & `F4` Phát hiện giao dịch bất thường bằng `IsolationForest`) và hợp đồng tích hợp cho dự án môn **Phát triển hệ thống thông minh**.

**Quy trình nhóm:** nhánh công việc → `develop` → `main`. Đọc
[hướng dẫn cộng tác](CONTRIBUTING.md) trước khi tạo nhánh hoặc PR;
[cấu hình GitHub dành cho Nhân](docs/contributing/github-settings.md) ghi các bước
bật bảo vệ nhánh và đổi nhánh mặc định. File cấu hình cần được chủ repo áp dụng.

**Bàn giao K1 cho backend/UI:** [hợp đồng HTTP và ERD](contracts/HTTP_API_CONTRACT.md)
và [OpenAPI](contracts/openapi.yaml) mô tả giao diện triển khai K2/K3. K2-01 đã có
health, login/me/logout và SQLite; K2-04 thêm API thống kê và ngân sách. Xác nhận
giảng viên về dữ liệu mô phỏng tiếp tục theo dõi ở #6.
Hợp đồng 0.2.0 bổ sung kiểm tra feedback cũ, precision timestamp, lỗi/rate limit
đăng nhập và [manifest demo ba tài khoản](data/demo/k1_demo_manifest.json). Backend
seed và UI cùng dùng ngày gốc 21/08/2026 từ manifest; CSV demo 200 dòng giữ để thử
import. Lệnh tái lập snapshot ra thư mục mới nằm trong hợp đồng HTTP.

---

## Wireframe và giao diện mock D1

Xem [hướng dẫn chạy và rà soát Wireframe D1](frontend/README.md).

## Backend local K2-01/K2-04 — SQLite, đăng nhập, thống kê và ngân sách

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

OpenAPI runtime tại `/openapi.json` và `/docs` trên nhánh #9 có **7 operation**:
bốn health/auth, `GET /stats`, `GET /budget`, `PUT /budget`. Nhánh #9 phát triển
song song từ develop trong khi CRUD #8/PR #34 chờ review; sau tích hợp hai nhánh
sẽ có 13 operation. UI D1 hiện dùng mock; adapter HTTP thật thuộc #20.

Đăng nhập sai trả `401 INVALID_CREDENTIALS`; token thiếu/sai/hết hạn/thu hồi trả
`401 UNAUTHENTICATED`. Mỗi cửa sổ trượt 60 giây nhận tối đa 5 lượt/cặp ID–IP và
30 lượt/IP (tính cả thành công); vượt ngưỡng trả `429 RATE_LIMITED` và `Retry-After`.
Giới hạn dùng trong một tiến trình demo; restart xóa bộ đếm. Mật khẩu dùng scrypt
có salt riêng, session chỉ lưu hash token; không đưa token vào URL hoặc log.

Kiểm thử auth, tách owner ở lớp lưu trữ, migration, seed/rollback và bộ ML:

```powershell
python scripts/ci/run_tests.py
```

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
là bản quy đổi bảy dòng từ `frontend/data/giao-dich-hop-le.csv`; chuyển nội bộ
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
tháng 08. Khi API CSV #15 chưa có, không gửi cả file tới endpoint nhập chưa triển khai.
Nghiệm thu CRUD → thống kê trên develop còn phụ thuộc #8; việc đạt test của nhánh
#9 chưa xác nhận UI dùng HTTP thật hoặc toàn bộ F1–F5 đã tích hợp.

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
