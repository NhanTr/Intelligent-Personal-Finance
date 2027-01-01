# Kịch bản trình bày

Dùng tài khoản trình diễn mô phỏng, mở từ tối hôm trước để nhìn quen số. Số trong ngoặc là ví dụ của ngày 01/01/2027.
**Dữ liệu dựng lại theo ngày chạy nên số sẽ khác: đọc số trên màn hình, không đọc số trong kịch bản.**

## Chuẩn bị (15 phút trước)

1. Dựng dữ liệu tới đúng hôm nay và mở máy chủ (khoảng hai phút):

   ```powershell
   uv run python scripts/seed_showcase.py --reset --serve
   ```

2. Mở `http://localhost:8508`, bấm **Dùng tài khoản hiện có**, đăng nhập `trinhdien` / `trinhdien`.
3. Kiểm tra: tên ở thanh bên là "Dữ liệu mô phỏng"; Tổng quan có nút **Lập ngân sách**; Cảnh báo có ít nhất một khoản cần xem.
4. Phóng trình duyệt 110–125%, tắt thông báo, đóng mọi tab cá nhân.
5. Mở sẵn slide và video dự phòng ở cửa sổ khác.

Đã bấm "Áp dụng" khi tập thì chạy lại bước 1 để có dữ liệu sạch.

## Bản 10 phút

### 00:00–01:30 · Khoa · Bài toán (slide 1–3)

> Ứng dụng ghi chi tiêu nào cũng cho biết tiền **đã** đi đâu. Người dùng cần biết ba điều tiếp theo: cuối tháng chi hết bao nhiêu, khoản nào
> lạ, và nên cắt giảm ở đâu. Sổ Mây trả lời ba câu đó, và càng dùng càng hiểu người dùng hơn.

Nêu ba thành phần: ứng dụng Flutter, máy chủ FastAPI với SQLite, và các mô hình chạy ngay trên máy chủ, không gọi dịch vụ AI bên ngoài.

### 01:30–06:30 · Duy · Sáu bước trên ứng dụng

Câu mở đầu: "Đây là một người dùng mô phỏng đã ghi chi tiêu bốn tháng. Mọi con số do hệ thống tính thật từ dữ liệu này."

| Bước | Thời gian | Thao tác | Nói gì |
|---:|---|---|---|
| 1 | 40 giây | Dừng ở **Tổng quan**, chỉ thẻ **Hôm nay bạn nên biết** | "Ứng dụng nói ngay việc cần làm: khoản sắp đến hạn (tiền thuê nhà 3/1), hai giao dịch cần chọn danh mục, một khoản chi khác thói quen." |
| 2 | 60 giây | **Thu chi → Thêm giao dịch** → số tiền `150000`, ghi chú `Đi chợ` → chờ gợi ý → **Lưu** | "Lần đầu máy không chắc nên hỏi, người này chọn 'Đi chợ' là Ăn uống. Từ đó hệ thống tự chọn và ghi rõ lý do. Lựa chọn của người dùng luôn thắng mô hình." |
| 3 | 60 giây | **Phân tích → Dự báo** | "Dự kiến chi cả tháng này (14,5 triệu), có khoảng thấp–cao, tách khoản định kỳ sắp tới khỏi chi khác. Nếu đã đặt ngân sách, ứng dụng báo khả năng vượt và mức nên giữ mỗi ngày." |
| 4 | 50 giây | **Cảnh báo** → đọc lý do của khoản sửa xe → **Đúng · cần xem xét** → mở **Định kỳ** | "Khoản này gấp nhiều lần mức thường chi nên được đánh dấu. Tiền nhà cũng lớn, nhưng hệ thống biết đó là khoản hằng tháng nên không làm phiền." |
| 5 | 60 giây | **Tiết kiệm** → mục tiêu `20000000` → chỉ ba phương án → **Áp dụng “Vừa sức”** | "Giữ nguyên cách chi thì mất 30 tháng. Phương án vừa sức chỉ yêu cầu đi nửa đường tới tháng tiết kiệm nhất của chính họ, và còn 9 tháng." |
| 6 | 30 giây | **Tổng quan** (đã có số còn được tiêu mỗi ngày) → **Cài đặt** → **Hệ thống đã học gì từ bạn** | "Quyết định vừa rồi thành ngân sách hằng ngày. Còn đây là bằng chứng hệ thống học: hơn hai mươi lựa chọn của người này đã được dùng lại gần sáu mươi lần." |

