# F4.1 – Cảnh báo thông minh rủi ro giao dịch

F4.1 chấm điểm từng khoản tiền ra từ ngân hàng, giải thích lý do, hỏi người dùng có thực hiện hay không và hướng dẫn bảo vệ tài khoản khi họ trả lời "Không phải tôi". Điểm cho biết **nên xem kỹ đến mức nào**, không phải xác suất tài khoản bị xâm nhập.

## 1. Mục tiêu

- Nhận giao dịch đã đồng bộ từ SePay và đánh giá ngay, không làm chậm webhook.
- Kết hợp mô hình Isolation Forest đang có của F4 với sáu luật nghiệp vụ.
- Hỏi người dùng khi mức là Cao hoặc Khẩn cấp; học từ câu trả lời theo luật có giới hạn.

## 2. Vấn đề và giải pháp

Người dùng thường chi khoảng 100.000 ₫ vào ban ngày. Lúc 00:03 có khoản 20.000.000 ₫. F4 trả lời "khoản này có khác thói quen không", nhưng không nói khoản đó đáng lo đến đâu và cần làm gì. F4.1 thêm giờ, tần suất và số tiền vào cùng một điểm, kèm lý do đọc được và năm bước xử lý.

| | F4 | F4.1 |
| --- | --- | --- |
| Câu hỏi | Khoản chi này có khác thói quen không? | Khoản tiền ra này có cần kiểm tra ngay không? |
| Phạm vi | Mọi khoản chi | Tiền ra từ ngân hàng qua SePay |
| Kết quả | Khác thường hoặc không | Điểm 0–100 và bốn mức |
| Câu trả lời | Nhãn `anomaly_feedback` để huấn luyện lại | `transaction_risk_feedback`, không đụng nhãn F4 |

## 3. Yêu cầu chức năng

| Mã | Yêu cầu | Trạng thái |
| --- | --- | --- |
| R01 | Giao dịch từ 00:00:00 đến trước 05:00:00, giờ Việt Nam: +15 | Có |
| R02 | Số tiền từ 5 lần trung vị các khoản chi trước đó, cần ít nhất 5 khoản: +25 | Có |
| R03 | Từ 5 khoản tiền ra trong 5 phút, gồm khoản đang xét: +30 | Có |
| R04 | Người nhận chưa từng có: +15 | `unavailable`, xem mục 18 |
| R05 | Isolation Forest báo bất thường: +30 | Có |
| R06 | Số tiền từ 10.000.000 ₫: +25 | Có |

Không đánh giá tiền mặt nhập tay, tiền vào, và khoản người dùng đã xác nhận là chuyển nội bộ (đã nối hai đầu, hoặc tự chọn nhãn). Khoản chỉ được **từ khóa** đoán là chuyển nội bộ vẫn bị đánh giá.

## 4. Yêu cầu phi chức năng

- Lỗi mô hình hoặc lỗi chấm điểm không làm mất giao dịch đã lưu.
- Không giữ khóa ghi SQLite khi chạy mô hình.
- Mọi API lấy chủ tài khoản từ phiên đăng nhập; đọc dữ liệu người khác trả 404.
- Bằng chứng và log không có nội dung chuyển khoản, số tài khoản, token hay mật khẩu.
- Tắt được bằng `FINANCE_RISK_ALERTS_ENABLED=0`. Chạy cục bộ, không cần dịch vụ trả phí.

## 5. Kiến trúc tổng thể

| Lớp | File |
| --- | --- |
| Cấu hình, ngưỡng, mức | `src/finance_api/risk/policy.py` |
| Sáu luật và lý do | `risk/rules.py` |
| Cộng điểm | `risk/scoring.py` |
| Cá nhân hóa | `risk/personalization.py` |
| Worker, gọi mô hình F4 | `risk/service.py` |
| SQL và trạng thái | `risk/repository.py` |
| API | `risk/routes.py`, `risk/models.py` |
| Thông báo đẩy (mặc định tắt) | `risk/notify.py` |
| Giao diện | `mobile/lib/src/risk_alerts.dart` |

## 6. Sơ đồ kiến trúc

