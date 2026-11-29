# Hợp đồng HTTP và dữ liệu ứng dụng — K1

Phiên bản kỹ thuật **0.1.0**, ngày 29/11/2026, liên quan [K1-01 #6](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/6).
Khoa bàn giao; Duy review HTTP/UI, Nhân review mapping dữ liệu và ML.
Đặc tả máy đọc: [openapi.yaml](openapi.yaml). Đây là hợp đồng cho phần triển khai
K2/K3 tiếp theo; việc có đặc tả không có nghĩa các endpoint đã được triển khai.

## 1. Phạm vi, căn cứ và điểm còn chờ

Ứng dụng demo local dùng **Streamlit → FastAPI → SQLite**, backend tại
`src/finance_api`; FastAPI gọi package `finance_ml` hiện có. Không bổ sung kết nối
ngân hàng, thanh toán, OCR, chatbot, cloud hoặc quản lý nhiều ví.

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
  Streamlit gọi HTTP qua adapter thật; `MockApiClient` không phải HTTP client.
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
- Thiếu/sai/hết hạn/đã thu hồi token: `401`, kèm `WWW-Authenticate: Bearer`.
  Mã giao dịch không tồn tại hoặc thuộc người khác: cùng `404`, không tiết lộ owner.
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
`VALIDATION_ERROR`, `DUPLICATE_TRANSACTION`, `MODEL_VERSION_CONFLICT`,
`NOT_AN_ALERT`, `INTERNAL_ERROR`. Tên trường/kiểu/response cụ thể nằm trong OpenAPI.
Client dựa vào mã/status; thông báo tiếng Việt chỉ để hiển thị.

## 3. Schema giao dịch và ERD

JSON canonical dùng cùng ý nghĩa với `TransactionRecord` của Nhân:

| Trường | HTTP request và lưu trữ |
|---|---|
| `transaction_id` | Chuỗi 1–128 ký tự, bắt đầu bằng chữ/số ASCII, phần còn lại chỉ chữ ASCII, số, `_`, `-`, `.`. Bất biến sau tạo. |
| `user_id` | Chỉ có trong response; server lấy từ session. |
| `timestamp` | ISO-8601 có múi giờ; chuẩn hóa UTC+7, lưu chính xác thời điểm, hiển thị ngày theo Việt Nam. |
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
| `GET /auth/me` | User hiện tại và khoảng theo dõi đầy đủ nếu có; 200. |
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
| `POST /anomalies/{transaction_id}/feedback` | Boolean xác nhận + model_version; trả `FeedbackRecord`, 200. |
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

**Không tự xác nhận ngày không giao dịch là ngày chi 0.** Khoảng lịch sử đầy đủ
start/end phải được xác nhận trong metadata seed demo (từ manifest/profile window
của Nhân), không suy từ min/max giao dịch hay ngày tạo tài khoản. Chỉ forecast khi
as_of nằm trong khoảng đã xác nhận. Nếu không có khoảng, hoặc mốc ở ngoài khoảng,
HTTP adapter trả `insufficient_data`, days_available=0 và lý do rõ ràng. Trong
khoảng, truyền tracking_start_date cho predictor và chỉ dùng dữ liệu tới as_of.
`/auth/me` công khai metadata này cho chính user. Thêm giao dịch/import thông thường
không tự kéo dài khoảng đầy đủ; quy trình xác nhận bổ sung phải có bàn giao riêng.

Feedback request gồm `is_confirmed_anomaly` và `model_version`, transaction_id ở
path, owner/created_at do server ghi. Chỉ nhận cho cảnh báo thuộc user và đúng
model active; phiên bản khác → 409 `MODEL_VERSION_CONFLICT`, chưa phải cảnh báo
→ 409 `NOT_AN_ALERT`. Khi thiếu model, không xác nhận có cảnh báo để lưu phản hồi.
Ghi theo khóa (owner,transaction_id,model_version); cùng lựa chọn gửi lặp trả cùng
bản ghi, đổi đúng/sai cập nhật giá trị và created_at. Bản ghi version cũ giữ nguyên
trừ khi xóa giao dịch hoặc đổi trường ảnh hưởng chấm điểm như mục 3.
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
