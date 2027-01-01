# Hỏi và đáp khi phản biện

Mỗi câu trả lời gói trong khoảng 30 giây. Dòng "Nếu hỏi tiếp" chỉ dùng khi cần.

### 1. Hệ thống này thông minh ở chỗ nào, khác gì ứng dụng ghi chi tiêu thường?

Có ba điểm: dự đoán điều chưa xảy ra (chi 7 ngày tới), phát hiện khoản khác thói quen của từng người, và khá lên từ cách người dùng sửa.
Mỗi kết quả đi kèm lý do và một hành động.
**Nếu hỏi tiếp:** mở "Hệ thống đã học gì từ bạn", nơi có số theo từng tháng.

### 2. Vì sao cần học máy, dùng quy tắc không được sao?

Nhóm dùng cả hai. Chỗ quy tắc đủ tốt thì dùng quy tắc: nhận diện khoản định kỳ đúng 99,0% trên 890 tài khoản thật. Dự báo và phân loại văn bản
thì quy tắc kém hơn: lấy trung bình sai 123,3%, mô hình sai 74,7%; quy tắc từ khóa đạt Macro-F1 0,32, SVM đạt 0,77 trên bộ tự biên soạn.

### 3. Dữ liệu ở đâu ra? Có phải tự tạo không?

Có hai nguồn. Dự báo học từ 2.700 tài khoản ngân hàng thật trong bộ Berka/PKDD'99, công khai và ẩn danh, cùng 300 người mô phỏng.
Phân loại văn bản học từ câu nhóm tự biên soạn, rồi được thử trên một sao kê MB thật của thành viên (543 giao dịch, không dùng để huấn luyện).
**Nếu hỏi tiếp:** bản sao dữ liệu không ghi giấy phép, nên nhóm không đưa dữ liệu gốc vào kho mã, chỉ lưu nguồn, mã băm và kết quả.

### 4. Ngân hàng Séc thập niên 1990 thì liên quan gì đến người Việt?

Mức tiền và thói quen khác nhau, nên mô hình không học số tiền tuyệt đối. Mọi số được chia cho mức chi trung bình của chính người đó; thứ học được là
nhịp chi: kỳ trả tiền, độ đều, khoản lớn. Nhóm không khẳng định sai số 74,7% đúng cho người Việt. Vì vậy ứng dụng tự đo sai số thật của
từng người dùng và hiển thị cho họ.

### 5. Sai số 74,7% là quá cao, dùng được không?

Đây là tổng sai lệch chia tổng chi, trên những tài khoản có tuần không chi gì rồi có tuần chi rất lớn. Cùng dữ liệu đó, lấy trung bình sai 123,3%.
Với người chi đều hơn như nhóm mô phỏng, sai số là 39,4%. Vì thế màn hình luôn đưa một khoảng: 81% số tuần thật rơi vào khoảng đó.

### 6. Vì sao mô hình dự báo thấp hơn thực tế?

Trên tài khoản thật, tổng dự báo thấp hơn 51%, vì phần lớn tiền nằm ở vài tuần chi rất lớn không có dấu hiệu báo trước. Mô hình tối ưu sai số
của tuần thường gặp. Ứng dụng bù lại bằng cách so **đầu cao** của khoảng dự báo với ngân sách.

### 7. Làm sao biết không bị rò rỉ dữ liệu hay chọn kết quả đẹp?

Chia theo người, không chia theo ngày. Đặc trưng chỉ dùng dữ liệu tới hết ngày dự báo. Mười điều kiện đạt được viết trước, mô hình được khóa ở commit
`0625c64`, rồi tập kiểm tra được mở đúng một lần. Lệnh kiểm tra từ chối chạy lần hai.

### 8. Bản trước báo giảm sai số 86%, giờ lại là 74,7%. Số nào đúng?

Cả hai đúng, trên hai loại dữ liệu. 86,4% là mức **giảm** MAE của bản đầu, đo trên 8 hồ sơ mô phỏng. 74,7% là **sai số** WAPE của bản mới, đo trên
890 tài khoản thật. Nhóm coi số thứ hai là số đáng tin hơn.

### 9. Hệ thống học từ người dùng thế nào? Có huấn luyện lại không?

Không huấn luyện lại mô hình chung theo từng lần bấm, vì một câu trả lời nhầm có thể làm hỏng cho mọi người. Hệ thống học riêng cho từng tài khoản:
F1 nhớ lựa chọn cũ, F4 nhớ khoản bình thường, F3 đối chiếu dự báo với thực tế và sau 4 tuần có thể tự điều chỉnh. Hệ số điều chỉnh chỉ được dùng nếu nó
giảm sai số trên những tuần không dùng để tính ra nó.

### 10. Phân loại trên ngân hàng thật đúng bao nhiêu?

