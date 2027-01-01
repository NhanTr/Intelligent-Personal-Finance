# Hệ thống thông minh trong Sổ Mây

## 1. Bài toán và mục tiêu

Ứng dụng ghi chép thu chi cho biết tiền đã đi đâu. Người dùng còn cần ba điều: ước lượng khoản chi sắp tới, nhận ra khoản khác thói quen, và biết nên
cắt giảm ở đâu để đạt mục tiêu tiết kiệm. Đây là bài toán phù hợp với hệ thống thông minh vì câu trả lời khác nhau ở mỗi người và thay đổi theo thời gian.

| Mục tiêu | Độ đo | Điều kiện đạt |
|---|---|---|
| Dự báo tổng chi 7 ngày | WAPE: tổng sai lệch chia tổng chi thật | Thấp hơn cách lấy trung bình, trên người chưa từng gặp |
| Khoảng dự báo đáng tin | Tỷ lệ tuần thực tế nằm trong khoảng 80% | Từ 70% đến 90% |
| Cảnh báo ít làm phiền | Số khoản cần xem; tỷ lệ bắt được khoản bất thường cài sẵn | Giảm số khoản mà không mất nhiều khoản đúng |
| Bớt thao tác phân loại | Tỷ lệ tự chọn danh mục, tỷ lệ bị sửa lại | Tăng theo thời gian sử dụng |

## 2. Dữ liệu