```mermaid
flowchart LR
  S[SePay] -->|webhook chỉ báo có tin| W[Webhook inbox]
  W --> B[Banking sync]
  B -->|cùng một commit| T[(transactions + risk job)]
  T --> K[Risk worker]
  K --> M[Isolation Forest F4]
  K --> R[Luật R01–R06]
  M --> C[Chấm điểm]
  R --> C
  C --> P[Cá nhân hóa]
  P --> A[(assessment + alert)]
  A --> API[API /risk-alerts]
  API --> F[Flutter: thẻ, danh sách, chi tiết]
  F -->|Đúng là tôi / Không phải tôi| API
  API --> Q[(feedback)]
  Q --> P
```

## 7. Sequence diagram

```mermaid
sequenceDiagram
  participant S as SePay
  participant H as Webhook
  participant B as Banking sync
  participant D as SQLite
  participant K as Risk worker
  participant U as Ứng dụng
  S->>H: POST có chữ ký
  H->>D: lưu inbox, xếp việc đồng bộ
  H-->>S: 200
  B->>S: GET giao dịch
  B->>D: lưu giao dịch, trigger tạo risk job
  K->>D: đọc snapshot rồi đóng kết nối
  K->>K: mô hình, luật, điểm
  K->>D: ghi ngắn: assessment, alert, xóa job
  U->>D: GET /risk-alerts/summary mỗi 15 giây và khi mở lại ứng dụng
  U->>D: POST feedback
```

Việc chưa xong nằm trong SQLite. Lỗi được thử lại tối đa 6 lần với khoảng chờ tăng dần rồi chuyển `failed`. Khởi động lại máy chủ sẽ thử lại tất cả việc còn dở. Mỗi giao dịch chỉ có một cảnh báo nhờ ràng buộc `UNIQUE(user_id, transaction_id)`.

## 8. Database (các bảng rủi ro có từ schema 10)

```mermaid
erDiagram
  transactions ||--o| transaction_risk_jobs : "chờ chấm"
  transactions ||--o| transaction_risk_assessments : "kết quả mới nhất"
  transaction_risk_assessments ||--o| transaction_risk_alerts : "từ mức Trung bình"
  transaction_risk_alerts ||--o| transaction_risk_feedback : "câu trả lời"
  transaction_risk_assessments {
    text assessment_id PK
    int risk_score
    int raw_risk_score
    text risk_level
    text detection_mode
    real anomaly_score
    text triggered_rules_json
    text risk_policy_version
    int excluded
    int is_history
  }
  transaction_risk_alerts {
    text alert_id PK
    text status
    text read_at
    text resolved_at
  }
  transaction_risk_feedback {
    text feedback_id PK
    text feedback_type
  }
  transaction_risk_jobs {
    int requested
    text state
    int attempts
  }
```

Nâng từ 9 lên 10 tự sao lưu file cũ trước, chỉ thêm bảng và trigger, không đổi dòng cũ nào. Khi đánh giá lại, kết quả cũ được ghi vào `transaction_audit`; câu trả lời của người dùng giữ nguyên.

## 9. Isolation Forest

Isolation Forest chia dữ liệu bằng các ngưỡng ngẫu nhiên. Điểm khác số đông bị tách ra sau ít lần chia hơn nên có điểm bất thường cao hơn. F4.1 dùng đúng mô hình F4 đã lưu (`artifacts/models/active.json`), không huấn luyện lại. Các đặc trưng đều chỉ nhìn giao dịch trước đó.

`anomaly_score` chỉ được so với `threshold` để ra có hoặc không. Nó **không** được đổi thành phần trăm hay cộng thẳng vào điểm. Không có mô hình thì `detection_mode = rules_only`, R05 là `unavailable` và các luật khác vẫn chạy.

## 10. Hệ luật

Mỗi luật trả một trong bốn trạng thái: `triggered`, `not_triggered`, `insufficient_history`, `unavailable`. Thiếu dữ liệu không bao giờ được cộng điểm. Cửa sổ R03 gồm cả khoản cách đúng 5 phút. Giờ là giờ ngân hàng ghi nhận, không phải giờ webhook tới.

