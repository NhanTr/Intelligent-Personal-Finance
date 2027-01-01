# Tiêu chí, chức năng, số đo, bước demo

Tiêu chí lấy từ bài giảng (C1 và C3). Số bước trỏ tới [kịch bản 10 phút](kich-ban.md).

## Một câu cho mỗi chức năng

| Chức năng | Câu hỏi nó trả lời | Trí thông minh nằm ở đâu |
|---|---|---|
| F1 Phân loại | Khoản này thuộc nhóm nào? | SVM trên nội dung tiếng Việt, đọc mẫu ngân hàng, và nhớ cách người dùng đã sửa theo từng người nhận |
| F2 Tổng quan | Hôm nay tôi còn được tiêu bao nhiêu? | Ghép ngân sách, khoản sắp đến hạn và việc cần xem |
| F3 Dự báo | 7 ngày tới tôi chi khoảng bao nhiêu? | Gradient boosting theo phân vị, tự đối chiếu sau mỗi tuần |
| F4 Cảnh báo | Khoản nào khác thói quen của tôi? | Isolation Forest, tách khoản định kỳ, nhớ câu trả lời |
| F5 Tiết kiệm | Tôi nên cắt giảm ở đâu để đạt mục tiêu? | Ba phương án tính từ chính lịch sử chi, kèm một đề xuất |

F2 và F5 là phép tính kiểm tra được bằng tay, không phải mô hình học máy. Khi được hỏi, nói thẳng điều này.

## Bảng đối chiếu

| Tiêu chí trong bài giảng | Sổ Mây đáp ứng bằng | Số đo hoặc bằng chứng | Bước |
|---|---|---|---:|
| **C1.** Kết nối người dùng với học máy để đạt mục tiêu có ý nghĩa | Năm câu hỏi ở bảng trên; mỗi kết quả dẫn tới một nút hành động | Thẻ "Hôm nay bạn nên biết" | 1 |
| **C1.** Trí thông minh cải thiện theo thời gian, bằng cách xem người dùng tương tác | F1 dùng lại lựa chọn cũ; F4 không hỏi lại khoản đã trả lời; F3 điều chỉnh theo sai số thật của từng người | Tài khoản trình diễn: 21 lựa chọn của người dùng được dùng lại 58 lần; "Đi chợ" chỉ hỏi một lần rồi tự chọn 42 lần | 2, 6 |
| **C1.** Hệ hỗ trợ quyết định: tìm vấn đề, thiết kế phương án, lựa chọn, thực hiện | F5: thu nhập và chi thật → ba phương án → đề xuất một → "Áp dụng" thành ngân sách | Bốn pha nằm trên một màn hình | 5 |
| **C3.** Mục tiêu hiểu được, đạt được, đo được | F3: đo WAPE và tỷ lệ tuần nằm trong khoảng dự báo; điều kiện đạt được viết trước khi mở tập kiểm tra | 10/10 điều kiện đạt | 3 |
| **C3.** Dữ liệu không chỉ tự tạo | F3 học từ 2.700 tài khoản ngân hàng thật, công khai và ẩn danh | Kiểm tra trên 890 tài khoản khác | 3 |
| **C3.** Khái quát hóa với tình huống chưa gặp | Chia theo người: không ai có mặt ở cả tập huấn luyện và tập kiểm tra | WAPE 74,7%, lấy trung bình là 123,3% | 3 |
| **C3.** Phân bố lỗi, không dồn sai vào một nhóm người | Báo lỗi theo nguồn dữ liệu, độ dài lịch sử và theo người | Tốt hơn lấy trung bình ở 94% số tài khoản thật | 3 |
| **C3.** Thể hiện trí thông minh và giảm thiểu sai sót | Khoảng thấp–cao, độ tin cậy, lý do; không đưa số khi thiếu dữ liệu; F1 hỏi lại khi chưa chắc | 45/63 cảnh báo ở ba tài khoản demo chuyển sang "Định kỳ" | 3, 4 |
| **C3.** Tạo dữ liệu để phát triển: ngữ cảnh, hành động, kết quả | Lưu gợi ý đã đưa ra, câu trả lời và kết quả thật | Các bảng `classification_feedback`, `anomaly_feedback`, `forecast_log` | 6 |
| **C3.** Đánh giá ngoại tuyến và trực tuyến | Ngoại tuyến: tập kiểm tra mở một lần. Trực tuyến: dự báo lưu trước, đối chiếu sau 7 ngày | Tài khoản trình diễn: lệch 35%, lấy trung bình lệch 41% | 6 |
| **C3.** Giám sát tiêu chí thành công | Màn "Hệ thống đã học gì từ bạn" | Tỷ lệ theo từng tháng của F1, F3, F4 | 6 |
| **C3.** Ghi đè tri thức, tạo tri thức mới | Quy tắc và lựa chọn của người dùng luôn thắng mô hình; xác nhận hoặc bác khoản định kỳ | "Đúng, hằng tháng" / "Không phải" | 2, 4 |
| **C3.** Khắc phục lỗi khi mô hình hỏng hoặc thiếu | Mô hình có phiên bản và mã băm; thiếu thì dùng mức chi trung bình hoặc quy tắc, và ghi rõ trên màn hình | Test tự động cho từng trường hợp | – |
| **C3.** Đạo đức | Dữ liệu tách theo tài khoản; không dùng để huấn luyện chung; không tự chặn hay xóa giao dịch | Test kiểm tra người này không đọc được dữ liệu người khác | – |

## Chỗ còn yếu, nên chủ động nói

- **F1 chưa có đánh giá độc lập.** Bộ dữ liệu 2.220 câu do nhóm biên soạn từ 370 câu gốc. Hai thành viên đang gán nhãn riêng để đo lại.
- **F1 trên sao kê thật mới kiểm với một người.** Khi có tên người nhận: tự phân loại 74% khoản chi, đúng 108/111. Với nội dung SePay thật (không có người nhận): 45%, gần như toàn nạp ví; ngoài phần đó chỉ 6 khoản được tự xếp nên chưa đủ để nói về độ đúng.
- **F1 tự chọn đúng 90% trên tập kiểm tra tự soạn**, thấp hơn mốc 95% đã nhắm.
- **F3 dự báo thấp** trên tài khoản thật: tổng dự báo thấp hơn thực tế 51%, vì có những tuần chi rất lớn khó đoán.
- **F3 cần từ 28 ngày.** Với 7–14 ngày, sai số trên tài khoản thật là 100,6%, không hơn việc đoán 0 đồng.
- **F4 còn hỏi nhiều khoản bình thường.** Đổi lại, mỗi câu trả lời giúp lần sau bớt hỏi.
- Dữ liệu thật là ngân hàng Séc thập niên 1990, không phải ví của người Việt.
