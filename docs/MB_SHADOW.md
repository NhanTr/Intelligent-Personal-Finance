# Thử nghiệm cá nhân hóa Sổ Mây trên một ví MB

Bản thử chạy song song theo lô trên máy cá nhân. Bốn mô hình chung, giao diện, HTTP API và sổ thật giữ nguyên. Mã nguồn gốc ở `465a2e3`. Không phát hành dự báo tuần.

## Cách chạy

Dùng Python 3.12 và môi trường của dự án. Chỉ dùng bản sao kê MB đã đối chiếu được tổng tiền và từng số dư. Cần đúng một ví MB live trong SQLite, có giao dịch trùng với sao kê. Tệp nhãn dùng định dạng của `scripts/load_statement.py`. Ghi đè đường dẫn mặc định bằng `--labels` và `--db` nếu cần.

```powershell
.venv\Scripts\python -m pytest tests/test_mb_shadow.py
.venv\Scripts\python scripts/mb_shadow.py $saoKe --phase development
.venv\Scripts\python scripts/mb_shadow.py $saoKe --phase freeze
.venv\Scripts\python scripts/mb_shadow.py $saoKeMoi --phase future
```

- Mỗi lần chạy đọc SQLite với `mode=ro` và `query_only`. Máy chủ thử dùng SQLite tạm, bộ phát giao dịch giả lập và bộ ghi thông báo cục bộ. Không gọi ngân hàng. Tệp sao kê, nhãn và bản khóa trong `data/private` phải luôn nằm ngoài Git.
- Đối chiếu theo mã tham chiếu, chiều, số tiền và kiểm tra ngày. Dừng nếu trùng khóa, sai ngày hay có giao dịch SePay trong kỳ bị thiếu trên sao kê. Lấy nội dung SePay thực khi có, nếu thiếu thì dựng từ sao kê và bỏ cột đối tác.
- Bản khóa lưu thời điểm, mã băm phiên bản, mã băm lịch sử và số tổng hợp. Sau khi khóa, dùng sao kê nối dài cùng lịch sử và nhãn tương ứng. Bản tương lai chỉ chấm giao dịch sau mốc khóa và tháng đầy đủ mới. Nếu lịch sử thay đổi, tách đợt nghiên cứu mới. Không coi nhãn tay không có thời điểm ở phần mới là tín hiệu đã biết. Không tính lại câu hỏi tự soạn như kiểm chứng độc lập.
- Không có tác vụ nền hay cơ chế tự bật. Trước khi xét áp dụng riêng từng tính năng, phải có dữ liệu độc lập cho thấy lợi ích so với cả mô hình hiện hành và lịch sử chuẩn hóa. Cần kiểm tra số lần tự xếp sai, cảnh báo quan trọng và độ đúng của câu trả lời trước khi triển khai.

## Phương pháp

Cả ba cấu hình cùng nhận luồng MB theo ngày. A dùng ứng dụng gốc và các xác nhận trong ứng dụng. B bổ sung nhãn sao kê thủ công, ưu tiên nhãn ứng dụng. C dùng lịch sử B, xếp hạng gợi ý theo số tiền, giờ, thứ, chu kỳ và độ gần, hiệu chỉnh phần chi còn lại theo sai số tháng đã đóng và điều chỉnh ngưỡng bất thường khi có phản hồi. Giao dịch mơ hồ vẫn cần xác nhận. C không hạ cấp cảnh báo HIGH hoặc CRITICAL.

Đồng bộ và ghi dự đoán trước khi sửa. Với nhãn tay lịch sử không có dấu thời gian, giả định người dùng sửa cuối ngày. Đây là đánh giá hồi cứu trên một người đã tham gia phát triển. Số liệu không đại diện cho người Việt nói chung.

## Kết quả hồi cứu

543 giao dịch, trong đó 34 giao dịch khớp SePay. Sau đối chiếu có 5 nhãn từ ứng dụng, 265 nhãn thủ công, 160 nhãn theo quy ước và 113 dòng chưa có nhãn. 3 nhãn ứng dụng thay thế quy ước cũ.

