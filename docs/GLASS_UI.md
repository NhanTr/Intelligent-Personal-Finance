# Sổ Mây — kính sáng

Giao diện Flutter dùng nền trắng–xanh, bề mặt kính, Inter và bốn mục Tổng quan / Thu chi / Ví / Phân tích. Dự báo, Cảnh báo và Tiết kiệm là các tab trong Phân tích. Cài đặt và hướng dẫn bắt đầu nằm ở sidebar desktop hoặc menu tài khoản mobile. Giữ lựa chọn theme cũ; người dùng chưa chọn dùng sáng.

## Người mới

Chọn cách theo dõi → chuẩn bị ví/token SePay → chọn tài khoản ngân hàng nếu cần → số dư ban đầu → kiểm tra đồng bộ và hoàn tất. Tiền mặt bỏ qua bước chọn ngân hàng. Các thao tác đã lưu không bị mất khi tải lại trang; tiến độ được suy ra từ ví và kết nối của user. Thiết lập sau không tự chọn loại ví. Tài khoản có ví từ trước không bị ép vào wizard nếu chưa chọn chế độ.

Trang Ví tập trung vào số dư và ví; bấm Liên kết ngân hàng mở cấu hình SePay, Quản lý nâng cao mở quy tắc/chuyển nội bộ/lịch sử. API token vẫn thuộc tài khoản SePay của từng user, không phải Bank Hub. Đồng bộ hoàn tất dựa trên server, không dựa trên việc bấm nút.

## API

GET /onboarding bổ sung has_wallets và steps gồm id/complete cho choose_mode, setup_wallets, opening_balance, first_sync. PUT /onboarding chấp nhận tracking_mode null hoặc bỏ qua để lưu dismissed trước khi chọn. Không migration DB. Giữ xác thực owner và CSRF.

## Thiết kế và khả năng tiếp cận

Thành phần GlassSurface dùng nền bán trong suốt với chữ navy, viền và bóng nhẹ; blur chỉ dành cho thẻ nổi bật. Không blur theo từng dòng danh sách. Cài đặt Giảm hiệu ứng lưu trên thiết bị. Nút và ô nhập giữ kích thước dễ thao tác, trạng thái lỗi dùng văn bản. Mốc số dư hiển thị theo giờ Việt Nam, phần ISO nằm trong Thời điểm nâng cao. Dialog nhập số dư không đóng khi bấm ngoài.

### Khoảng cách và nút

Các hằng số nằm trong `SomayGap` (`mobile/lib/src/design.dart`); màn hình mới dùng lại, không tự đặt số khác.

| Hằng số | Giá trị | Dùng cho |
|---|---|---|
| `line` | 4px | Dòng phụ đi liền dòng chính |
| `control` | 8px | Giữa các nút, chip trong một nhóm |
| `field` | 12px | Giữa các ô nhập |
| `block` | 16px | Giữa các khối, giữa tiêu đề và nội dung |
| `section` | 24px | Giữa các phần trong một khối lớn |

- `ScreenContent` đã tự cách 16px giữa các khối. Không chèn thêm `SizedBox` vào `children`.
- Mọi nút cao tối thiểu 48px. Mỗi nhóm có tối đa một nút tô màu, là việc chính của khối đó. Việc phụ dùng nút viền hoặc nút chữ. Việc khó hoàn tác như ngắt kết nối dùng chữ đỏ.
- Nhóm nút dùng `ActionRow`: máy tính nằm cùng hàng và rộng theo chữ, điện thoại thì nút chính trải hết chiều ngang.
- Số tiền giao dịch dùng `EntryAmount`: có dấu, có màu, canh phải để dễ so sánh. Nhóm số tổng dùng `AmountSummary`.
- Thông báo dùng `showNotice`, rộng tối đa 480px trên máy tính.
- Thời gian hiển thị qua `friendlyTime`, không đưa chuỗi ISO ra giao diện.
- Điểm và phiên bản mô hình nằm trong phần Chi tiết kỹ thuật thu gọn.

## Kiểm tra thủ công

- Đăng nhập Google khi có cấu hình; hoặc dùng tài khoản thử qa_a / 123456789123 trên database thử.
- Bỏ qua khi chưa chọn; reload; Thiết lập ví; tiền mặt → tạo ví → nhập số dư → hoàn tất.
- Ngân hàng/cả hai: thử token sai, chọn tài khoản, số dư, đồng bộ lỗi/thành công; không báo hoàn tất khi chưa sync.
- Chuyển bốn mục và ba tab, kiểm tra bộ lọc, thêm/sửa/xóa tiền mặt và khóa giao dịch ngân hàng.
- Kiểm tra 390/768/1360/1920px, sáng/tối, chữ phóng lớn, focus bàn phím và giảm hiệu ứng.
- Google live và giao dịch MB live cần nghiệm thu riêng; provider mô phỏng không chứng minh ngân hàng thật đã đồng bộ.

## Luồng ngân hàng có hướng dẫn

Nút Liên kết ngân hàng / Quản lý kết nối mở wizard riêng gồm Chuẩn bị → Kết nối → Tài khoản → Số dư → Kiểm tra. Màn hình chính giữ trạng thái, lần kiểm tra và nút lấy giao dịch mới; cấu hình kỹ thuật nằm trong Quản lý nâng cao. Chi tiết: [GUIDED_BANK_LINK.md](GUIDED_BANK_LINK.md).
