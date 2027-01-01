# Sổ Mây · Liquid Glass

Sổ Mây có bốn mục chính gồm **Tổng quan**, **Thu chi**, **Ví** và **Phân tích**. Từ 900 px, thanh điều hướng nằm bên trái. Trên màn hình hẹp hơn, thanh điều hướng nổi ở cuối màn hình và menu tài khoản chứa Cài đặt cùng hướng dẫn bắt đầu. Giao diện mặc định là sáng và ứng dụng ghi nhớ lựa chọn trên thiết bị.

![Tổng quan trên máy tính với số dư, hạn mức hôm nay và nút thêm giao dịch](liquid-glass/overview.png)

| Tổng quan trên điện thoại | Thu chi trên điện thoại |
|---|---|
| ![Các chỉ số hôm nay và báo cáo theo kỳ](liquid-glass/mobile.png) | ![Ô tìm kiếm, bộ lọc nhanh và giao dịch theo ngày](liquid-glass/mobile-ledger.png) |

Các ảnh dùng tài khoản mẫu `user_001` với số dư và ngân sách giả lập. Xem thêm [Thu chi trên máy tính](liquid-glass/ledger.png), [Tổng quan chế độ tối](liquid-glass/night.png) và [so sánh phương án tiết kiệm](liquid-glass/savings.png).

Xem [bảng đối chiếu từng màn hình, nút và API](FE_API_AUDIT.md) để kiểm tra hành vi theo loại tài khoản.

## Bố cục và thao tác

- **Tổng quan** đặt số dư hiện tại, hạn mức hôm nay và nút thêm giao dịch ở đầu trang. Nhấn số dư để xem riêng tiền mặt và ngân hàng. Nhấn hạn mức để mở Tiết kiệm. Thay đổi kỳ báo cáo chỉ ảnh hưởng đến số liệu theo kỳ. Nếu cập nhật thất bại, trang đánh dấu số liệu cũ và cho phép thử lại.
- **Thu chi** đặt tìm kiếm, chọn thời gian và bộ lọc ngay trước danh sách. Có thể lọc nhanh theo Thu, Chi, Chuyển nội bộ hoặc Cần phân loại. Giao dịch nhóm theo ngày, số tiền căn phải. Biểu mẫu ưu tiên số tiền và danh mục.
- **Ví** hiển thị số dư trước các thao tác liên kết và quản lý ví.
- **Phân tích** có hai tab Cảnh báo và Tiết kiệm. Cảnh báo nhóm theo trạng thái. Tiết kiệm đặt ba phương án cạnh nhau khi vùng nội dung rộng từ 960 px và cỡ chữ cho phép.

Nội dung chính rộng tối đa 1.200 px. Khi còn ít chỗ hoặc chữ lớn, các khối tự xếp dọc. Khối số dư chuyển sang hàng ngang khi bên trong còn ít nhất 720 px và chữ đủ nhỏ.

## Giải thích khi cần

Các thẻ giữ số tiền, chênh lệch, danh mục và cảnh báo cần hành động. Nút giải thích mở hộp thoại rộng tối đa 440 px, có thể cuộn và đóng bằng nút **Đóng** hoặc phím Esc. Phần kỹ thuật mặc định thu gọn.

- **Tổng quan** có biểu tượng thông tin cạnh hạn mức hôm nay. Trên thẻ tăng chi, **Vì sao?** giải thích danh mục nổi bật. **Xem phân tích chi tiết** giữ biểu đồ, nhóm dịch vụ và giao dịch gốc của cả hai kỳ. Mức bất thường của tổng chi và của từng danh mục được tính riêng.
- **Thu chi** có **Cách phân loại** khi xuất hiện gợi ý. **Cảnh báo** có **Vì sao bị đánh dấu?** và **Cách nhận biết** cho khoản định kỳ.
- **Tiết kiệm** có **Cách tính** cho từng cách lập kế hoạch. **Cài đặt** có **Hệ thống đã học gì?** và nút sao chép CSV phản hồi cảnh báo.

| [Lý do tăng chi](liquid-glass/explanation.png) | [Căn cứ cảnh báo](liquid-glass/reason.png) |
|---|---|
| ![Hộp thoại giải thích danh mục tăng chi](liquid-glass/explanation.png) | ![Hộp thoại giải thích giao dịch bị đánh dấu](liquid-glass/reason.png) |

## Người mới

Chọn cách theo dõi → chuẩn bị ví/token SePay → chọn tài khoản ngân hàng nếu cần → số dư ban đầu → kiểm tra đồng bộ và hoàn tất. Tiền mặt bỏ qua bước chọn ngân hàng. Ứng dụng xác định tiến độ từ ví và kết nối đã lưu của từng người dùng khi tải lại trang. Thiết lập sau không tự chọn loại ví. Tài khoản có ví từ trước không bị ép vào wizard nếu chưa chọn chế độ.

Trong **Ví**, chọn **Liên kết ngân hàng** hoặc **Quản lý kết nối** để cấu hình SePay theo cùng một hướng dẫn. **Quản lý nâng cao** dành cho webhook, xác nhận chuyển nội bộ và khoảng lịch sử đầy đủ. Quản lý danh mục và quy tắc tại **Thu chi → Danh mục & quy tắc**.

## API

