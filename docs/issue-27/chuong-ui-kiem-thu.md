# Giao diện và kiểm thử Sổ Mây

## Thiết kế và luồng dữ liệu

Sổ Mây giúp người dùng ghi thu chi, theo dõi chênh lệch theo kỳ, xem dự báo chi, phản hồi cảnh báo và so sánh thời gian tiết kiệm. Giao diện bàn giao cho kiểm thử tích hợp là Streamlit. Nó dùng HTTP để gọi FastAPI, lưu giao dịch, thiết lập và phản hồi vào SQLite, rồi hiển thị dự báo và cảnh báo từ model v1.0.0. Phiên đăng nhập xác định tài khoản cho từng yêu cầu. Số tiền hiển thị theo VND và ngày giờ theo UTC+7 khi trình bày mốc của bản demo.

Bản ghi minh họa dùng manifest `k1_synthetic_three_users` v1.0.0 gồm 1.191 giao dịch mô phỏng. Tài khoản U001 dùng cho thao tác. Tệp CSV tháng 11 phục vụ đối soát dashboard, còn gốc dự báo của manifest nằm trong tháng 8. Hai khoảng thời gian được ghi riêng khi trình bày.

## F1 · Đăng nhập, thu chi và CSV

Đăng nhập bằng tài khoản demo rồi vào **Thu chi**. Giao dịch tạm có mã, dấu thời gian và số tiền nguyên VND. Sau khi lưu, lọc cùng ngày để nhìn lại giao dịch. Xóa yêu cầu xác nhận. Trong chế độ **Nhập CSV**, phản hồi cho biết số dòng được nhận hoặc lỗi. Video xóa giao dịch tạm rồi nhập `contracts/samples/http_stats_duy.csv`, giao diện báo nhận **7 dòng**. Bộ QA xác nhận CSV lỗi giữa tệp không ghi một phần và lần nhập trùng không tạo bản sao. [Ảnh CSV](demo/f1-csv.png) · [T01–T15 và T31–T35](../../qa/issue-26/cases.csv)

## F2 · Thống kê

Dashboard cho chọn kỳ và hiển thị tổng thu, tổng chi, chênh lệch, xu hướng và chi theo danh mục. Kỳ 01–30/11/2026 trong bản demo có **8.000.000 VND thu**, **750.000 VND chi** và **7.250.000 VND chênh lệch**. Chuyển nội bộ không cộng vào tổng thu hoặc tổng chi. [Ảnh dashboard tháng 11](demo/f2-dashboard.png) · [T16–T17, T37 và T38](../../qa/issue-26/cases.csv)

## F3 · Dự báo chi bảy ngày

Giao diện hiển thị gốc dự báo 21/08/2026 và tổng chi dự kiến **709.187 VND** cho 22–28/08/2026 trên bản demo. Khi lịch sử thiếu, giao diện báo điều kiện chưa đủ. Khi bundle thiếu hoặc hỏng và lịch sử đủ, dự báo dùng tổng chi bảy ngày lịch sử theo bộ kiểm thử. [Ảnh dự báo](demo/f3-forecast.png) · [T21–T23 và T40](../../qa/issue-26/cases.csv)

## F4 · Cảnh báo và phản hồi

Người dùng mở một cảnh báo, đọc ngữ cảnh rồi chọn **Đúng** hoặc **Sai**. Demo cho thấy xác nhận lưu SQLite sau khi người dùng chọn **Đúng**. Bằng chứng kỹ thuật kiểm tra phản hồi lưu được sau restart, không ghi nhãn từ bản cảnh báo cũ và không báo lưu thành công khi mất kết nối. Nhãn phản hồi dùng để ghi nhận đánh giá của người dùng đối với cảnh báo. [Ảnh xác nhận](demo/f4-feedback.png) · [T24–T26 và T30](../../qa/issue-26/cases.csv)

## F5 · Tiết kiệm

Ba kịch bản giữ mức chi, giảm 10% và giảm 20% chi tùy chọn. Với mục tiêu 12 triệu VND, đã có 2 triệu, thu 8 triệu, chi thiết yếu 4 triệu và chi tùy chọn 3 triệu mỗi tháng, kết quả lần lượt là **10, 8 và 7 tháng**. Chi tùy chọn sau điều chỉnh được làm tròn về VND nguyên. Thời gian luôn làm tròn lên theo số tháng cần để đủ phần còn thiếu. Bộ QA còn kiểm tra đạt mục tiêu từ đầu và trường hợp dòng tiền không đủ. [Ảnh kịch bản](demo/f5-savings.png) · [T18–T20, T27 và T39](../../qa/issue-26/cases.csv)

## Kết quả QA và giới hạn

Trong #26, nhóm chạy **42/42 ca đạt**, gồm **39/39 ca quan trọng**. Ma trận lưu SHA, môi trường, bước, kết quả và bằng chứng từng ca. Lượt kiểm tra này không ghi nhận mất dữ liệu, truy cập chéo hoặc lỗi chặn demo. Bộ ảnh tích hợp xác nhận dashboard hiển thị tại chiều rộng 1.440 px và 390 px. PR #44 bàn giao bản Flutter với dữ liệu mẫu cho mục đích minh họa giao diện.

Đo API sau khi nạp model, trên một tài khoản demo, 20 yêu cầu liên tiếp cho mỗi API. Dự báo có p95 **73,4 ms** và tối đa **74,3 ms**. Cảnh báo có p95 **136,1 ms** và tối đa **137,5 ms**. Cả 40 lượt đều dưới 3 giây trong môi trường ghi ở hồ sơ #26. Các giá trị này đo tốc độ phản hồi, phần đánh giá chất lượng ML thuộc #19.

Hồ sơ #26 ghi **0 lượt thử người dùng tự nguyện** và tiêu chí này được miễn trong phạm vi #26. Quan sát giao diện của chương này đến từ các lượt kiểm thử kỹ thuật với dữ liệu tổng hợp. [Hồ sơ QA](../../qa/issue-26/README.md) · [40 số đo](../../qa/issue-26/evidence/latency.json) · [Thử người dùng](../../qa/issue-26/volunteer-trial.md)