Trên một sao kê thật, khi có tên người nhận, máy tự phân loại 74% khoản chi và đúng 108/111 khoản kiểm được. SePay không gửi tên người nhận, nên với ngân hàng đang nối thật con số là 45%, gần như toàn nạp ví; phần còn lại máy hỏi.
Bản trước tự làm 23% trong điều kiện đó nhưng sai 13 khoản, vì coi mọi dòng "chuyển tiền" là giống nhau.
**Nếu hỏi 97% có cao quá không:** phần lớn nhờ nhớ người nhận (88/88), và trong sao kê này mỗi người nhận chỉ có một mục đích. Riêng mô hình đúng 16/19. Đây là một người dùng, ba danh mục, người thiết kế đã xem trước sao kê. Bốn nhãn phí thẻ được sửa sau khi xem kết quả; theo nhãn ban đầu là 106/111.
**Nếu hỏi tiếp:** mở tài khoản minh chứng đã che tên, đối chiếu ngày, số tiền, mã giao dịch và số dư cuối với file sao kê gốc.
**Lưu ý:** nạp ví được xếp vào Chuyển nội bộ theo quy ước nên không tính vào tỷ lệ đúng. Tiền đầu tư cũng là Chuyển nội bộ, nhưng do chủ tài khoản gán nhãn nên có tính.
**Nếu hỏi vì sao dự báo trên tài khoản này sai xa:** đúng là lệch trung bình hơn 3 lần, chỉ 3/7 tuần nằm trong khoảng. Tiền tiêu qua ví không được theo dõi nên chi tiêu ghi nhận được rất ít và thất thường. Dự báo cần sổ ghi đủ các nguồn tiền; tài khoản này chỉ dùng để kiểm phân loại.

### 11. Người dùng sửa nhầm thì sao?

Sửa lại được. Nếu ba lần chọn gần nhất cho cùng người nhận hoặc cùng nội dung không giống nhau, hệ thống hỏi lại thay vì đoán. Câu trả lời của người này không ảnh hưởng người khác.

### 12. Cảnh báo có phải phát hiện gian lận không?

Không. Điểm bất thường cho biết khoản chi khác thói quen, không phải xác suất gian lận. Hệ thống không chặn hay xóa giao dịch, chỉ nêu lý do và hỏi.

### 13. Tài khoản trình diễn có 20 cảnh báo đã trả lời mà chỉ 1 đáng xem. Vậy là kém?

Đúng là còn hỏi nhiều khoản bình thường, nhất là tháng đầu khi chưa biết thói quen. Số khoản phải trả lời giảm từ 13 xuống 2 rồi 5 trong ba tháng đầu.
Nhóm chọn thà hỏi dư: người dùng mất vài giây trả lời, còn bỏ sót thì họ không biết để sửa.
**Lưu ý:** số này đổi theo ngày dựng dữ liệu; nhìn lại màn hình trước khi thi.

### 14. Tách khoản định kỳ có làm mất cảnh báo thật không?

Có mất một ít. Trên 48 khoản bất thường cài sẵn, bắt được 43 thay vì 45 (từ 94% còn 90%). Hai khoản bị bỏ qua có cùng nội dung, cùng số tiền và cách
nhau 34 ngày, tức trông giống hệt một hóa đơn tháng. Khoản định kỳ tăng giá trên 25% thì vẫn được báo.

### 15. Vì sao không dùng ChatGPT hay học sâu?

Dữ liệu chi tiêu là dữ liệu riêng tư, nên nhóm giữ mọi tính toán trên máy chủ. Mô hình nhỏ chạy nhanh, giải thích được và kiểm tra lại được. Với vài
trăm giao dịch mỗi người, học sâu chưa có lợi thế rõ. Khi có nhiều câu giao dịch thật, nhóm sẽ thử mô hình ngôn ngữ nhỏ cho F1.

### 16. Tiết kiệm có phải trí tuệ nhân tạo không?

Phần tính là số học, kiểm tra được bằng tay. Nó thuộc hệ hỗ trợ quyết định: lấy thu chi thật, tạo ba phương án, đề xuất một, và người dùng chọn. Đề xuất
dựa trên tháng tiết kiệm nhất của chính họ, không bao giờ cắt quá một nửa một nhóm, và không đụng tiền nhà, sức khỏe, học tập.

### 17. Khác gì MoMo, MISA, Money Lover?

Theo trang giới thiệu của họ (đọc ngày 31/12/2026), nhóm không thấy ứng dụng nào nêu dự báo chi 7 ngày có khoảng thấp–cao, hoặc kế hoạch tiết kiệm nhiều
phương án tính từ lịch sử. Họ mạnh hơn hẳn về liên kết ngân hàng, quy mô và trải nghiệm. Nói "không thấy nêu", đừng nói "họ không có".

### 18. Bảo mật và riêng tư ra sao?

Mật khẩu được băm, phiên đăng nhập có hạn, mọi truy vấn lọc theo tài khoản và có test kiểm tra việc tách người dùng. Dữ liệu cá nhân không vào kho mã và
không dùng để huấn luyện. Đây là bản chạy trên máy, chưa được kiểm định để vận hành công khai.