`GET /onboarding` trả về `has_wallets` và `steps`. Mỗi bước có `id` và `complete`. Bốn bước là `choose_mode`, `setup_wallets`, `opening_balance` và `first_sync`. Khi lưu `dismissed` trước khi chọn chế độ, `PUT /onboarding` cho phép bỏ qua `tracking_mode` hoặc truyền `null`. Thay đổi giao diện giữ nguyên cấu trúc cơ sở dữ liệu, kiểm tra quyền sở hữu và CSRF.

## Thiết kế và khả năng tiếp cận

Nền kính nhẹ tập trung ở điều hướng, bộ lọc và điểm nhấn. `GlassSurface` dùng viền sáng và bóng nhẹ. Các dòng giao dịch giữ nền ổn định để dễ so sánh số tiền. Bật **Giảm hiệu ứng** trong Cài đặt hoặc chế độ tương phản cao của hệ thống để dùng nền đặc và tắt làm mờ.

`SmoothScrollView` trong `mobile/lib/src/motion.dart` làm mượt các nấc lăn chuột lớn ở trang chính trên máy tính trong 130 ms. Lăn tiếp cùng chiều cộng dồn khoảng cách. Đảo chiều sẽ bỏ quãng cuộn còn dư. Flutter tiếp tục xử lý trực tiếp các sự kiện trackpad, bước cuộn nhỏ, thao tác vuốt và cuộn bằng bàn phím. Giảm hiệu ứng hoặc tùy chọn tắt chuyển động của hệ thống sẽ tắt hiệu ứng cuộn này.

Lỗi có mô tả bằng chữ. Ngày và giờ có thể nhập theo dạng `31/12/2026` và `21:05` theo giờ Việt Nam. Hộp thoại nhập số dư vẫn mở khi bấm ra ngoài.

### Khoảng cách và nút

Dùng các hằng số trong `SomayGap` ở `mobile/lib/src/design.dart` để giữ khoảng cách nhất quán.

| Hằng số | Giá trị | Dùng cho |
|---|---|---|
| `line` | 4px | Dòng phụ đi liền dòng chính |
| `control` | 8px | Giữa các nút, chip trong một nhóm |
| `field` | 12px | Giữa các ô nhập |
| `block` | 16px | Giữa các khối, giữa tiêu đề và nội dung |
| `section` | 24px | Giữa các phần trong một khối lớn |

- `ScreenContent` đã tự cách 16px giữa các khối. Không chèn thêm `SizedBox` vào `children`.
- Mọi nút cao tối thiểu 48px. Mỗi nhóm có tối đa một nút tô màu, là việc chính của khối đó. Việc phụ dùng nút viền hoặc nút chữ. Việc khó hoàn tác như ngắt kết nối dùng chữ đỏ.
- Với `ActionRow`, các nút nằm cùng hàng trên máy tính và nút chính trải hết chiều ngang trên điện thoại.
- Số tiền giao dịch dùng `EntryAmount`: có dấu, có màu, canh phải để dễ so sánh. Nhóm số tổng dùng `AmountSummary`.
- Thông báo dùng `showNotice`, rộng tối đa 480px trên máy tính.
- Thời gian hiển thị qua `friendlyTime`, không đưa chuỗi ISO ra giao diện.
- Điểm và phiên bản mô hình nằm trong phần Chi tiết kỹ thuật thu gọn.

## Kiểm tra nhanh

Chạy trong thư mục `mobile` sau khi đã cài các gói Flutter.

```sh
flutter analyze --no-pub --no-fatal-infos
flutter test --no-pub
flutter build web --no-pub --no-wasm-dry-run --no-web-resources-cdn --output=../.cache/glass-web
```

- Dùng tài khoản mẫu trên cơ sở dữ liệu thử. Kiểm tra 390, 768, 1.360 và 1.920 px ở giao diện sáng và tối, phóng chữ 200%, di chuyển bằng bàn phím và bật Giảm hiệu ứng.
- Đổi kỳ trên Tổng quan, mở chi tiết số dư, hạn mức và nút thêm giao dịch. Thử lại khi tải dữ liệu thất bại.
- Lăn chuột liên tục, đảo chiều và cuộn tới hai đầu trang. Kiểm tra bộ lọc Thu chi khi đổi kích thước cửa sổ.
- Chuyển qua bốn mục chính và hai tab trong Phân tích. Thử thêm, sửa, xóa giao dịch tiền mặt và kiểm tra giới hạn chỉnh sửa giao dịch ngân hàng.
- Thử bỏ qua thiết lập, tải lại trang, tạo ví tiền mặt và xác nhận số dư. Với ngân hàng mô phỏng, thử token sai, chọn tài khoản và kiểm tra cả hai trạng thái đồng bộ thành công và thất bại.

Đăng nhập Google và đồng bộ MB thật cần nghiệm thu riêng. Chỉ đưa ảnh dữ liệu mẫu vào tài liệu.

## Luồng ngân hàng có hướng dẫn

Nút Liên kết ngân hàng / Quản lý kết nối mở wizard riêng gồm Chuẩn bị → Kết nối → Tài khoản → Số dư → Kiểm tra. Màn hình chính giữ trạng thái, lần kiểm tra và nút lấy giao dịch mới. Cấu hình kỹ thuật nằm trong Quản lý nâng cao. Xem [hướng dẫn liên kết ngân hàng](GUIDED_BANK_LINK.md).
