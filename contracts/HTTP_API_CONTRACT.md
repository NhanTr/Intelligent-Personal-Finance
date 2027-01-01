> **Cập nhật 0.3.0:** Xem [SePay và ví/số dư](../docs/SEPAY.md) cùng `openapi.yaml` hiện tại. Nhập giao dịch CSV đã được gỡ; phần đặc tả CSV bên dưới chỉ là lịch sử bàn giao 0.2.0 và không còn là API đang hỗ trợ. Giao dịch nhập tay thuộc ví tiền mặt; giao dịch ngân hàng nhận qua SePay, khóa số tiền/thời điểm/chiều/xóa. API mới và hành vi hiện tại được mô tả trong hướng dẫn SePay.

# Hợp đồng HTTP và dữ liệu ứng dụng — K1

Phiên bản kỹ thuật **0.2.0**, cập nhật ngày 02/12/2026, liên quan [K1-01 #6](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/6).
Khoa bàn giao; Duy review HTTP/UI, Nhân review mapping dữ liệu và ML.
Đặc tả máy đọc: [openapi.yaml](openapi.yaml). Đây là hợp đồng cho phần triển khai
K2/K3 tiếp theo; việc có đặc tả không có nghĩa các endpoint đã được triển khai.

## 1. Phạm vi, căn cứ và điểm còn chờ

Ứng dụng hiện hành dùng **Flutter → FastAPI → SQLite**, backend tại
`src/finance_api`; FastAPI gọi package `finance_ml` hiện có. Bản 0.3.0 bổ sung ví
và đồng bộ ngân hàng qua SePay theo hướng dẫn đầu tài liệu. Các phần bàn giao
0.2.0 bên dưới giữ để truy vết; không có chức năng khởi tạo thanh toán, OCR hoặc chatbot.

| Chức năng | Bàn giao cần có | Chủ trì / phối hợp |
|---|---|---|
| F1 | Đăng nhập demo; CRUD/lọc và CSV, tách dữ liệu người dùng | Khoa / Duy |
| F2 | Thu/chi/chênh lệch, danh mục, xu hướng và so sánh kỳ | Duy / API Khoa |
| F3 | Tổng chi 7 ngày tới, baseline và trạng thái thiếu lịch sử | Nhân / Khoa, Duy |
| F4 | Điểm bất thường, lý do và phản hồi đúng/sai | Nhân / Khoa, Duy |
| F5 | Ba kịch bản tiết kiệm và thời gian đạt mục tiêu | Duy / dữ liệu Khoa |

Nguồn: [phân công nhóm](../plans/team-work-packages.md),
[tiêu chí chất lượng](../plans/qa-risks-and-deliverables.md),
[từ điển ML](../docs/data_dictionary.md),
[contract ML](ML_INTEGRATION_CONTRACT.md) và bản nháp D1 tại
[PR #3, commit 09dc5b4](https://github.com/NhanTr/Intelligent-Personal-Finance/blob/09dc5b4d5173beef429ee2f644e96c0ab0ab47a4/frontend/docs/04-hop-dong-api-nhap.md).

Chủ dự án đã chốt: **dùng synthetic cho demo kỹ thuật** và **CSV lỗi/trùng thì từ
chối cả file**. Đây là lựa chọn triển khai, không phải xác nhận của giảng viên.
Rubric, mẫu báo cáo, hạn nộp chính thức và sự chấp thuận nguồn synthetic của giảng
viên **còn chờ xác nhận**. Mốc nội bộ hiện giữ 06/12/2026 trước 20:00 UTC+7.
K1 có thể được review/merge phần kỹ thuật để mở đường K2; PR dùng `Refs #6`, giữ
issue mở đến khi đủ mục nghiệm thu. Không ghi nhận thay xác nhận chưa có.

## 2. Quy ước HTTP và xác thực

- Base URL local: `http://127.0.0.1:8000`, không thêm prefix ngầm. JSON UTF-8.
  Flutter gọi HTTP qua `ApiRepository`; fixture trong widget test không phải HTTP client.
- Ngoại trừ `GET /health` và `POST /auth/login`, tất cả endpoint yêu cầu
  `Authorization: Bearer <access_token>`. Không đặt token trong URL hoặc log.
- Tài khoản demo chuẩn: `user_001`, `user_002`, `user_003`; mật khẩu demo `demo`.
  UI có thể hiển thị U001/U002/U003 nhưng map đúng mã trước đăng nhập. Chỉ khởi tạo
  khi chạy lệnh seed demo, không tự tạo hoặc ghi đè dữ liệu ở mọi lần startup.
- Mật khẩu lưu dạng scrypt có salt bằng `hashlib`, so sánh bằng primitive thời gian
  hằng; không lưu plaintext. Session token sinh bằng `secrets.token_urlsafe(32)`,
  lưu SHA-256 của token trong DB, hết hạn **8 giờ** sau đăng nhập. Logout thu hồi
  session hiện tại. Không cần JWT, refresh token hoặc mật mã tự thiết kế cho demo.
- Backend lấy người dùng từ session; JSON request không nhận `user_id`. CSV có
  `user_id` được bỏ qua khi gán chủ sở hữu, ghi warning nếu khác tài khoản phiên.
  Mọi SELECT/UPDATE/DELETE/feedback/export đều giới hạn theo user đang đăng nhập.
- Đăng nhập với ID không tồn tại hoặc mật khẩu sai: cùng `401 INVALID_CREDENTIALS`,
  cùng body `{"error":{"code":"INVALID_CREDENTIALS","message":"Thông tin đăng nhập không hợp lệ.","details":[]}}`.
  Mỗi trường hợp thực hiện một lần xác minh scrypt có cùng tham số; ID không tồn tại
  dùng hash giả đã chuẩn bị trước. Không trả thông tin phân biệt tài khoản.
- Thiếu/sai/hết hạn/đã thu hồi token: `401 UNAUTHENTICATED`, kèm `WWW-Authenticate: Bearer`.
  Mã giao dịch không tồn tại hoặc thuộc người khác: cùng `404`, không tiết lộ owner.
- `/auth/login` giới hạn cửa sổ trượt 60 giây: **5 lượt theo cặp (ID được gửi, IP
  nguồn)** và **30 lượt theo IP nguồn**. Đếm mọi request đúng cấu trúc, gồm cả đăng
  nhập thành công; cùng chính sách cho ID có/không tồn tại. Lượt thứ 6 theo cặp
  hoặc thứ 31 theo IP bị từ chối trước xác minh mật khẩu bằng `429 RATE_LIMITED`.
  `Retry-After` là số giây làm tròn lên đến khi cả hai cửa sổ cho gọi lại, tối thiểu 1.
  Lượt đã bị chặn không kéo dài cửa sổ. IP lấy từ kết nối trực tiếp, bỏ qua header
  forwarding không tin cậy. Bộ đếm dùng chung toàn tiến trình demo local một worker;
  restart xóa bộ đếm, không coi đây là giới hạn dùng cho triển khai nhiều worker.
- JSON request từ chối trường lạ, không ép boolean thành số tiền. Lỗi request là
  `422`; trùng khóa/tình trạng thay đổi là `409`. Không trả traceback ra client.
- Giới hạn số dòng/dung lượng CSV trả `413 CSV_TOO_LARGE`; không có model để
  xác nhận feedback trả `503 MODEL_UNAVAILABLE`. F3 fallback và F4
  `model_unavailable` vẫn là kết quả nghiệp vụ `200` theo contract ML.

Cấu trúc lỗi chung (trừ phản hồi CSV có bảng dòng lỗi riêng):

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Dữ liệu không hợp lệ.",
    "details": [{"field": "amount_vnd", "message": "Phải là số nguyên VND dương."}]
  }
}
```

Mã chung: `INVALID_CREDENTIALS`, `UNAUTHENTICATED`, `NOT_FOUND`,
`VALIDATION_ERROR`, `DUPLICATE_TRANSACTION`, `MODEL_VERSION_CONFLICT`, `STALE_TRANSACTION`, `RATE_LIMITED`,
`NOT_AN_ALERT`, `INTERNAL_ERROR`. Tên trường/kiểu/response cụ thể nằm trong OpenAPI.
Client dựa vào mã/status; thông báo tiếng Việt chỉ để hiển thị.

## 3. Schema giao dịch và ERD

JSON canonical dùng cùng ý nghĩa với `TransactionRecord` của Nhân:

| Trường | HTTP request và lưu trữ |
|---|---|
| `transaction_id` | Chuỗi 1–128 ký tự, bắt đầu bằng chữ/số ASCII, phần còn lại chỉ chữ ASCII, số, `_`, `-`, `.`. Bất biến sau tạo. |
| `user_id` | Chỉ có trong response; server lấy từ session. |
| `timestamp` | ISO-8601 có múi giờ, phần giây thập phân tùy chọn 1–6 chữ số; chuẩn hóa UTC+7, hiển thị ngày theo Việt Nam. |
| `type` | `income` hoặc `expense`; không nhận `type=transfer` ở HTTP canonical. |
| `amount_vnd` | Số nguyên dương, tối đa 9.007.199.254.740.991; SQLite INTEGER, không float tiền giao dịch. |
| `category` | Mã canonical; không dùng nhãn tiếng Việt làm khóa API. |
| `is_internal_transfer` | Boolean bắt buộc. `true` khi và chỉ khi `category=transfer`. |
| `note` | Chuỗi tối đa 2.000 ký tự hoặc null; tùy chọn, mặc định null. |

Danh mục: `food`, `transport`, `housing`, `utilities`, `shopping`, `entertainment`,
`health`, `education`, `salary`, `bonus`, `transfer`, `other`. HTTP từ chối mã lạ;
điều này chặt hơn bước cleaning ML có thể map nhãn lạ về `other`.
`GET /categories` trả mã/nhãn Việt và cờ thiết yếu; danh mục thiết yếu dùng
`ESSENTIAL_CATEGORIES` hiện có. Client phải gửi mã, không phụ thuộc thứ tự danh mục.

Khóa duy nhất **(user_id, transaction_id)**. Hai người có thể dùng cùng mã; trước
khi gọi ML chỉ lấy dữ liệu của một người, tránh cleaning ML khử trùng xuyên user.
Hai giao dịch cùng tiền/thời điểm nhưng khác mã vẫn là hai giao dịch hợp lệ.
PATCH chỉ sửa thời điểm, loại, số tiền, danh mục, cờ chuyển và ghi chú; ít nhất một
trường, không sửa ID/owner. Kiểm tra invariant trên bản ghi hoàn chỉnh sau PATCH.
Nếu giá trị chuẩn hóa của timestamp/type/amount/category/cờ chuyển thực sự đổi,
xóa toàn bộ feedback của giao dịch (mọi model version) trong cùng DB transaction:
nhãn cũ không được gắn sang nội dung đã sửa. Sửa note hoặc PATCH không đổi giá trị
giữ feedback. Đây là yêu cầu K2-02 chuẩn bị và K3-01 kiểm thử khi thêm feedback.

**Kiểm tra chuỗi timestamp gốc trước parse datetime** tại POST, PATCH và từng
dòng CSV: `.123456` hợp lệ; `.1234561` và `.1234560` đều `422 VALIDATION_ERROR`
ở trường `timestamp`, không được cắt/làm tròn. Ngày không hợp lệ, thiếu timezone
hoặc chuỗi không khớp OpenAPI cũng bị từ chối. Với CSV, báo số dòng, `accepted=0`
và rollback cả file. Hàm mẫu thực thi: [http_contract_reference.py](../scripts/http_contract_reference.py).

```mermaid
erDiagram
  users ||--o{ sessions : authenticates
  users ||--o{ transactions : owns
  users ||--o| budgets : configures
  transactions ||--o{ anomaly_feedback : receives
  users {
    TEXT user_id PK
    TEXT password_hash
    TEXT created_at
    TEXT tracking_start_date "nullable; confirmed complete history"
    TEXT tracking_end_date "nullable; confirmed complete history"
    TEXT demo_dataset_id "nullable; verified manifest"
    TEXT demo_dataset_version "nullable; verified manifest"
    TEXT demo_forecast_as_of_date "nullable; verified manifest"
  }
  sessions {
    TEXT token_hash PK
    TEXT user_id FK
    TEXT expires_at
  }
  transactions {
    TEXT user_id PK,FK
    TEXT transaction_id PK
    TEXT timestamp
    TEXT type
    INTEGER amount_vnd
    TEXT category
    INTEGER is_internal_transfer
    TEXT note
  }
  budgets {
    TEXT user_id PK,FK
    INTEGER monthly_income_vnd
    INTEGER essential_expense_vnd
    INTEGER discretionary_expense_vnd
    INTEGER target_vnd
    INTEGER current_savings_vnd
    TEXT updated_at
  }
  anomaly_feedback {
    TEXT user_id PK,FK
    TEXT transaction_id PK,FK
    TEXT model_version PK
    INTEGER is_confirmed_anomaly
    TEXT created_at
  }
```

SQLite bật foreign keys. Feedback tham chiếu **cặp** owner/transaction; xóa giao
dịch thì xóa feedback liên quan trong cùng transaction. DB/schema version nằm
trong `PRAGMA user_version`; migration tăng dần, không drop DB khi startup. File
DB/session/log là dữ liệu runtime bị ignore, không commit. Ngày tạo tài khoản
không được dùng thay ngày bắt đầu lịch sử đầy đủ.

## 4. Endpoint và hành vi

| Endpoint | Nội dung / thành công |
|---|---|
| `GET /health` | Trạng thái dịch vụ và phiên bản contract, 200; không tiết lộ token/đường dẫn DB. |
| `POST /auth/login` | `user_id`, `password` → token, thời điểm hết hạn, user; 200. |
| `GET /auth/me` | User hiện tại, khoảng theo dõi đầy đủ và `demo_context` nullable; 200. |
| `POST /auth/logout` | Thu hồi token hiện tại; 204, không JSON. |
| `GET /categories` | Danh mục canonical cho form/filter; 200. |
| `GET /transactions` | `start_date`, `end_date`, `type`, `category`; phân trang `limit` 1–100 (mặc định 50), `offset` >=0; 200 `{items,total,limit,offset}`. |
| `POST /transactions` | TransactionCreate canonical, server gán owner; 201, Location URL giao dịch. |
| `GET /transactions/{transaction_id}` | Giao dịch thuộc phiên; 200 hoặc 404. |
| `PATCH /transactions/{transaction_id}` | Sửa phần được phép; 200. |
| `DELETE /transactions/{transaction_id}` | Xóa giao dịch/feedback thuộc phiên; 204, không JSON. |
| `POST /transactions/import` | Multipart `file` CSV canonical, atomic; 200 hoặc 422/409 với bảng lỗi CSV; 413 cho file quá giới hạn. |
| `GET /stats` | Thu/chi/chênh lệch, danh mục, tuần, so sánh kỳ; 200. |
| `GET /budget` | Giả định F5 đã lưu, hoặc null và status `not_configured`; 200. |
| `PUT /budget` | Lưu đủ năm giá trị F5 không âm; 200; không biến giả định thành giao dịch thu chi. |
| `GET /forecast` | `as_of_date` tùy chọn (mặc định hôm nay Việt Nam); trả nguyên `ForecastResult`, 200. |
| `GET /anomalies` | Query lặp `transaction_id` tùy chọn để chọn giao dịch; trả nguyên `AnomalyBatchResult`, 200. |
| `POST /anomalies/{transaction_id}/feedback` | Boolean xác nhận + model_version + transaction_fingerprint; trả `FeedbackRecord`, 200. |
| `GET /feedback/export` | CSV 5 trường của người dùng hiện tại; 200, kể cả chỉ header nếu chưa có. |

Lọc ngày là **bao gồm hai đầu** theo UTC+7; nếu có cả start/end thì start <= end.
Danh sách giao dịch sắp `timestamp` giảm dần rồi `transaction_id` tăng dần, owner
được áp dụng trước phân trang. HTTP GET /anomalies vẫn trả cả các item được chấm;
Duy lọc `is_anomaly=true` để hiện cảnh báo, không sửa total/flagged_count của model.

### Thống kê F2

`GET /stats` nhận cặp start/end hoặc không nhận cả hai; không nhận một đầu lẻ.
Mặc định toàn khoảng giao dịch của user, kể cả thu và chuyển nội bộ. Nếu chưa có
giao dịch, start/end=null, các tổng=0, danh mục/tuần rỗng, comparison=null.

- Chỉ thu/chi có `is_internal_transfer=false` vào tổng. `balance_vnd` trong API
  có nghĩa **chênh lệch thu−chi trong kỳ**, không có số dư đầu kỳ hoặc số dư ví.
- Trả đủ các tuần ISO (thứ Hai–Chủ nhật) giao với kỳ; cắt ở ranh giới kỳ, tuần
  không phát sinh có tổng 0 để vẽ biểu đồ thống kê.
- Tỷ trọng danh mục = chi danh mục/tổng chi; nếu tổng chi=0 thì 0. Danh mục trả
  theo mã, sắp tăng dần; không thêm nhóm ML hoặc suy diễn hành vi học máy.
- Kỳ trước có cùng số ngày, kết thúc ngay trước start_date. `change_percent`
  = (chi hiện tại−chi trước)/chi trước×100; nếu trước=0 thì null. Status lần lượt
  `comparable`, `no_previous_spending` (cả hai 0), `new_spending` (trước 0, nay >0).
- Danh mục tăng mạnh khi trước >0 và tăng >=20%; trước=0,nay>0 chỉ gắn
  `new_spending`, không gắn phần trăm vô hạn. Ngưỡng 20% là quy tắc mô tả demo.
- Đối soát mẫu Duy: thu 8.000.000, chi 750.000 → chênh lệch 7.250.000 VND;
  chuyển nội bộ 500.000 không cộng thêm thu/chi.

### Mô phỏng F5

`budget` lưu năm giả định: thu tháng, chi thiết yếu tháng, chi tùy chọn tháng,
mục tiêu và đã có. UI cho sửa rõ ràng, không tự đổi tổng chi một kỳ tùy ý thành
chi tháng. Công thức ở UI được kiểm thử tay; API chỉ lưu/đọc giả định.

Ba kịch bản giảm chi tùy chọn 0%, 10%, 20%. Tính tiền bằng số nguyên/Decimal;
tiền chi tùy chọn sau giảm làm tròn lên tới 1 VND. Tiết kiệm = thu−thiết yếu−chi
tùy chọn sau giảm. Đã đủ mục tiêu → 0 tháng; thiếu mục tiêu và tiết kiệm<=0 →
chưa thể đạt; còn lại `ceil((mục tiêu−đã có)/tiết kiệm)`, không lãi suất.
Ví dụ D1: mục tiêu 12 triệu, đã có 2 triệu, thu 8 triệu, thiết yếu 4 triệu,
tùy chọn 3 triệu → 10/8/7 tháng. Dự báo F3 7 ngày hiển thị riêng.

## 5. CSV atomic và mapping D1

CSV upload UTF-8 (chấp nhận BOM), dấu phẩy, header duy nhất; tối đa 5 MiB,
10.000 dòng dữ liệu. Trường chuẩn bắt buộc: `transaction_id,timestamp,type,
amount_vnd,category,is_internal_transfer`; `user_id,note` tùy chọn. Thiếu/thừa/lặp
cột hoặc file rỗng đều lỗi. Số dòng lỗi tính dòng 1 là header; cấm newline trong
ô để số dòng minh bạch. Boolean CSV chỉ `true/false/True/False`; tiền chấp nhận
`80000` hoặc `80000.0` nếu đúng giá trị nguyên dương, không dấu phân cách nghìn,
không ký hiệu tiền, không scientific notation. Header thứ tự tùy ý.

1. Xác thực phiên và kiểm tra giới hạn trước đọc.
2. Parse/validate toàn bộ; gom lỗi từng dòng/trường, kiểm tra trùng trong file và
   trùng DB theo cặp owner/ID. Gán owner từ phiên; warning khác owner không là lỗi.
3. Có bất kỳ lỗi → `422`, `accepted=0`; không ghi giao dịch hay profile window.
4. Không lỗi → ghi toàn bộ trong một SQLite transaction; constraint trùng do ghi
   đồng thời → rollback và `409`, `accepted=0`, có lỗi `DUPLICATE_TRANSACTION`.
   Lỗi DB khác → rollback và lỗi chung `500`; không được trả thành công một phần.
5. Thành công `200`: `accepted` đúng số dòng, `errors=[]`, `warnings` có thể có.
   Nhập lại file đã thành công sẽ từ chối toàn bộ do trùng, DB không nhân đôi.

Mẫu giao dịch: [http_transactions_valid.csv](samples/http_transactions_valid.csv).
Mẫu này không khai báo đủ lịch sử để dự báo và không tự mở tập test.

| CSV/UI nháp D1 | Mapping sang canonical trước upload/gọi HTTP |
|---|---|
| `U001` trong nhãn tài khoản | `user_001` tại login; server giữ owner ở các request khác. |
| `amount` | `amount_vnd`, số nguyên VND; không nhân/chia đơn vị. |
| `date` | Chỉ là ngày hiển thị. Phải lấy thêm thời điểm có timezone để tạo `timestamp`; không âm thầm chọn 00:00. |
| `type=transfer` | Người nhập xác nhận chiều `income/expense`, `category=transfer`, `is_internal_transfer=true`; đây là bản ghi dòng chuyển, không tự tạo cặp chuyển hoặc ví. |
| Nhãn Việt danh mục | Map bằng `/categories`; không có mapping thì yêu cầu sửa, không tự suy diễn. |
| `user_id` từ CSV | Không xác lập owner; server luôn dùng phiên và trả warning nếu khác. |

CSV D1 chỉ có ngày/không có chiều chuyển chưa đủ canonical. UI yêu cầu bổ sung
trước upload; chỉ bộ seed demo mới được dùng giả định 00:00/chiều chuyển đã ghi
trong manifest và hiển thị rõ. Endpoint nhập CSV không tự thêm các giả định đó.
Không sửa CSV mẫu của Duy rồi gọi đó là dữ liệu thật; giữ nguyên để kiểm tra lỗi.

## 6. Tích hợp ML, khoảng theo dõi và feedback

Các mẫu `forecast_request.json`/`anomaly_request.json` hiện có là đầu vào Python
ML của Nhân, có `user_id`/metadata do backend cung cấp; không gửi nguyên chúng
làm HTTP request. HTTP lấy owner và khoảng theo dõi từ DB/session theo OpenAPI.

FastAPI nạp `ModelBundleLoader` một lần ở lifespan, giữ `LoadedBundle` trong app
state; không train/evaluate/retrain trong request. Bundle thiếu/hỏng dùng fallback
đã có của Nhân, ghi log nội bộ lỗi/version; không trả đường dẫn nội bộ ra client.

Mỗi lần inference chỉ lấy toàn lịch sử **của user phiên** từ DB, map trực tiếp
canonical sang DataFrame, không đổi tiền hoặc timezone. F4 dùng lịch sử để tạo
đặc trưng trước giao dịch; chỉ lọc target IDs sau bước đó như predictor hiện có.
ID được yêu cầu mà không thuộc user → 404, không cho biết owner thực.

Forecast giữ nguyên các trường/mã `ForecastResult`: `ok`, `fallback_baseline`,
`insufficient_data`, tổng VND trong [as_of+1,as_of+7]. Dưới 28 ngày phải null,
không vẽ 0. Không thêm trường `generated_at` vào contract ML; HTTP `Date` là thời
gian phản hồi, `as_of_date` là mốc dữ liệu. Anomaly giữ nguyên `AnomalyBatchResult`,
`ok/model_unavailable`, ngưỡng, lý do và disclaimer; điểm không là xác suất gian lận.

**Cập nhật 0.8.0 — tài khoản cá nhân:** phần trên và đoạn kế tiếp vẫn áp dụng cho ba tài
khoản demo. Tài khoản cá nhân có thêm đối tượng `personal` (giai đoạn, khoảng thấp/cao, độ tin
cậy, lý do, đối chiếu, ngân sách) và `min_days_required=7`. Nếu chưa có khoảng xác nhận,
lịch sử bắt đầu từ ngày trọn vẹn đầu tiên sau số dư đầu kỳ muộn nhất của ví đang dùng và
mang nhãn `estimated`; vẫn không suy từ min/max giao dịch. `GET /forecast` cho hôm nay lưu
một dòng `forecast_log`; `PUT /forecast/feedback` lưu ý kiến của chính chủ, 404 nếu không có
dự báo đó. Xem [SMART_FORECAST](../docs/SMART_FORECAST.md).

**Cập nhật 0.9.0 — khoản định kỳ:** `GET /recurring` trả các khoản chi hằng tháng hệ thống tìm thấy trong
sổ của chính người dùng, kèm ngày trả kế tiếp; `PUT /recurring/{transaction_id}` lưu câu trả lời "đúng" hoặc
"không phải". `AnomalyItem` có thêm `review_group`: `review` (cần xem), `recurring` (thuộc khoản định kỳ),
`known` (giống khoản người dùng đã đánh dấu bình thường). `is_anomaly`, điểm và ngưỡng vẫn là kết quả nguyên
gốc của mô hình.

**Cập nhật 0.9.0 — nhớ lần sửa trước:** danh mục được chọn theo thứ tự quy tắc của người dùng, lựa chọn đã xác
nhận cho cùng nội dung (`source: memory`), rồi mô hình SVM. Ba lần gần nhất phải giống nhau thì hệ thống mới tự
gán; khác nhau thì hỏi lại. Nội dung chỉ gần giống được đưa lên đầu gợi ý, không tự gán.

**Cập nhật 0.10.0 — dự báo v3:** `personal.bills` liệt kê khoản định kỳ dự kiến đến hạn trong 7 ngày tới, với số
tiền của lần trả trước; `effects` có thêm `factor: bills`, so với tuần trung bình của chính người dùng. Khoản
người dùng trả lời "không phải" không được tính.

**Cập nhật 0.11.0 — gợi ý:** `GET /advice/today` trả số còn được tiêu mỗi ngày = (ngân sách tháng − đã chi − khoản
định kỳ chưa trả) / số ngày còn lại kể cả hôm nay, khoản đến hạn trong 7 ngày và số việc cần xem. Tháng mới ghi từ giữa
chừng thì ngân sách tính theo tỷ lệ ngày. `GET /advice/savings` trả ba phương án chi linh hoạt (giữ nguyên, vừa sức, bằng tháng
thấp nhất, không cắt quá một nửa) từ ba tháng gần nhất đã ghi đủ; dưới ba tháng trả `short_history`. Cả hai chỉ đọc, không tự đổi ngân sách.

**Cập nhật 0.12.0 — hệ thống đã học gì:** `GET /learning` đếm theo tháng, chỉ từ dữ liệu của chính người dùng: số giao dịch
được tự chọn danh mục và số lần bị sửa; cảnh báo được đánh giá là đáng xem; khoản định kỳ đã xác nhận hoặc loại; sai số dự
báo so với chi tiêu thật. Dự báo phát hành trước (`live`) và chạy lại trên tuần cũ (`replay`) luôn tách riêng. Giao dịch người dùng
tự chọn danh mục cũng lưu gợi ý của hệ thống tại thời điểm đó để so sánh; danh mục đã chọn không đổi.

**Cập nhật 0.14.0 — Hỏi Sổ Mây:** `POST /assistant/ask` nhận một câu (`text`, tối đa 200 ký tự) và trả `answer`, `draft` hoặc
`choose`. `draft` là khoản thu chi đã điền sẵn, **chưa** nằm trong sổ; phải gọi `POST /transactions` để ghi. `choose` kèm các ý để hỏi
"Ý bạn là…?". Gửi lại cùng câu với `meaning` (và `question_id` của câu trả lời trước) để dạy; câu dạy chỉ dùng cho tài khoản đó, gửi lại
với ý khác là ghi đè. Chỉ lưu câu đã dạy, không lưu câu hỏi thường. Mọi con số lấy từ cùng hàm với các màn hình khác.
`GET /learning` có thêm `questions` (số câu hiểu ngay theo tháng) và `warnings` (số tháng đã báo trước đúng).

**Cập nhật 0.13.0 — cuối tháng này:** `GET /forecast/month` trả tổng chi dự kiến của tháng (giữa, thấp, cao), khả năng vượt ngân
sách làm tròn 5 điểm và mức `over`, `likely` (từ 60%), `watch` (đã báo trước đó và chưa xuống tới 40%), `unsure`, `unlikely` (tới
40%). Cần ít nhất một tháng trước đã ghi đủ; chưa
đặt ngân sách thì chỉ có tổng dự kiến. Mỗi ngày lưu lại điều đã nói; hết tháng, `reviews` so đợt báo còn liên tục tới lúc vượt với ngày thật sự
vượt (`warned`, `missed`, `false_alarm`, `calm`), chỉ cho tháng được theo dõi ít nhất 15 ngày. Ngân sách không phải đầu vào của mô
hình. `GET /advice/today` có thêm `month`, cùng con số với endpoint này.

**Cập nhật 0.15.0 — rủi ro giao dịch ngân hàng (F4.1):** `GET /risk-alerts` (lọc `risk_level`, `status`; phân trang), `/risk-alerts/summary`,
`/risk-alerts/{alert_id}`, `POST …/read`, `POST …/feedback` và `GET /transactions/{transaction_id}/risk`. Chỉ tiền ra từ SePay được chấm; `risk_score`
là điểm nghiệp vụ 0–100, không phải xác suất. Gửi lại cùng câu trả lời không đổi gì; câu khác cần `change: true`, nếu không trả
`409 RISK_ALREADY_ANSWERED`. `AnomalyItem` có thêm `risk_alert_id` (null nếu không có) để không hỏi hai lần; `/advice/today` không đếm các khoản đó.
`GET /learning` có thêm `risk`. Khi `FINANCE_RISK_ALERTS_ENABLED=0`, các đường dẫn này trả 404.

**Không tự xác nhận ngày không giao dịch là ngày chi 0.** Khoảng lịch sử đầy đủ
start/end phải được xác nhận trong metadata seed demo (từ manifest/profile window
của Nhân), không suy từ min/max giao dịch hay ngày tạo tài khoản. Chỉ forecast khi
as_of nằm trong khoảng đã xác nhận. Nếu không có khoảng, hoặc mốc ở ngoài khoảng,
HTTP adapter trả `insufficient_data`, days_available=0 và lý do rõ ràng. Trong
khoảng, truyền tracking_start_date cho predictor và chỉ dùng dữ liệu tới as_of.
`/auth/me` công khai metadata này cho chính user. Thêm giao dịch/import thông thường
không tự kéo dài khoảng đầy đủ; quy trình xác nhận bổ sung phải có bàn giao riêng.

### Manifest chung cho seed và demo F3

Nguồn cố định là [k1_demo_manifest.json](../data/demo/k1_demo_manifest.json) và
[k1_demo_transactions.csv](../data/demo/k1_demo_transactions.csv): synthetic
`k1_synthetic_three_users` phiên bản `1.0.0`, ba tài khoản `user_001/002/003`,
khoảng đầy đủ **01/01–21/08/2026**. Ngày gốc **21/08/2026**, dự báo **22–28/08**,
trước tập test bắt đầu **29/08/2026** theo metadata model v1.0.0. Snapshot chứa
mọi giao dịch của ba user trong khoảng, gồm chuyển nội bộ; ngày chi 0 được xác
nhận từ profile window của generator, không suy từ ngày giao dịch cuối.

Manifest ghi generator/revision/hash, seed/config hash, SHA-256 CSV, số dòng tổng
và mỗi user, timezone, khoảng đầy đủ và ngày dự báo. File UTF-8/LF được khóa bằng
`.gitattributes`. Tái lập ra **thư mục mới chưa tồn tại**:

```powershell
uv run --python 3.12 --frozen --no-sync python scripts/build_demo_snapshot.py --output-dir .cache/k1-demo-check
```

Công cụ chỉ xuất snapshot/manifest; không lưu luồng đầy đủ, không train/evaluate,
không sửa model/registry hoặc mở khóa test. Bộ sinh gốc vẫn dùng cấu hình 300 ngày
để giữ cùng chuỗi random; chỉ dữ liệu đã lọc trước test được xuất cho demo. Các
con số demo không là kết quả đánh giá độc lập. CSV 200 dòng cũ giữ làm mẫu import,
không dùng để chứng nhận lịch sử đầy đủ tới 01/05.

Seed backend (#7) phải kiểm tra hash, schema, khóa, danh sách user, số dòng và
khoảng ngày trước ghi; metadata/profile window và dữ liệu demo được ghi nguyên
tử, lỗi thì không ghi gì. Đây là lệnh seed tin cậy riêng, không phải endpoint CSV
của user; không tự ghi đè DB đã có. Ba cột demo trên user phải cùng null hoặc cùng
có giá trị. Login và `/auth/me` trả:

```json
{
  "user_id": "user_001",
  "tracking_window": {"start_date": "2026-01-01", "end_date": "2026-08-21"},
  "demo_context": {
    "dataset_id": "k1_synthetic_three_users",
    "dataset_version": "1.0.0",
    "forecast_as_of_date": "2026-08-21"
  }
}
```

User không seed demo có `demo_context=null`. UI lấy ngày từ metadata này và gửi
`GET /forecast?as_of_date=2026-08-21` khi chạy demo; không hardcode một ngày khác.
Không truyền ngày thì API vẫn dùng hôm nay Việt Nam, ngoài khoảng đầy đủ sẽ trả
`insufficient_data`. Nhân review nguồn/manifest tại #10, Duy nối adapter tại #21.
Flutter tích hợp suy luận qua `mobile/lib/src/app_repository.dart`; xem các luồng
hiện hành trong [hướng dẫn Flutter](../mobile/README.md).

### Snapshot và lưu feedback F4

Feedback request gồm `is_confirmed_anomaly`, `model_version` và
`transaction_fingerprint`, transaction_id ở
path, owner/created_at do server ghi. Chỉ nhận cho cảnh báo thuộc user và đúng
model active; phiên bản khác → 409 `MODEL_VERSION_CONFLICT`, chưa phải cảnh báo
→ 409 `NOT_AN_ALERT`. Khi thiếu model, không xác nhận có cảnh báo để lưu phản hồi.
Ghi theo khóa (owner,transaction_id,model_version); cùng lựa chọn gửi lặp trả cùng
bản ghi, đổi đúng/sai cập nhật giá trị và created_at. Bản ghi version cũ giữ nguyên
trừ khi xóa giao dịch hoặc đổi trường ảnh hưởng chấm điểm như mục 3.

Khi mở chi tiết, UI gọi `/anomalies?transaction_id=<id>` với đúng một ID. Nếu
`status=ok` và trả đúng item đó, API gửi header `Transaction-Fingerprint` tính từ
**cùng snapshot DB đã dùng để chấm**. Danh sách không lọc hoặc yêu cầu nhiều ID và
`model_unavailable` không có header này; UI phải lấy lại chi tiết trước xác nhận.

Fingerprint = SHA-256 hex thường của UTF-8 JSON array
`[timestamp,type,amount_vnd,category]`, thứ tự cố định, `ensure_ascii=False`,
`separators=(',', ':')`. Timestamp UTC+7 luôn đúng sáu chữ số microsecond, tiền số
nguyên, type/category canonical; không thêm note/owner/ID. Owner và ID được kiểm
tra riêng. Cờ chuyển suy ra từ invariant category, nên không thêm vào array.
Vector chuẩn:

```text
["2026-09-14T19:30:00.000000+07:00","expense",2450000,"shopping"]
SHA-256 = 09e2d86981a55596fba3beb9eaa2bd40d849fddd437e11fa61f20ad149266f98
```

UI giữ fingerprint cùng model_version của lần chấm. Backend kiểm tra owner trước
(sai/không có: 404), tiếp đến model khả dụng và đúng phiên bản (503/409). Trong
transaction ghi SQLite (`BEGIN IMMEDIATE`), đọc nội dung hiện tại và so dấu **trước**
kiểm tra còn là cảnh báo/upsert. Khác dấu trả `409 STALE_TRANSACTION`, không ghi
phản hồi; lỗi này ưu tiên hơn `NOT_AN_ALERT` nếu nội dung đã đổi. Cùng dấu nhưng
không còn cảnh báo trả `409 NOT_AN_ALERT`. Việc chấm lại dùng snapshot nhất quán;
không cho writer khác chen giữa so dấu/chấm và ghi. UI tải lại cảnh báo, yêu cầu
xác nhận mới. Fingerprint không được lưu thêm vào FeedbackRecord hoặc CSV.
CSV export có đúng thứ tự:

```text
transaction_id,user_id,is_confirmed_anomaly,model_version,created_at
```

CSV export dùng quoting CSV chuẩn, không chứa note hoặc trường tự do khác; ID
tuân theo tập ký tự API, model_version do bundle tin cậy cung cấp. Phản hồi boolean
là true/false, thời gian ISO-8601 UTC+7.

**Điều kiện trước khi nối retrain (#18, Nhân):** cleaner và script retrain hiện
khử trùng/ghép bằng transaction_id riêng lẻ; CSV 5 trường không tự làm pipeline
đa người dùng an toàn. Trước khi đưa dữ liệu nhiều user vào các hàm đó, adapter
retrain phải gán ID nội bộ từ cặp (user_id, transaction_id) cho **cả giao dịch và
feedback** bằng cùng ánh xạ một-một. Định dạng chuẩn là JSON array hai chuỗi,
`json.dumps([user_id, transaction_id], ensure_ascii=False, separators=(',', ':'))`.
Chỉ đổi ID trong bản sao dữ liệu đầu vào pipeline, giữ user_id/model_version;
không đổi ID DB/HTTP/CSV export và không ghi ngược ID nội bộ ra API. Nhân kiểm thử
hai user trùng ID nhưng nhãn khác, không mất giao dịch hoặc ghép chéo feedback.
Đây là khoảng trống tích hợp phải giải quyết ở #18, chưa được triển khai trong K1.
Chỉ promote sau quality gate; không tự mở test cuối kỳ.

## 7. Truy vết nghiệm thu và bàn giao tiếp theo

Các kiểm thử K1 chỉ chứng minh hợp đồng và mẫu thực thi. Bổ sung ca runtime cho
issue triển khai: #7/T12 (hai lỗi login giống nhau, dummy scrypt, hạn 5/30 lượt,
Retry-After, giả header IP, metadata seed); #8 (PATCH precision và xóa feedback);
#15 (CSV sai precision giữa file không ghi gì); #16/T25a (dấu khớp lưu/export),
T25b (phiên thứ hai sửa số tiền nhưng model/cờ cảnh báo giữ nguyên: dấu cũ 409 và
không ghi), note/no-op và timezone tương đương, model đổi/thiếu. T22/T40 dùng
manifest để tái lập ngày demo. Không ghi nhận các ca DB/API này đã đạt trong K1.

| Hợp đồng/đầu ra | Issue triển khai | Ca Duy và kiểm tra cần có |
|---|---|---|
| Auth, session, DB | #7 | T11–T15, T27, T42; hết hạn/thu hồi/giả mạo, restart |
| CRUD/lọc/owner | #8 | T01–T07, T13–T14; PATCH không đổi ID/owner |
| Stats/ngân sách | #9 | T16–T20, T31, T37–T39; số liệu tính tay |
| CSV atomic | #15 | T08–T10, T29, T32–T36; rollback và race trùng |
| Forecast/anomaly/feedback | #16 | T21–T26, T30, T40–T41; 27/28 ngày, thiếu model |
| Adapter HTTP/UI thật | #20, #12, #13, #21 | Thay mock có kiểm soát, lỗi mạng không giả thành dữ liệu thật |
| Tích hợp/cài sạch/QA | #22, #23, #24, #26 | F1–F5, >=95% ca, 100% ca quan trọng, >=20 phép đo |

`tests/test_http_contract.py` kiểm tra ref, ví dụ, request không hợp lệ và tương
thích nguyên schema/output ML. Kiểm tra schema OpenAPI đầy đủ bằng công cụ
`openapi-spec-validator`; đây không phải test endpoint. K2/K3 cần kiểm thử hành vi
trên SQLite/FastAPI thực, không xem schema test là bằng chứng ứng dụng đã xong.

PR kỹ thuật yêu cầu Duy/Nhân review ở HEAD mới nhất; chỉ merge khi check đạt và
hết hội thoại. Xác nhận giảng viên tiếp tục theo dõi ở #6 và PLAN-01 #4.