| Nguồn | Dùng cho | Quy mô | Giới hạn |
|---|---|---|---|
| [Berka/PKDD'99](https://relational.fel.cvut.cz/dataset/Financial), ngân hàng Séc 1993–1998, ẩn danh | F3, đánh giá khoản định kỳ | 4.500 tài khoản, hơn một triệu giao dịch | Khác thời đại và quốc gia; không có nội dung giao dịch |
| Người dùng mô phỏng | F3, F4 | F3: 700 người, gồm 200 người chỉ dùng để kiểm tra | Đều đặn hơn đời thật |
| Câu giao dịch tiếng Việt do nhóm biên soạn | F1 | 2.220 câu từ 370 câu gốc | Chưa có người gán nhãn độc lập |
| Một sao kê MB thật của thành viên, chỉ ở trên máy người đó | Kiểm tra F1, không huấn luyện | 543 giao dịch, chín tháng | Một người dùng; đã được xem khi thiết kế |

Dữ liệu của người dùng ứng dụng không được dùng để huấn luyện mô hình chung. Bản sao Berka không ghi giấy phép, nên kho mã chỉ lưu nguồn, mã băm và kết quả tổng hợp.

## 3. Các thành phần thông minh

**Nhận diện khoản định kỳ.** Hai lần chi được nối thành một khoản khi cùng danh mục và nội dung, cách nhau 26–35 ngày và số tiền lệch không quá 25%. Ba lần, hoặc
hai lần gần như bằng nhau, là đủ để tự nhận; ít hơn thì hỏi người dùng. Kết quả dùng chung cho tổng quan, dự báo, cảnh báo và tiết kiệm.

**F1 – Phân loại.** Hệ thống xét theo thứ tự: quy tắc người dùng đặt, lựa chọn trước đây của họ cho cùng người nhận hoặc cùng nội dung, dòng ngân hàng có mẫu cố định
(nạp ví, rút tiền, phí), rồi mới tới SVM. SVM chỉ tự gán khi vượt ngưỡng có độ chính xác từ 95% lúc tinh chỉnh; ngược lại đưa ba gợi ý. Nếu những lần chọn trước mâu thuẫn, hoặc
nội dung chỉ ghi "chuyển tiền", hệ thống hỏi lại.

**F3 – Dự báo.** Gradient boosting theo phân vị, với 25 đặc trưng tính tương đối so với mức chi của chính người dùng, nhờ vậy một mô hình dùng được cho người chi ít lẫn
người chi nhiều. Khoản định kỳ sắp đến hạn được tách riêng. Hai mô hình phân vị 10% và 90% tạo khoảng dự báo.

**F4 – Cảnh báo.** Isolation Forest chấm độ khác thường của từng khoản so với lịch sử trước đó. Cảnh báo được chia thành Cần xem, Định kỳ và Đã xem. Điểm này không phải
xác suất gian lận, và hệ thống không tự chặn giao dịch.

**F2 và F5 – Hỗ trợ quyết định.** Hai chức năng này là phép tính minh bạch, không phải mô hình. Số tiền còn được tiêu mỗi ngày bằng ngân sách trừ phần đã chi và khoản định
kỳ chưa trả, chia cho số ngày còn lại. Kế hoạch tiết kiệm đi đủ bốn pha: tìm vấn đề (thu và chi thật của ba tháng gần nhất), thiết kế (ba phương án), lựa chọn
(một đề xuất có lý do), thực hiện (áp dụng thành ngân sách tháng).

## 4. Vòng cải thiện nhờ tương tác

| | Hệ thống lưu | Lần sau thay đổi |
|---|---|---|
| F1 | Gợi ý đã đưa ra và danh mục người dùng chọn | Tự chọn cho cùng người nhận hoặc cùng nội dung |
| F3 | Dự báo trước tuần đó và tổng chi thật sau 7 ngày | Từ 4 tuần: chọn cách sai ít hơn, thêm hệ số 0,6–1,6 nếu nó có ích |
| F4 | "Cần xem xét" hoặc "bình thường"; "hằng tháng" hoặc "không phải" | Không hỏi lại khoản tương tự |

Việc học diễn ra riêng cho từng tài khoản. Mô hình chung chỉ được thay khi có phiên bản mới qua kiểm tra ngoại tuyến. Màn "Hệ thống đã học gì từ bạn" cho người dùng xem
kết quả theo từng tháng.

## 5. Đánh giá

### 5.1. Dự báo

Dữ liệu chia theo người. Mười điều kiện được viết trước, mô hình được khóa, rồi tập kiểm tra được mở đúng một lần. Cả mười điều kiện đều đạt.

| WAPE | Thật, từ 28 ngày | Thật, 7–14 ngày | Mô phỏng, từ 28 ngày | Mô phỏng, 7–14 ngày |
|---|---:|---:|---:|---:|
| Mức chi trung bình | 123,3% | 171,0% | 63,7% | 84,2% |
| Bản 2 | 173,0% | 310,8% | 41,2% | 63,6% |
| **Bản 3** | **74,7%** | **100,6%** | **39,4%** | **62,7%** |
| Độ phủ khoảng 80% của bản 3 | 81,3% | 78,2% | 79,6% | 79,6% |

Bản 2 chỉ học dữ liệu mô phỏng và kém hơn cách lấy trung bình khi gặp dữ liệu thật. Đây là bài học chính của dự án: kết quả trên dữ liệu tự tạo không cho biết kết quả thực tế.
Từ 28 ngày, bản 3 tốt hơn cách lấy trung bình ở 94% số tài khoản thật, tức phần cải thiện không dồn vào một nhóm nhỏ.

### 5.2. Khoản định kỳ và cảnh báo

- So với lệnh chuyển định kỳ của ngân hàng trên 890 tài khoản: đúng 99,0% số khoản đã nhận, tìm được 94,4% số khoản thật.
- Ba tài khoản demo: 63 cảnh báo còn 18 khoản cần xem; 45 khoản chuyển sang nhóm Định kỳ.
- Bộ 48 khoản bất thường cài sẵn, mô hình `v1.0.0`: bắt được 43 thay vì 45 (94% còn 90%); cảnh báo nhầm giảm từ 28 xuống 22.

### 5.3. Phân loại

Trên tập kiểm tra tự biên soạn (61 nhóm câu Chi), SVM đạt Macro-F1 0,77 so với 0,32 của quy tắc từ khóa; đáp án đúng nằm trong ba gợi ý ở 92% số câu. Mô hình tự gán 51% số câu Chi
và đúng 90% trong phần đó, thấp hơn mốc 95% đã nhắm khi tinh chỉnh. Bản trước chỉ tự gán 12%.

Trên một sao kê ngân hàng thật gồm 363 khoản chi, do chính chủ tài khoản gán nhãn, hệ thống tự phân loại 74% khi có tên người nhận và đúng 108/111 khoản kiểm được (97%); không tính các khoản nạp ví,
rút tiền vốn đúng theo quy ước. Phần nhớ người nhận đúng 88/88, riêng mô hình SVM đúng 16/19. Với đúng nội dung SePay gửi, tức không có tên người nhận, tỷ lệ tự phân loại là 45% và gần như toàn bộ là nạp ví.
Bản trước, trong cùng điều kiện, tự phân loại 23% nhưng sai 13/83 khoản vì coi mọi dòng "chuyển tiền" là giống nhau. Đây là một người dùng, với nhãn chỉ thuộc ba danh mục, nên chưa thể suy rộng.

### 5.4. Tài khoản trình diễn

Một người dùng mô phỏng ghi chi tiêu bốn tháng qua đúng API của ứng dụng. Tính tới 01/01/2027, tỷ lệ tự chọn danh mục là 96%, 94%, 97% và 98% theo từng tháng,
với 6 lần phải sửa lại. Mô hình mới đã biết sẵn các câu phổ biến nên tỷ lệ gần như không tăng theo thời gian; phần học riêng thấy ở chỗ 21 lựa chọn của người này được dùng lại 58 lần.
Dự báo đưa ra trước mỗi tuần lệch 35%, lấy trung bình lệch 41%, và 10/12 tuần nằm trong khoảng. Người này dùng lời lẽ lặp lại, nên các số trên minh họa cơ chế học, không phải độ chính xác thực tế.

### 5.5. Kiểm thử phần mềm

Bản này có 873 test Python và 118 test Flutter, cùng các bài kiểm tra trên trình duyệt cho cả năm chức năng ở màn hình máy tính và điện thoại.

Thời gian trả lời đo trên tài khoản trình diễn (430 giao dịch, 30 lần mỗi chức năng, một máy Windows): 95% số lần gợi ý danh mục dưới 32 ms, cảnh báo dưới 109 ms, dự báo dưới 298 ms.
Số này chưa gồm thời gian vẽ màn hình.

## 6. Sai sót và cách giảm thiểu

| Sai sót | Người dùng có nhận ra không | Cách giảm |
|---|---|---|
| Chọn sai danh mục | Có, thấy ngay trong sổ | Ghi rõ nguồn gợi ý, sửa một lần, lần sau nhớ |
| Dự báo thấp hơn thực tế | Có, sau 7 ngày | Hiện khoảng và độ tin cậy; so đầu cao với ngân sách |
| Cảnh báo nhầm | Có | Một lần bấm "bình thường", không hỏi lại khoản tương tự |
| Bỏ sót khoản bất thường | Khó | Khoản định kỳ tăng trên 25% vẫn báo; người dùng xem được nhóm Định kỳ |
| Thiếu hoặc hỏng mô hình | Có | Dùng cách tính đơn giản và ghi rõ trên màn hình |

## 7. Đánh đổi

- **Đơn giản hay chính xác:** khoản định kỳ dùng quy tắc vì đã đúng 99,0% và người dùng đọc hiểu được.
- **Làm phiền hay bỏ sót:** nhóm chọn hỏi dư, rồi giảm dần nhờ câu trả lời.
- **Riêng tư hay học nhanh:** không gộp dữ liệu người dùng, nên mỗi người phải tự dạy hệ thống trong những tuần đầu.

## 8. Đạo đức và riêng tư

Dữ liệu tách theo tài khoản và có test kiểm tra việc này. Mật khẩu được băm. Mô hình chạy trên máy chủ của nhóm, không gửi nội dung giao dịch cho dịch vụ AI bên ngoài. Hệ thống chỉ đề xuất:
không tự chuyển tiền, chặn hay xóa giao dịch.

## 9. Giới hạn và hướng tiếp theo

1. Trên tài khoản thật, tổng dự báo thấp hơn thực tế 51% do vài tuần chi rất lớn. Với 7–14 ngày lịch sử, dự báo chưa hơn việc đoán 0 đồng.
2. Dữ liệu thật không phải của người Việt. Cần nhóm người dùng thử trong vài tháng để đo.
3. F1 cần tập nhãn độc lập và nhiều câu giao dịch thật hơn. SePay không gửi tên người nhận, nên khoảng một nửa khoản chi vẫn phải hỏi ở lần đầu.
4. Khoản hằng tuần và hằng quý chưa được nhận diện.

## Nguồn

- [`docs/SMART_FORECAST.md`](../SMART_FORECAST.md) và `artifacts/forecast/personal-v3.0.0/holdout_report.json` (dự báo, khoản định kỳ)
- [`docs/SVM_CATEGORIZATION.md`](../SVM_CATEGORIZATION.md) (phân loại)
- `uv run python scripts/check_alert_groups.py artifacts/synthetic/models/v1.0.0` (cảnh báo trên khoản cài sẵn; ứng dụng nay dùng `v1.1.0`, xem
  [kết quả](../vietnam-population/ALERTS.md))
- `scripts/seed_showcase.py` (tài khoản trình diễn)
