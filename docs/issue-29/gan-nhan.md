# Gán nhãn độc lập cho chức năng phân loại

Dành cho Nhân và Duy. Mỗi người mất khoảng 40 phút. Mục đích: đo F1 bằng câu mà người làm mô hình không viết ra.

## Cách làm

1. Sao chép [mau-gan-nhan.csv](mau-gan-nhan.csv) thành `labels-duy.csv` hoặc `labels-nhan.csv`. Xóa các dòng ví dụ.
2. Ghi **ít nhất 100 nội dung**, đúng như bạn sẽ gõ khi ghi chi tiêu hoặc thấy trong tin nhắn ngân hàng. Khoảng 85 khoản chi và 15 khoản thu.
3. Chọn danh mục theo bảng dưới. Phân vân thì chọn cái bạn thật sự muốn thấy trong sổ của mình.
4. Trao đổi tệp nhưng **che cột `danh_muc`**: mỗi người gán nhãn thêm 30 câu đầu của người kia. Lưu thành tệp thứ hai. Phần này đo mức đồng thuận.
5. Chạy lệnh ở cuối trang, rồi gửi kết quả cho Khoa.

## Để kết quả có giá trị

- Không mở `data/classification/` trước khi gán xong. Đó là dữ liệu huấn luyện.
- Không gõ thử vào ứng dụng rồi sửa câu theo gợi ý.
- Giữ nguyên cách viết tự nhiên: viết tắt, không dấu, sai chính tả đều được.
- Thay tên người, số điện thoại và số tài khoản thật bằng tên bịa.
- Không bỏ câu khó. Nếu mọi câu đều dễ thì con số không nói lên điều gì.

## Danh mục

| Mã | Tên | Ví dụ |
|---|---|---|
| `food` | Ăn uống | bữa ăn, đi chợ, cà phê |
| `transport` | Di chuyển | xăng, gửi xe, vé xe |
| `housing` | Nhà ở | tiền thuê, sửa nhà |
| `utilities` | Hóa đơn | điện, nước, internet |
| `shopping` | Mua sắm | quần áo, đồ dùng |
| `entertainment` | Giải trí | phim, du lịch |
| `health` | Sức khỏe | thuốc, khám bệnh |
| `education` | Học tập | học phí, sách |
| `salary` | Lương (chỉ khoản thu) | lương tháng |
| `bonus` | Thưởng (chỉ khoản thu) | thưởng Tết |
| `other` | Khác | không thuộc nhóm nào, hoặc đọc không đoán được |

## Chấm điểm

```powershell
uv run python scripts/score_labels.py labels-duy.csv labels-nhan.csv
```

Lệnh chỉ đọc tệp và in kết quả: tỷ lệ đúng ở gợi ý đầu, đúng trong ba gợi ý, tỷ lệ tự chọn và độ đúng của phần tự chọn, từng danh mục, và mức đồng thuận giữa hai người
(Cohen's kappa). Câu trùng với dữ liệu huấn luyện bị loại và được đếm riêng.

Dùng kết quả này để **báo cáo**. Nếu muốn dùng các câu để huấn luyện lại, phải giữ riêng một nửa làm tập kiểm tra.