Tất cả điểm và ngưỡng nằm trong `RiskPolicy`. Đổi bằng file JSON qua `FINANCE_RISK_POLICY`; giá trị sai khiến máy chủ dừng khởi động thay vì bị bỏ qua. `risk_policy_version` được lưu cùng mỗi kết quả.

```json
{ "version": "risk-v2", "night_end": "04:00", "absolute_vnd": 20000000 }
```

## 11. Công thức điểm

```text
risk_score = min(100, R01 + max(R02, R06) + R03 + R04 + R05)
```

R02 và R06 cùng nói về số tiền nên chỉ lấy điểm lớn hơn, nhưng vẫn nêu cả hai lý do.

| Điểm | Mức | Ứng dụng làm gì |
| --- | --- | --- |
| 0–24 | Thấp | Chỉ lưu |
| 25–39 | Trung bình | Có trong danh sách |
| 40–69 | Cao | Thẻ ở Tổng quan, hỏi xác nhận |
| 70–100 | Khẩn cấp | Thẻ đứng trước, hỏi xác nhận, khuyên khóa dịch vụ qua kênh chính thức |

**Các trọng số là giả định ban đầu, chưa được kiểm chứng trên dữ liệu gian lận thật.**

## 12. Giải thích cảnh báo

Lý do được tạo từ chính con số đã dùng để chấm, không dùng mô hình ngôn ngữ. Ví dụ từ bản demo:

- Giao dịch phát sinh trong khung giờ 00:00–05:00.
- Số tiền gấp 189 lần mức chi thông thường của bạn (106.000 ₫).
- Hệ thống nhận thấy giao dịch khác với thói quen chi tiêu của bạn.
- Số tiền từ 10.000.000 ₫ trở lên.

Ứng dụng không viết "tài khoản đã bị hack", không đưa số hotline và không nói đã khóa tài khoản.

## 13. Phản hồi và cá nhân hóa

Khi có ít nhất 5 giao dịch đêm trong 30 ngày, cùng danh mục, số tiền lệch không quá 25%, đã được trả lời "Đúng là tôi" **trước** giao dịch đang xét, R01 giảm từ 15 còn 10.

Không giảm khi có R02, R03 hoặc R06, khi từng có câu "Không phải tôi" trong cùng ngữ cảnh, hoặc khi việc giảm làm mức Cao hay Khẩn cấp tụt xuống. Cả `raw_risk_score` và `adjusted_risk_score` đều được lưu. Đây là **điều chỉnh điểm bằng luật**; Isolation Forest không được huấn luyện lại.

Trong bản demo, lần ăn khuya thứ sáu giảm từ 45 còn 40 và vẫn ở mức Cao.

Ba khả năng của hệ thống thông minh:

1. **Nhận biết ngữ cảnh:** giờ, tần suất, mức chi riêng của từng người và mô hình F4.
2. **Hỗ trợ ra quyết định:** mức độ, lý do, việc nên làm. Quyết định cuối là của người dùng.
3. **Học và thích nghi:** câu trả lời điều chỉnh điểm của các giao dịch sau, trong giới hạn an toàn.

## 14. API

| Endpoint | Ý nghĩa |
| --- | --- |
| `GET /risk-alerts` | Danh sách; `risk_level`, `status`, `limit`, `offset` |
| `GET /risk-alerts/summary` | Số chưa đọc, theo mức, chờ xác nhận và tối đa 3 khoản gấp nhất |
| `GET /risk-alerts/{alert_id}` | Chi tiết, lý do, việc nên làm |
| `POST /risk-alerts/{alert_id}/read` | Đánh dấu đã đọc |
| `POST /risk-alerts/{alert_id}/feedback` | Lưu câu trả lời |
| `GET /transactions/{transaction_id}/risk` | Kết quả của một giao dịch |

```json
POST /risk-alerts/{alert_id}/feedback
{ "feedback_type": "REPORTED_UNAUTHORIZED" }
```

```json
GET /risk-alerts/summary
{ "unread_count": 3, "medium_count": 1, "high_count": 1, "critical_count": 1,
  "pending_confirmation_count": 2, "pending": [ { "risk_score": 70, "risk_level": "CRITICAL", "status": "UNREAD" } ] }
```

