# Review tích hợp với vai trò Khoa — 15/12/2026

## Kiến trúc và phạm vi kiểm tra

Flutter là client HTTP chính (Streamlit giữ hồi quy lịch sử). FastAPI xác thực
phiên opaque lưu hash, giới hạn truy vấn theo user và ghi SQLite v2. Giao dịch
tiền mặt do người dùng nhập; banking v2 đồng bộ từ SePay, webhook HMAC vào inbox
và worker lấy dữ liệu, chống trùng. Thống kê F2 loại chuyển nội bộ; F5 dùng giả
định tháng riêng với công thức và ba kịch bản. F3/F4 nạp model theo lifespan,
fallback khi thiếu/hỏng và bảo vệ phản hồi bằng phiên bản/fingerprint.

Review đối chiếu CONTRIBUTING, gói K/N/D, hợp đồng HTTP/ML, toàn bộ diff PR đang
mở hướng develop, lịch sử PR closed/merged, luồng CLI retrain/evaluate, model card,
bằng chứng bàn giao và CI. GitNexus chưa có index repo; dùng diff, truy vết caller
trong mã và kiểm thử thực thi. Đây không phải chứng nhận tuyệt đối mọi lỗi của repo.

## Phát hiện và xử lý

| Mức | Phát hiện | Xử lý/bằng chứng |
| --- | --- | --- |
| Cao | CLI retrain khử trùng ID trước namespace, mất giao dịch giữa user | Sửa #56: đọc ID text trước scoping; test qua CLI giữ 2 ID `001` của user khác nhau, kiểm tra feedback và báo lỗi file thiếu. Full Python 545 ca đạt; CI 5 check đạt trước merge. |
| Cao | #59/#62 CI đỏ do test SePay bỏ qua xác nhận dialog | Cập nhật từ develop chứa #64; giữ nguyên assertion và chạy lại toàn bộ check. |
| Trung bình | Ruleset thực tế 0 approval, khác tài liệu 1 | #58 ghi rõ lịch sử và hiện tại; giữ #5 mở, không đổi quyền/settings. |
| Trung bình | #24 dùng SHA cũ và bảng chủ yếu HTTP nhưng tuyên bố F1–F5/UI đầy đủ | Giới hạn bằng chứng cũ; thêm frozen venv + build/browser/API riêng của Codex trên SHA e6846c0; giữ yêu cầu người thứ hai riêng. |
| Trung bình | #25 là signoff trước test cuối, còn phụ thuộc #17/#24 | Ghi trạng thái bàn giao trước nghiệm thu cuối; không ký thay Nhân/Duy hoặc đóng issue sớm. |
| Trung bình | Hai lượt con người #14 còn thiếu; người dùng ủy quyền AI làm thay | Lưu cả hai phiếu AI, 60 ngữ cảnh nhân quả và giới hạn phương pháp. 58 hợp lý + 2 thiếu ngữ cảnh/lượt; chưa nghiệm thu như hai người độc lập. |
| Trung bình | Evaluate sinh lại CSV review và xóa nhãn; artifacts metrics mặc định bị ignore | Dùng root thực nghiệm riêng, giữ phiếu gốc; sao bằng chứng vào docs có Git theo dõi. |
| Trung bình | Model card báo chưa mở nếu có audit nhưng metrics chưa hoàn chỉnh | PR #65 phân biệt lần mở đã ghi audit với chưa mở; test mô phỏng metrics mất sau audit, không mở test thật. |
| Thấp | README còn ghi schema v1, thiếu lệnh POSIX | Cập nhật v2, migration giữ dữ liệu, lệnh macOS/Linux và pin Flutter đúng CI. |
| Thấp | #54 trùng toàn bộ nội dung đã vào #64 | Đóng #54 theo xác nhận Khoa, dẫn #64 và giữ nhánh. |

## Kiểm chứng ứng viên

Ứng viên tổng hợp sạch `e6846c0f3190f86a9c7ee68aeca7bda36bd662cd`:

- 546 Python, 90 hồi quy Streamlit, 33 E2E đều đạt.
- Flutter đúng revision `7ba05ddf...`: analyze, test, build Web đạt.
- Browser F1–F5, desktop/mobile, auth/isolation, fallback, feedback/budget bền
  vững, worker/gateway, HMAC/chống trùng, sửa note và disconnect SePay đều đạt.
- Báo cáo source/bundle hashes, receipt và case records tại [automatic/](automatic/report.json).
- ML validation tái lập từ seed 42, hash model/dữ liệu trong [preflight.json](preflight.json).
- Cổng tự động trên e6846c0 không gọi unlock-test; mô hình active của repo giữ v1.0.0. MB thật và native
  Android chưa được chứng nhận. Môi trường cài sạch là venv riêng trên máy Khoa,
  người thực hiện Codex; không gán kết quả này cho người khác.

## Điều kiện còn lại

Đã squash merge #55 → `49c14b3`, #56 → `ddcb3b3`, #59 → `1a5bd3a`,
#58 → `70c3e3e`, #60 → `3b5ae42`, #61 → `4413afc`, #62 → `87320d2`.
Mỗi PR được cập nhật với develop, review và đủ năm check xanh trước merge;
giữ nhánh phiên bản. #54 đóng do được thay thế bởi #64. #57 giữ ngoài phạm vi.
PR bổ sung #65 chưa merge: cần người khác review phần Khoa và CI trên commit cuối.
Khoa đã xác nhận cấu hình/hash; test đã chạy đúng một lần, xem [final-test/](final-test/README.md).
Nhân/Duy đã được request review, chưa có approval tại thời điểm ghi biên bản.

Khoa đã chốt ngoại lệ phương pháp AI và cấu hình/hash; test đã đánh giá một lần và kết quả được đồng bộ vào model card, chương/slide/signoff. #5 cần
chủ repo đối chiếu approval và xử lý phát hành #57 riêng. Chỉ đóng #14/#17/#19/
#24/#25 khi phần nghiệm thu tương ứng có bằng chứng đủ và được chốt.
