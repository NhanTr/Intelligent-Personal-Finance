# Phân loại thu/chi tự động

Bản hiện tại: mô hình `svm-demo-v2`, bộ đọc nội dung ngân hàng `src/finance_ml/bank_text.py`, cập nhật 01/01/2027.

## Cách quyết định

Với mỗi giao dịch mới, máy xét lần lượt và dừng ở bước đầu tiên có câu trả lời:

| Bước | Căn cứ | Ví dụ |
|---:|---|---|
| 1 | Quy tắc người dùng đặt | Nội dung có `HIGHLANDS` → Ăn uống |
| 2 | Lựa chọn cũ của họ cho **cùng người nhận** hoặc cùng nội dung; ba lần gần nhất phải giống nhau | Lần trước trả quán này là Ăn uống |
| 3 | Dòng ngân hàng có mẫu cố định | Nạp ví, rút từ ví về, rút tiền mặt → Chuyển nội bộ; phí, lãi → Khác |
| 4 | Tên danh mục người dùng tự tạo nằm trong nội dung | Có danh mục "Trả nợ", nội dung `TRA NO` → Trả nợ |
| 5 | Mô hình SVM chung, chỉ khi vượt ngưỡng | `PHO SANG` → Ăn uống |
| 6 | Hỏi người dùng, kèm tối đa ba gợi ý | `CHUYEN TIEN` tới một người lạ |

- Nội dung chỉ ghi "chuyển tiền" **không bao giờ** được tự áp dụng từ lần trước. Trước bản này, xác nhận một khoản "NGUYEN VAN A chuyen tien" là Ăn uống
  làm mọi khoản cùng lời nhưng khác người nhận cũng tự thành Ăn uống.
- Nạp ví và rút tiền mặt là tiền của chính người dùng đổi chỗ, chưa phải chi tiêu. Đây là quyết định của nhóm; ai muốn khác thì sửa một lần, lần sau máy theo.
- Người nhận trùng tên chủ tài khoản chỉ được **gợi ý** Chuyển nội bộ và phải xác nhận lần đầu: trùng tên không chứng minh cùng chủ.
- Cổng thanh toán (MoMo, VNPay, ZaloPay…) không được coi là một người nhận, vì sau một cổng có nhiều cửa hàng.
- Tên người không được đưa cho mô hình. Bỏ dấu thì tên "Thương" giống hệt chữ "thưởng".
- Khoản **tự nhập tay** không bao giờ bị tự xếp vào Chuyển nội bộ.
- Nội dung chỉ có **một từ** ("lương", "cafe") luôn có gợi ý. Máy chỉ tự gán khi mô hình và bộ từ khóa có sẵn cùng chọn một danh mục, vì ngưỡng chưa được kiểm trên câu một từ và nhiều từ trùng tên người ("khoa", "thương").
- Mã giao dịch ở cuối dòng ngân hàng được bỏ mà không lấy mất chữ đứng trước: `MBCT giai tri S2AAAAA5/123456` đọc là "giai tri". Hai điểm này sửa ngày 01/01/2027, **sau** các phép đo bên dưới; chưa đo lại trên sao kê thật.

Lựa chọn thủ công luôn thắng. Nếu thiếu hoặc hỏng mô hình, app dùng bộ quy tắc từ khóa cũ; lỗi mô hình không chặn đồng bộ. Giao dịch đã có danh mục không bị viết lại.

**Danh mục tự tạo.** Mô hình SVM chỉ biết các nhóm có sẵn và không được huấn luyện lại, nên danh mục thêm sau được nhận ra theo tên và theo lựa chọn cũ:

- Tự gán khi tên từ hai từ trở lên nằm trọn trong nội dung, hoặc nội dung chỉ gồm đúng tên đó, hoặc tên một từ nằm trong nội dung và mô hình cùng chọn nhóm của danh mục ấy.
- Chỉ gợi ý khi trùng một phần tên, hoặc khi nhiều danh mục cùng khớp. Tên chỉ gồm từ chung chung ("Chi tiền") không được dùng.
- Danh mục mới thắng lựa chọn cũ là Khác hoặc nhóm chứa nó, trừ khi người dùng đã sửa đúng danh mục đó đi.
- Khi có danh mục, quy tắc hoặc lựa chọn mới, các khoản đang **Cần phân loại** (tối đa 300 khoản mới nhất) được xét lại; khoản nào chắc chắn thì gán luôn.

Cách khớp tên chưa được đo trên sao kê thật.

Nhập tay: có lựa chọn Tự phân loại, xem trước sau 400 ms, bỏ kết quả đến muộn; máy chủ tính lại trên nội dung cuối cùng.
Thu chi: bấm danh mục để xem lý do, tối đa ba gợi ý, rồi xác nhận hoặc sửa.