Các số theo mức chỉ đếm cảnh báo chưa trả lời. Gửi lại cùng câu trả lời không đổi gì. Gửi câu khác trả `409 RISK_ALREADY_ANSWERED`, trừ khi có `"change": true`. Chi tiết trong `contracts/openapi.yaml` 0.15.0.

## 15. Chạy cục bộ

```powershell
uv sync --python 3.12 --frozen
cd mobile
flutter build web --no-pub --no-web-resources-cdn
cd ..
uv run --no-sync python -m finance_api --db-path data/runtime/personal.sqlite3 serve --web-dir mobile/build/web
```

Kết nối SePay theo [SEPAY.md](SEPAY.md). Không cần cấu hình thêm cho F4.1.

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `FINANCE_RISK_ALERTS_ENABLED` | `1` | `0` để tắt. Giao dịch đến lúc tắt được xem là lịch sử khi bật lại, không báo dồn |
| `FINANCE_RISK_POLICY` | trống | File JSON đổi điểm và ngưỡng |
| `FINANCE_FCM_ENABLED` | `0` | `1` để bật bộ gửi FCM |
| `FINANCE_FCM_CREDENTIALS` | trống | File service account, để ngoài Git |
| `FINANCE_FCM_DEVICES` | trống | File JSON `{"user_id": ["device token"]}` |

**Cấu hình FCM sau này:** tạo dự án Firebase và service account, đặt ba biến trên, rồi thêm `firebase_messaging` vào Flutter để lấy device token. Phần Flutter đó **chưa có** trong dự án.

## 16. Demo

```powershell
uv run --no-sync python scripts/seed_risk_alert_demo.py --reset --serve
```

Mở `http://localhost:8509`, đăng nhập `ruiro` / `ruiro`. Tài khoản tên **DEMO MODE**; ngân hàng là giả lập, còn đồng bộ, mô hình, luật và điểm là thật. Dữ liệu nằm riêng ở `data/runtime/risk-demo`.

1. **Ban ngày bình thường:** 50.000 ₫ lúc 14:00, 0 điểm, không có cảnh báo.
2. **20 triệu lúc 00:03:** thẻ đỏ ở Tổng quan, 70/100. Bấm *Xem chi tiết*, rồi *Không phải tôi*.
3. **Năm khoản trong 5 phút:** khoản thứ năm 30 điểm, mức Trung bình, chỉ có trong danh sách.
4. **Thói quen ăn khuya:** mở khoản 465.000 ₫ để thấy điểm giờ đêm giảm từ 15 còn 10.

Từ mô hình v1.1.0, danh sách còn có một bữa tối 139.000 ₫ ở ngày thứ ba của sổ, 30 điểm, mức Trung bình. Đây là một lần hỏi nhầm: sổ còn quá mới nên mô hình chưa biết mức chi quen thuộc.

Gửi giao dịch mới khi ứng dụng đang mở, từ cửa sổ thứ hai:

```powershell
uv run --no-sync python scripts/seed_risk_alert_demo.py --pay 20000000 --time 00:03
```

Lệnh gửi webhook có chữ ký như SePay. Chạy lại không có `--reset` sẽ dùng dữ liệu cũ, không tạo trùng.

## 17. Kết quả kiểm thử

Chạy ngày 01/01/2027 trên Windows 11, Python 3.13.12 (môi trường đang có trên máy). Dự án nhận Python 3.12 đến 3.13, CI chạy 3.12; F4.1 chưa qua CI vì chưa được đẩy lên.

| Bộ kiểm thử | Kết quả |
| --- | --- |
| Toàn bộ Python (`tests/`) | 819 đạt, 0 lỗi; trong đó 70 test mới của F4.1 |
| Toàn bộ Flutter | 102 đạt, 0 lỗi; trong đó 13 test mới của F4.1 |
| `flutter analyze --no-fatal-infos` | 0 lỗi, 0 cảnh báo, 92 ghi chú |
| E2E trình duyệt (`qa/e2e`) | 45 đạt, trong đó 4 bài F4.1 |
| Nghiệm thu F1–F5 và SePay giả lập | Đạt |
| `flutter build web` | Đạt |
| `flutter build apk --debug` | **Không build được.** Flutter trên máy cần Gradle từ 9.3.1, dự án dùng 8.14; bỏ qua kiểm tra này thì plugin Android hiện tại vẫn không tương thích |