| Chỉ số | A | B | C |
|---|---:|---:|---:|
| F1 chi, tự xếp trên tất cả 363 khoản | 44,63% | 45,18% | 45,18% |
| F1 chi, đúng trong số tự xếp có nhãn | 5/7 | 7/9 | 7/9 |
| F1 chi, số cần sửa trong số có nhãn | 2 | 2 | 2 |
| F1 chi, đúng gợi ý đầu trên khoản chờ có nhãn | 0/198 | 112/196 | 127/196 |
| F1 chi, đúng trong ba gợi ý | 1/198 | 147/196 | 190/196 |
| F1 thu, tự xếp trên tất cả 180 khoản | 7,22% | 22,22% | 22,22% |
| F1 thu, đúng trong số tự xếp có nhãn | Chưa có nhãn | 25/25 | 25/25 |
| F1 thu, đúng trong ba gợi ý | 9/65 | 12/40 | 39/40 |
| F3 WAPE, chỉ loại chuyển nội bộ đã xác minh | 79,34% | 33,54% | 40,03% |
| F3 WAPE, giả định loại cả các khoản theo quy ước | 201,10% | 36,72% | 49,51% |
| F4 số lượt đánh dấu trên 317 khoản | 25 | 26 | 26 |
| F6 ý định đứng đầu trên câu tự soạn | 7/7 | 7/7 | 7/7 |
| F6 trả lời đúng ngay, gồm thời gian và số tiền | 6/7 | 6/7 | 7/7 |

- F1 chỉ chấm độ đúng trên khoản có nhãn. Số danh mục thực tế ít nên Top-3 dễ cao. Lợi ích của C nằm ở gợi ý, chưa có cải thiện tự xếp.
- F3 dùng 24 mốc ngày 5, 10, 15, 20 trong sáu tháng 7–12/2026. WAPE là tổng sai số tuyệt đối chia tổng chi thực, càng thấp càng tốt, có thể vượt 100%. A chưa có phần lớn nhãn lịch sử nên nhận diện sai nhiều khoản chuyển. Phép thử phụ bỏ 138 khoản theo quy ước trong sáu tháng chấm và điều chỉnh cả lịch sử tương ứng. Chưa có ngân sách thật để chấm cảnh báo. Hiệu chỉnh C kém hơn B.
- F4 chưa có nhãn bất thường MB để chấm độ hữu ích, precision hay recall. Từ 5 phản hồi trước đó mới xét chỉnh ngưỡng. Chỉ tính precision khi có ít nhất 10 cảnh báo được trả lời, recall khi có đủ nhãn mọi khoản và ít nhất 10 bất thường. Các ngưỡng này là quy ước thử nghiệm. F4.1 xử lý 363 khoản tiền ra, giữ nguyên 17 trường hợp mức cao hoặc nghiêm trọng trong phạm vi chấm. Điểm bất thường không kết luận gian lận.
- F6 dùng 3 ví dụ AI bổ sung cách nói về MB trong môi trường tạm và 7 câu thử riêng, so khớp sau che số và ngày. Với ý định chỉ định, cả ba trả lời đúng 7/7 theo dữ liệu trong sổ thử. Chưa có kiểm chứng bằng câu hỏi độc lập từ người dùng.
- F2 lưu và đọc lại ngân sách mẫu, F5 trả ba phương án có tổng chi giảm hoặc bằng nhau. Không thấy hóa đơn định kỳ đang hoạt động ở ngày chốt. Phép thử riêng ghép một chuỗi hóa đơn giả lập vào lịch sử MB để kiểm tra phát hiện.
- 11.135 khoản mô phỏng riêng cho 10 nhóm KSMS 2024. Lấy mẫu thứ và giờ theo MB, giữ tổng theo nhóm chi với sai lệch lớn nhất 0,423%. Không cộng mẫu mô phỏng vào kết quả MB. Không mở lại tập kiểm thử ML cuối.

**Quyết định** — Giữ cả bốn phiên bản chung đang phục vụ. Chưa có giao dịch độc lập sau khi khóa tại lần kiểm tra đầu tiên.