**SePay không gửi tên người nhận.** [API v2](https://developer.sepay.vn/vi/sepay-api/v2/giao-dich/danh-sach) và
[webhook](https://developer.sepay.vn/vi/sepay-webhooks/tich-hop-webhook) không có trường này; chỉ bản sao kê tải từ ngân hàng có. Vì vậy với SePay, bước 2
chỉ giúp được khi tên nằm sẵn trong nội dung.

## Mô hình chung: dữ liệu và kết quả

Hai bộ TF-IDF (từ 1–2, ký tự 3–5) + LinearSVC phân loại riêng Thu và Chi; C chọn trong 0,1/1/10 bằng Macro-F1 trên validation.

`data/classification/demo.csv`: 2.220 biến thể từ 370 nội dung gốc do nhóm soạn. So với v1 có thêm 130 tên cửa hàng kiểu Việt Nam (quán cơm, nhà thuốc, cây xăng…).
Sáu biến thể cùng nhóm nằm chung một phần train/validation/test (60/20/20). Đây là **dữ liệu soạn và do tác giả gán nhãn**, không phải giao dịch thật. Không câu nào chép từ sao kê.

Điều kiện tự gán theo nhãn: ít nhất 20 dòng và 8 nhóm câu được chấp nhận, đúng từ 95% trở lên, margin không âm. Ngưỡng chọn trên điểm chấm chéo theo nhóm của phần train cộng validation.
Điểm SVM là margin, không phải xác suất. Tập test được chấm **một lần** sau khi chốt, không chỉnh lại theo kết quả.

| Tập test (giữ riêng) | Chi v1 | Chi v2 | Thu v2 |
|---|---:|---:|---:|
| Số dòng / nhóm câu | 366 / 61 | 366 / 61 | 72 / 12 |
| Macro-F1, câu người dùng gõ (216 dòng) | 0,694 | **0,809** | – |
| Macro-F1, tên cửa hàng (150 dòng) | 0,532 | **0,734** | – |
| Macro-F1 chung | – | 0,774 | 1,000 |
| Đúng trong ba gợi ý | – | 92,3% | 100% |
| Tự phân loại | 43/366 = 12% | **186/366 = 51%** | 41/72 |
| Đúng trong phần tự phân loại | 43/43 | **167/186 = 89,8%** | 41/41 |

**Phải nói rõ:** ngưỡng nhắm 95% nhưng trên test khoản chi chỉ đạt 89,8%, và v1 tuy ít tự làm hơn nhưng không sai trong phần nó tự làm. V2 tự làm được gấp bốn, đổi lại khoảng một phần mười bị sai.
Ba gợi ý của Thu gồm đủ ba nhãn nên không có ý nghĩa phân biệt. Báo cáo đầy đủ: `artifacts/categorization/svm-demo-v2/report.json`.

## Thử trên một sao kê thật

Một sao kê MB chín tháng, 543 giao dịch (363 ra, 180 vào) của một thành viên, phát lại từng ngày qua đúng luồng đồng bộ. Sao kê chỉ nằm trên máy của người đó; kho mã chỉ có số tổng hợp dưới đây.

Chủ sao kê đã gán nhãn 202/205 khoản chi cần nhãn. Nhãn được áp vào cuối mỗi ngày, như người dùng sửa buổi tối, nên máy học dần theo thời gian.
158 khoản nạp ví và rút tiền mặt đúng theo quy ước đã chọn, nên **không** tính vào cột "đúng".

| 363 khoản tiền ra | Tự phân loại | Đúng, trong số có nhãn | Riêng từ tháng 10 |
|---|---:|---:|---:|
| **Nội dung như SePay gửi** (không có người nhận) | | | |
| Bản trước | 85 = 23% | 70/83 = 84% | 21/27 = 78% |
| **Bản này** | **164 = 45%** | **6/6** | 2/2 |
| **Thêm cột người nhận của sao kê** | | | |
| Bản trước | 71 = 20% | 71/71 = 100% | 34/34 |
| **Bản này** | **269 = 74%** | **108/111 = 97%** (khoảng tin cậy 95%: 92–99%) | 55/56 = 98% |

- **Với SePay thật, tỷ lệ đúng gần như chưa đo được:** ngoài nạp ví, rút tiền, bản này chỉ tự xếp 6 khoản. Bản trước tự xếp nhiều hơn ở phần này nhưng sai 13 khoản,
  vì coi mọi dòng "chuyển tiền" là giống nhau. Bản này chọn hỏi.
- **Con số 97% chủ yếu là công của phần nhớ người nhận (88/88).** Riêng mô hình SVM đúng 16/19 = 84%; cả ba lỗi đều là lần đầu gặp người nhận đó. Bốn khoản còn lại là phí thẻ, nhận ra bằng mẫu cố định.
- Bốn nhãn phí thường niên thẻ được chủ sao kê sửa (từ đầu tư sang Khác) **sau khi** đã xem kết quả, vì nội dung ghi rõ là phí. Theo nhãn ban đầu thì đúng 106/111 = 95%.
- **Nhãn khá thuận lợi cho phần nhớ:** mỗi người nhận xuất hiện nhiều lần đều chỉ mang một nhãn. Người dùng trả cùng một người cho nhiều mục đích sẽ thấy tỷ lệ thấp hơn.
- **Nhãn chỉ rơi vào ba danh mục** của app (Ăn uống, Khác, Chuyển nội bộ), nên kết quả không nói gì về các danh mục còn lại, và tỷ lệ "đúng trong ba gợi ý" không có ý nghĩa.
- App không có danh mục trả nợ và đầu tư. Trả nợ được xếp vào Khác; đầu tư vào Chuyển nội bộ vì tiền vẫn là của chủ tài khoản, như nạp ví.
  Quy ước cho đầu tư được chốt sau khi đã đo cả hai cách; nếu xếp vào Khác thì cũng đúng 108/111.
- Tiền vào: tự phân loại 67/180 = 37% khi có người gửi, đúng 48/50; 41/180 = 23% khi không có, đúng 25/25.
- Khi người dùng chưa sửa gì, bản này tự xếp 162/363 khoản chi, bản trước 1/363.
- Không chỉnh lại mô hình hay ngưỡng sau khi xem các số này.
- Người thiết kế đã xem toàn bộ sao kê khi viết bộ đọc nội dung, và đây là một người dùng duy nhất. Kết quả này không thay cho [nhãn độc lập](issue-29/gan-nhan.md).

### Dựng tài khoản minh chứng

```powershell
uv run python scripts/load_statement.py <SAO_KE.xlsx> --make-labels    # tạo data/private/nhan-sao-ke.csv để điền
uv run python scripts/load_statement.py <SAO_KE.xlsx> --measure        # in số tổng hợp, không lưu gì
uv run python scripts/load_statement.py <SAO_KE.xlsx> --reset --serve  # http://localhost:8510, minhchung / minhchung
```

Script dừng nếu tổng tiền hoặc bất kỳ số dư nào trên sao kê không khớp. Mặc định tên người hiện thành `CA NHAN 07` (cùng người cùng số), lời nhắn riêng bị bỏ,
không nạp số điện thoại, số tài khoản, địa chỉ. Ngày giờ, số tiền, mã giao dịch và tên cửa hàng giữ nguyên để đối chiếu. `--show-names` hiện tên thật, không dùng khi trình bày.
Nhãn đã điền được áp vào cuối mỗi ngày, như người dùng sửa buổi tối, nên lần dựng sau sẽ cho thấy máy học dần. Tên ngoài danh mục của app cũng được nhận ("trả nợ" vào Khác, "đầu tư" vào Chuyển nội bộ), và script in ra số dòng được đổi tên. Tài khoản này đã ngắt kết nối ngân hàng và có thêm một ví tiền mặt 0đ.
Tài khoản này chỉ làm minh chứng cho **phân loại**. Chi tiêu qua ví điện tử không được theo dõi đầy đủ nên số tiền ghi nhận không đại diện cho toàn bộ chi tiêu.
Sao kê, tệp nhãn và cơ sở dữ liệu đều nằm trong thư mục Git bỏ qua.

## Chạy và cập nhật mô hình

Model local được nạp một lần khi khởi động; không gọi LLM hay dịch vụ AI.
`FINANCE_CLASSIFIER_ENABLED=0` tắt SVM; `FINANCE_CLASSIFIER_POINTER` chỉ định pointer
do người vận hành quản lý. Không nạp joblib từ upload của người dùng.
Bundle public demo v1 và v2 được commit để máy mới chạy được; thay phiên bản cần restart backend.

```powershell
.venv/Scripts/python.exe scripts/build_classification_corpus.py
.venv/Scripts/python.exe scripts/train_categorization.py --version svm-demo-v3 --promote
```

Chỉ thêm `--evaluate-test` cho lượt đánh giá đã chốt. Không ghi đè một phiên bản cũ.
Huấn luyện lại từ CSV xuất riêng: thêm `--feedback-csv <duong-dan-local>`.
Chỉ nhận nhãn user_confirmed tương thích, đưa vào train và từ chối trùng held-out.
Promotion so sánh lại mô hình cũ/mới trên cùng validation, không được giảm Macro-F1
ở bất kỳ chiều nào. Dữ liệu phản hồi và artifact retrain riêng không đưa vào Git.
Chỉ dữ liệu demo mới được đưa vào kho artifacts public; không tự gộp dữ liệu các tài khoản.

## API / lưu trữ

Contract 0.7.0, SQLite v5, backup trước migration. Hai bảng classification_predictions
và classification_feedback tham chiếu chủ tài khoản/giao dịch, cascade khi xóa giao dịch.

- POST `/classification/preview`: type income/expense, content tối đa 2.000 ký tự.
  Trả category/source/needs_review/model_version/dataset_kind/reason/candidates.
  `reason` nói vì sao: past_choice, past_choice_party, different_past_choices, similar_past_choice, wallet_topup,
  wallet_cashout, cash, bank_fee, bank_interest, own_name, unclear_purpose, personal_rule, conflicting_rules.
- POST `/transactions`: classification_mode mặc định manual giữ client cũ; auto bỏ
  category, không gửi custom_category_id hoặc bật is_internal_transfer.
- Transaction thêm classification_model_version; classification_source có svm;
  bộ lọc automatic gồm rule và svm đã qua điều kiện tự gán.
- GET `/transactions/{id}/classification`: gợi ý hiện tại cùng fingerprint.
- PATCH `/transactions/{id}`: có thể gửi classification_fingerprint khi xác nhận;
  trả 409 nếu giao dịch đã thay đổi. Xác nhận cùng nhãn cũng được lưu là feedback.
- GET `/classification/feedback/export`: CSV riêng theo chủ tài khoản, chỉ nhãn xác nhận
  vẫn khớp nội dung/chiều/danh mục hiện tại. Che chuỗi mã số dài; người vận hành cần
  tiếp tục rà thông tin riêng trong văn bản trước khi chia sẻ dữ liệu này.

Preview không tạo dữ liệu học; kết quả auto không được coi là nhãn đúng. Sửa ghi chú
không xác nhận danh mục. Đồng bộ lại không ghi đè lựa chọn. Cookie mutations dùng CSRF.

## Nghiệm thu thủ công

1. Thu chi → Thêm → giữ Tự phân loại → nhập `khám bệnh tại phòng khám`; kiểm tra gợi ý,
   lưu và thấy trạng thái tự phân loại bằng mô hình.
2. Nhập nội dung `Nguyen Van A chuyen tien`; lưu ở Khác/Cần phân loại, rồi chọn danh mục.
3. Chọn danh mục cụ thể trước khi lưu; kiểm tra lựa chọn thắng dự đoán.
4. Tạo quy tắc cá nhân cho nội dung trên; kiểm tra quy tắc được ưu tiên.
5. Xem Cách phân loại; kiểm tra mobile, đổi Thu/Chi nhanh và mạng lỗi.
6. Giao dịch ngân hàng giả lập có nội dung tương ứng được phân loại khi nhập mới;
   sau khi sửa danh mục, đồng bộ lại phải giữ nguyên tiền/thời gian/chiều và lựa chọn.

Bản live dùng bản sao database cá nhân. Không seed dữ liệu mô phỏng hoặc tạo giao dịch
ngân hàng giả trong database MB để nghiệm thu.

## Bản chạy thử ngày 19/12/2026

- Branch: `feat/khoa-k4-svm-categorization-20261219-065420`, từ develop và kế thừa phần danh mục/quy tắc của PR #73.
- Web local: `http://localhost:8511`, dùng `.cache/svm-live/personal.sqlite3`, tách khỏi bản nguồn `.cache/ledger-live/personal.sqlite3`.
- Đã đối chiếu giữ nguyên 2 chủ tài khoản, 2 ví và 12 giao dịch nguồn. Đồng bộ live nhận thêm 3 giao dịch; cả 3 có nguồn phân loại SVM và cần người dùng xác nhận. Đây là kiểm tra tích hợp, không phải bằng chứng độ chính xác mô hình.
- Google OAuth chưa được cấu hình trong tiến trình local này (`google_enabled=false`); dùng tên đăng nhập/mật khẩu tài khoản hiện có. Không thay đổi mật khẩu hoặc tạo tài khoản trong dữ liệu cá nhân.
- Flutter release Web build thành công; hash JavaScript phục vụ qua HTTP khớp bản build.
- Flutter: 36 tests qua; analyze không có error/warning, còn 78 thông báo mức info (chủ yếu deprecation/style SDK).
- Playwright: nhập nội dung, xem gợi ý, lưu tự động, xử lý nội dung chưa rõ; ảnh màn hình ở 390/768/1360px trong `.cache/svm-evidence/`. Google được giả lập trong test, database test tách biệt dữ liệu MB.
- Kiểm tra hồi quy giao diện lọc, danh mục riêng và quy tắc qua bài `qa/e2e/test_ledger_categories.py`.

- Backend: toàn bộ 579 tests qua trong lần chạy cuối (`.cache/svm-full-final.xml`). Browser xác nhận gợi ý chuyển sang manual và xuất phản hồi đã xác nhận cũng qua.