### 06:30–08:45 · Nhân · Số đo (slide 5–7)

> Bản dự báo thứ hai của nhóm rất tốt trên dữ liệu tự tạo. Khi thử trên tài khoản ngân hàng thật, nó **kém hơn cả cách lấy trung bình**.
> Vì vậy nhóm huấn luyện lại, với 2.700 tài khoản thật.

- Chia theo người, viết mười điều kiện đạt trước, rồi mở tập kiểm tra đúng một lần.
- Trên 890 tài khoản chưa từng dùng: sai số 74,7%; lấy trung bình 123,3%; bản cũ 173,0%.
- Tốt hơn lấy trung bình ở 94% số tài khoản.
- Cảnh báo: 63 còn 18 khoản cần xem ở ba tài khoản demo. Cái giá: bắt được 43 thay vì 45 trong 48 khoản bất thường cài sẵn.

### 08:45–10:00 · Khoa · Giới hạn và kết luận (slide 8–9)

Nói hai giới hạn trước khi bị hỏi: dự báo còn thấp hơn thực tế ở những tuần chi rất lớn, và F1 đang chờ đánh giá bằng nhãn độc lập.

> Sổ Mây không chỉ dự đoán. Nó đưa lý do, cho người dùng quyết định, rồi dùng chính quyết định đó và kết quả thật để tốt hơn.

## Bản 3 phút

| Thời gian | Người | Nội dung |
|---|---|---|
| 0:00–0:25 | Khoa | Bài toán: biết tiền đã đi đâu là chưa đủ |
| 0:25–1:50 | Duy | Bước 1, bước 3 và bước 5, mỗi bước khoảng 28 giây |
| 1:50–2:35 | Nhân | Màn "Hệ thống đã học gì từ bạn"; 74,7% so với 123,3% trên 890 tài khoản thật |
| 2:35–3:00 | Khoa | Một giới hạn và câu kết |

## Khi có sự cố

| Sự cố | Làm ngay |
|---|---|
| Mất mạng | Không ảnh hưởng: máy chủ, dữ liệu và mô hình đều ở trên máy. Không demo đăng nhập Google hay đồng bộ ngân hàng. |
| Trang trắng hoặc không vào được | Tải lại trang. Vẫn lỗi thì mở lại máy chủ: `uv run python scripts/seed_showcase.py --serve` (dùng lại dữ liệu cũ, vài giây). |
| Cổng 8508 bị chiếm | Thêm `--port 8518`, mở `http://localhost:8518`. |
| Máy hỏng | Dùng máy thứ hai đã dựng sẵn dữ liệu và chạy thử. |
| Không chạy được gì | Chiếu [video sáu bước](demo/sau-buoc.webm) (hơn một phút, có chú thích) hoặc các [ảnh từng bước](demo/), vẫn nói theo cột "Nói gì". |

Không dùng video cũ `docs/issue-27/demo/so-may-f1-f5.webm`: nó quay giao diện và mô hình trước đây.
Ảnh và video được quay trước khi đổi mô hình phân loại: bước 2 còn dùng "Bánh mì" và bước 6 còn hiện 79%. Khi phải dùng chúng, nói đó là bản trước.
Sáu bước đã được chạy thử trọn vẹn khi chặn toàn bộ kết nối ra ngoài máy.

## Không làm trong buổi demo

- Nhập CSV: ứng dụng không còn chức năng này.
- Mở tài khoản cá nhân, trang ngân hàng hoặc tệp cấu hình. Ngoại lệ duy nhất: **tài khoản minh chứng** đã che tên, khi hội đồng hỏi về dữ liệu thật
  (`uv run python scripts/load_statement.py <SAO_KE.xlsx> --serve`, cổng 8510, chạy trên máy chủ sao kê).
- Đọc mã nguồn. Nếu hội đồng muốn xem, mở `src/finance_ml/recurring.py`: ngắn và dễ giải thích nhất.
