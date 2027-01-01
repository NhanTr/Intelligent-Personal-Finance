# F2.1 · Vì sao chi tiêu tăng?

Trên **Tổng quan**, dùng nút tháng trước hoặc tháng sau trong thẻ biến động. Bấm một danh mục để xem hai kỳ, số lần chi, trung bình mỗi lần và các giao dịch làm căn cứ. Chọn một giao dịch để mở chi tiết. Thẻ dùng tháng chứa ngày kết thúc kỳ đã chọn hoặc ngày hiện tại của tài khoản. Việc đổi tháng trên thẻ chỉ đổi phần phân tích này.

## Cách đọc

- So từ ngày 1 tới cùng số ngày của tháng trước. Nếu ngày chốt là 31/03 và tháng 2 có 28 ngày, cả hai kỳ dừng ở ngày 28. Khoảng so sánh của thẻ có thể khác biểu đồ theo kỳ tùy chọn.
- Chỉ tính các giao dịch chi của chủ tài khoản, bỏ chuyển nội bộ đã xác nhận. Nhóm theo danh mục chuẩn để khớp thống kê. Tên danh mục riêng hiện trên từng giao dịch. Các khoản cần xác nhận vẫn tham gia phép cộng, do đó mức tăng theo danh mục có thể thay đổi khi sửa nhãn.
- Với số lần chi N và giá trị trung bình A, phần do tần suất bằng (N mới − N cũ) × (A cũ + A mới) / 2. Phần do mức tiền bằng chênh lệch tổng trừ phần tần suất đã làm tròn. Cách chia đều tương tác này tránh đếm hai lần. Nếu một kỳ không có khoản chi, chỉ nêu phát sinh hoặc ngừng chi.
- Điểm Z bền vững bằng 0,67449 × (chi kỳ này − trung vị) / MAD. MAD là trung vị độ lệch tuyệt đối so với trung vị. Dùng 6 kỳ đủ ngày gần nhất trong 12 tháng trước, kể cả kỳ chi 0 nếu đã theo dõi. Khi tăng so với tháng trước, từ 2 là cao hơn thói quen, từ 3,5 là bất thường. Chưa đủ kỳ hoặc MAD bằng 0 thì bỏ chấm điểm. Tổng và từng danh mục có điểm riêng.
- Phép phân rã giải thích biến động số học. Chỉ gắn nhãn GrabFood, ShopeeFood hoặc beFood khi ghi chú hoặc nội dung ngân hàng nhận diện được đúng một dịch vụ và danh mục ăn uống đã rõ. Không suy ra số đơn hàng từ số giao dịch.

## Trình diễn

Với dữ liệu mẫu K1, đăng nhập user_003 và so 1–21/08/2026 với 1–21/07/2026. Mức tăng ròng là 1.222.000đ. Ăn uống tăng 725.000đ, gồm 413.252đ do số lần và 311.748đ do mức tiền. Kiểm tra 26 và 22 giao dịch trong hai tab.

Với tài khoản qa_a, bản sao chỉ chạy trên máy đã có DB SePay MB, sao kê và tệp nhãn cục bộ. Chạy từ thư mục dự án sau khi build Flutter Web.

```powershell
python scripts/seed_spending_demo.py 'D:\du-lieu\sao-ke.xlsx'
python scripts/seed_spending_demo.py --serve
```

Lệnh đầu tạo DB mới và yêu cầu mật khẩu riêng. Nếu đã có bản sao thì chỉ chạy lệnh thứ hai. Mở http://localhost:8514 và dùng tài khoản cá nhân qa_a. Bản sao đối chiếu mã tham chiếu, chiều, số tiền và ngày, giữ nhãn đã xác nhận trong ứng dụng, không coi nhãn điền sẵn là chuyển nội bộ đã xác minh. Giao dịch từ sao kê được che thông tin cá nhân bằng bộ xử lý sẵn có. Ghi chú riêng không được chép. DB không chứa khóa kết nối hoặc phiên đăng nhập của tài khoản gốc. Bản xem không chạy đồng bộ, từ chối sửa sổ. Số tiền, ngày và nhãn vẫn là dữ liệu riêng tư. Không đưa DB, mật khẩu, ảnh giao dịch hay sao kê lên GitHub.

## Đánh giá

Chạy `python scripts/evaluate_spending_drivers.py` để tạo 300 sổ giả lập cố định, gồm 100 đối chứng, 100 tăng tần suất và 100 tăng mức tiền. Mỗi sổ có ba danh mục và sáu tháng lịch sử. Trong 900 lần chấm có 179 dương tính đúng, 29 dương tính giả và 21 trường hợp bỏ sót. Precision 86,06%, recall 89,50%, F1 87,75%. Trong 200 sổ có can thiệp, danh mục được tăng đứng đầu ở 96,5% và yếu tố được can thiệp đóng góp nhiều nhất ở 99,5%.

Các số trên chỉ mô tả kịch bản giả lập. Dữ liệu MB được dùng để đối soát số tiền và nhãn, chưa có nhãn độc lập về tháng tăng bất thường để tính precision hoặc recall thực tế.
