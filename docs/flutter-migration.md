# Frontend duy nhất: Flutter

Sổ Mây dùng Flutter cho Web và Android, gọi FastAPI trên SQLite và package ML.
Chạy ứng dụng theo [hướng dẫn Flutter](../mobile/README.md), ngân hàng theo
[hướng dẫn SePay](SEPAY.md), kiểm thử theo [E2E hiện hành](../acceptance/README.md).

## Nội dung đã gỡ

Ứng dụng Streamlit, wireframe D1, adapter Python cho giao diện, cấu hình/launcher,
ảnh và kiểm thử riêng đã được gỡ. Extra Python `ui`, Streamlit/Altair và các gói
chỉ phục vụ chúng không còn trong dependency graph. CI bỏ job
`legacy-frontend-tests`; runner E2E bỏ stage `legacy-tests`. Các check hiện hành
là `branch-policy`, `python-tests`, `frontend-tests` (Flutter) và
`integrated-acceptance` (ba bộ E2E chạy song song, xem
[E2E hiện hành](../acceptance/README.md)); API HTTP 0.3.0 và schema SQLite không thay đổi.

Fixture bảy giao dịch dùng chung chuyển nguyên nội dung sang
`qa/fixtures/manual_transactions.json`. API kiểm tra ngân sách lưu/đọc;
Flutter kiểm tra ba kịch bản tiết kiệm, gồm mẫu 10/8/7 tháng. Các test adapter
Flutter kiểm tra không tự gửi lại thao tác ghi khi lỗi mạng và xóa phiên khi 401.

## Nguồn lịch sử và phục hồi

- Commit trước cleanup: [`418e1b6`](https://github.com/NhanTr/Intelligent-Personal-Finance/commit/418e1b6642d78ccd3c973c0c355c6e44d0a1e695).
- Tag: [`archive/20261215/pre-streamlit-removal-213454`](https://github.com/NhanTr/Intelligent-Personal-Finance/tree/archive/20261215/pre-streamlit-removal-213454).
- [Giao diện cũ](https://github.com/NhanTr/Intelligent-Personal-Finance/tree/418e1b6642d78ccd3c973c0c355c6e44d0a1e695/frontend).
- [Bộ nghiệm thu cũ](https://github.com/NhanTr/Intelligent-Personal-Finance/tree/418e1b6642d78ccd3c973c0c355c6e44d0a1e695/acceptance).
- [Hồ sơ QA #26](https://github.com/NhanTr/Intelligent-Personal-Finance/tree/418e1b6642d78ccd3c973c0c355c6e44d0a1e695/qa/issue-26).

Có thể tạo một worktree từ tag để xem hoặc chạy lại bản lịch sử bằng dependency
của chính commit đó. Không dùng lockfile hiện hành để tái lập lần nghiệm thu cũ.

## Hồ sơ ML đã chốt

Toàn bộ `docs/integration-review-20261215/`, model, dữ liệu, audit và metrics ML
được giữ nguyên byte. Bộ bằng chứng này có log Streamlit thuộc cổng tự động trước
lần mở test ML; đây là bằng chứng lịch sử, không phải một frontend còn hỗ trợ.
`docs/sepay-validation.json` và thiết kế ML ngày 24/11 cũng phản ánh SHA/thời điểm
đã ghi, có thể chứa tên file cũ. Lockfile mới loại dependency UI sau nghiệm thu;
không sửa hash lockfile trong hồ sơ cũ để ghép với phiên bản mới.

Final ML test đã mở đúng một lần (`unlock_count=1`); cleanup frontend không chạy
lại final test, train/retrain hoặc thay model/ngưỡng. Kết quả synthetic và giới hạn
MB live/Android native giữ đúng phạm vi đã ghi.