TC01–TC07, TC15, TC16 và TC18 nằm trong `tests/test_risk_rules.py`; TC01–TC05, TC07–TC14, TC16, TC17, TC19 và TC20 trong `tests/test_risk_api.py`.

**TC20 với mô hình thật (v1.0.0, chạy lại với v1.1.0 cho cùng điểm):** trong bản demo, khoản 20.000.000 ₫ lúc 00:03 bị mô hình đánh dấu bất thường và được 70/100; khoản 50.000 ₫ lúc 14:00 không bị đánh dấu và được 0 điểm.

Các test này chứng minh luật chạy đúng như đã viết. Chúng **không** đo khả năng phát hiện gian lận thật, vì dự án không có dữ liệu gian lận đã gán nhãn. Vì vậy không có số accuracy, precision, recall hay F1 cho F4.1.

## 18. Giới hạn

- **R04 chưa chạy.** SePay không trả định danh người nhận đáng tin cậy. Hệ thống không đoán người nhận từ nội dung chuyển khoản; luật và chỗ nhận dữ liệu đã sẵn.
- **Chưa có thông báo khi ứng dụng đóng.** Ứng dụng đang mở cập nhật mỗi 15 giây và khi được mở lại. Bộ gửi FCM chỉ được kiểm với máy chủ giả. Không có cam kết đánh thức người dùng hay vượt chế độ Không làm phiền.
- Tốc độ báo phụ thuộc lúc SePay nhận được giao dịch và lúc máy chủ cục bộ đang chạy.
- Chỉ trả lời được giao dịch có cảnh báo, nên thói quen đêm với khoản rất nhỏ không được học; khoản đó cũng không gây phiền.
- Chưa build được APK trên máy này (mục 17), nên phần Android mới được kiểm bằng widget test và khổ màn hình điện thoại trên web.
- Ứng dụng không thể khóa tài khoản hay hoàn tiền.
- Trọng số chưa được hiệu chỉnh bằng dữ liệu thật.

## 19. Hướng phát triển

1. Hiệu chỉnh trọng số khi có đủ câu trả lời thật và đồng ý của người dùng.
2. Bật R04 nếu nguồn ngân hàng cung cấp định danh người nhận.
3. Thêm `firebase_messaging` và thử trên điện thoại thật.
4. Học khung giờ quen thuộc riêng thay cho 00:00–05:00 chung.

## 20. Câu hỏi có thể gặp

**Vì sao không để mô hình quyết định tất cả?** Isolation Forest không biết thế nào là nguy hiểm, chỉ biết khác thường. Luật bổ sung hiểu biết nghiệp vụ, chạy được khi chưa có lịch sử và giải thích được.

**70 điểm có phải 70% bị hack?** Không. Đó là tổng điểm nghiệp vụ để xếp thứ tự cần xem.

**Các trọng số lấy từ đâu?** Giả định ban đầu, đặt ở một nơi để thay được. Nhóm chưa kiểm chứng chúng trên gian lận thật.

**Hệ thống học ở đâu?** Câu trả lời của người dùng thay đổi điểm của giao dịch sau. Đây là luật cá nhân hóa, không phải huấn luyện lại mô hình.

**Kẻ gian bấm "Đúng là tôi" nhiều lần thì sao?** Giảm tối đa 5 điểm, không áp dụng cho khoản lớn hay dồn dập, và không bao giờ hạ mức Cao hoặc Khẩn cấp.

**SePay gửi webhook ba lần thì sao?** Mã giao dịch và khóa duy nhất trong database giữ một giao dịch, một kết quả, một cảnh báo.

**Kết nối ngân hàng lần đầu có bị báo dồn không?** Không. Giao dịch trước lúc bắt đầu theo dõi được chấm để lưu nhưng không tạo cảnh báo.

**Mô hình hỏng thì sao?** Giao dịch vẫn được lưu, luật vẫn chấm và kết quả ghi rõ `rules_only`.

**Có nhìn vào tương lai không?** Không. Trung vị, tần suất, mô hình và câu trả lời chỉ dùng những gì có trước giao dịch đang xét.
