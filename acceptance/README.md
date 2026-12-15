# Nghiệm thu tích hợp K3-02 — #22

## E2E hiện hành: Flutter, SePay và MB thật

Từ gốc repo, dùng Python 3.12 và Flutter 3.50.2 (PATH hoặc `.cache/flutter`):

```powershell
uv run --python 3.12 --frozen --extra ui --group acceptance python scripts/ci/run_e2e.py --mode auto
uv run --python 3.12 --frozen --extra ui --group acceptance python scripts/ci/run_e2e.py --mode full
```

`auto` chạy Python, Streamlit lưu trữ, Flutter analyze/test/build, F1–F5, hồi quy
Flutter và đồng bộ SePay giả lập qua worker/gateway thật. Runner cài Chromium,
tạo database riêng và đóng các dịch vụ của lượt test. Desktop 1360×900 và mobile
390×844 được kiểm tra bằng Chromium; đây không phải nghiệm thu Android native.

`full` chạy tự động trước, rồi mở trình duyệt để anh nhập token SePay trực tiếp và
theo hướng dẫn nghiệm thu một MB thật. Runner dùng database mới trong
`.cache/e2e/<run-id>/live-private`; không dùng database đang làm việc. Anh tự
chuyển khoản vào/ra và nhập OTP trên app ngân hàng. Gateway có HTTPS tunnel qua
cloudflared; chỉ gateway được công khai. Xem [cấu hình SePay](../docs/SEPAY.md).

Không gửi password/token/khóa webhook qua chat. Không upload thư mục live-private:
DB, khóa, log và nội dung giao dịch thật chỉ được giữ tại máy. Phần live không
ghi ảnh/trace tự động. Chỉ `live-summary.json` đã ẩn định danh được chia sẻ.
Không thực hiện chuyển tiền lại khi runner đang chờ; kiểm tra MB/SePay trước.

Lượt MB hiện hành theo dõi một tài khoản, tài khoản đối ứng khác chủ: giao dịch
giữ là thu/chi thông thường. Đề xuất 10.000 VND mỗi chiều, anh xác nhận số tiền
trong terminal. Dùng nguyên nội dung runner cấp; khoản tiền ra có tiền tố `CAFE`
để kiểm tra tự phân loại Ăn uống, sau đó sửa sang Mua sắm và ghi chú qua UI.
Xác nhận số dư cả ví tiền mặt và MB trước khi chuyển, giữ nguyên các mốc này
trong suốt lượt test và khi resume. Phí thực tế vẫn phải được đối soát.

Runner lưu trạng thái trước khi hiển thị hướng dẫn chuyển. Nếu bị ngắt sau khi
đã thấy hướng dẫn, kiểm tra app ngân hàng rồi chọn `done` hoặc `not-sent`;
`not-sent` chỉ dùng khi chắc chắn khoản đó chưa được chuyển. Timeout giữ live
ở pending. Khóa cũ bị mất/đổi thì dừng, không tạo khóa thay thế cho database cũ.
Khi resume sau khi dừng backend, cập nhật callback SePay sang tunnel mới và dùng
chức năng gửi lại webhook thật nếu cần; không tạo lại khoản chuyển tiền.

Ca lấy bù chỉ đạt khi giao dịch chưa có trong sổ, webhook đã được lưu lúc backend
dừng, rồi worker nhập giao dịch sau restart. Giao dịch đã có sẵn không chứng minh
ca này. Bộ diễn tập tự động chạy cùng luồng live bằng HTTP/SQLite/Flutter thật
với provider giả lập; diễn tập không thay bằng chứng MB thật. Báo cáo công khai
không giữ kết quả live đạt từ lượt trước khi lượt mới chưa hoàn tất.

Mỗi lượt có `report.html`, `report.json`, JUnit tổng hợp và log/JUnit/collection
từng bộ. Ca thiếu, lọc mất, skip, lỗi collection hoặc teardown đều làm gate fail.
Ngân hàng giả lập không được tính là MB thật. `auto` đạt không đồng nghĩa `full`
đạt. Mã thoát 0: đạt phạm vi chọn; 1: lỗi; 2: chờ điều kiện/thao tác live.

Để tiếp tục phần MB trên cùng commit và bundle đã đạt tự động:

```powershell
uv run --python 3.12 --frozen --extra ui --group acceptance python scripts/ci/run_e2e.py --mode full --resume .cache/e2e/<run-id>
```

`--non-interactive` giữ live ở pending để gọi từ agent/CI mà không hỏi mật khẩu.
Commit, nội dung hoặc bundle thay đổi thì không được dùng lại báo cáo cũ. Resume
không tự chuyển tiền; nội dung tham chiếu được lưu trước khi anh thao tác để tránh
nhân đôi giao dịch. Gõ `pause` ở lời nhắc để dừng an toàn.

Ca hiện hành ở `qa/e2e/`: validation, session/isolation, thống kê, biên 27/28 ngày,
model thiếu/hỏng, phản hồi cũ/offline, tiết kiệm, checkpoint/restart, theme và hai
viewport. SePay có lỗi phân trang/429, webhook lặp/sai chữ ký, restart lấy bù,
giữ phân loại, đối soát và chuyển nội bộ một phía/hai phía. Oracle đến từ hợp đồng
HTTP và yêu cầu SePay đã chấp nhận. Các ca nhập CSV cũ ngừng áp dụng vì tính năng
đã loại bỏ; kiểm tra không còn nhập CSV thay thế chúng, CSV feedback/seed giữ lại.

CI `integrated-acceptance` dùng cùng runner `auto` và bundle có provenance từ job
Flutter; lưu artifact theo SHA. Có thể chạy workflow thủ công. Khi tích hợp vào
develop phải chạy lại theo SHA develop; kết quả nhánh công việc không tự chuyển
thành nghiệm thu develop.

## Bộ Streamlit K3 lưu trữ

Các lệnh và ma trận bên dưới mô tả bộ Streamlit lịch sử. Giao diện chính hiện là
Flutter; sử dụng lệnh E2E ở trên cho lần nghiệm thu hiện hành.

Đây là bộ smoke kỹ thuật trên UI → HTTP → SQLite → ML thật. Khoa triển khai cả các phụ thuộc UI theo phân công được chủ dự án điều chỉnh. Wireframe D1 và các test mock vẫn có phạm vi riêng.

## Chạy tái lập

Từ thư mục gốc, Python 3.12:

```powershell
uv sync --python 3.12 --frozen --extra ui --group acceptance
uv run --python 3.12 --frozen --extra ui --group acceptance python -m playwright install chromium
uv run --python 3.12 --frozen --extra ui --group acceptance python scripts/ci/run_acceptance.py
```

Linux CI cố định Ubuntu 24.04 tương thích Playwright đã khóa, dùng `playwright install --with-deps chromium`. Runner tự tạo DB tạm từ manifest đã kiểm chứng, mở API/UI ở cổng loopback trống, chạy Chromium rồi dừng các tiến trình do chính nó tạo. Không dùng DB runtime của người đang chạy ứng dụng. Không train, promote hoặc mở tập ML test cuối kỳ.

Kết quả tại `.cache/acceptance-final`: `receipt.json`, JUnit, log pytest, ảnh, log API/UI, số đo và PID/exit code từng tiến trình. CI lưu artifact gắn `${github.sha}`. Receipt ghi commit, tree, hash nội dung đã kiểm tra, trạng thái dirty, môi trường và hash dữ liệu/lock/model pointer. Thay đổi nội dung trong khi chạy khiến runner thất bại. Bằng chứng trên nhánh công việc chỉ chứng nhận ứng viên; phải chạy lại trên SHA `develop` sau tích hợp.

Runner chỉ đạt khi mọi ca bắt buộc và cả hai biến thể model thiếu/hỏng đều có đúng một kết quả `passed`; lọc mất ca, `skip` hoặc receipt lặp đều thất bại. Điều khiển browser chờ bản tin `script_finished=FINISHED_SUCCESSFULLY` của Streamlit, bao gồm chuỗi `st.rerun`, trước thao tác tiếp theo.

## Ma trận truy vết

| Tiêu chí #22 / ca tham chiếu D1 | Kiểm thử thực thi | Đối soát |
|---|---|---|
| Luồng F1–F5, restart; T01/T05–T08/T11/T16/T22/T24–T25/T27/T31 | `test_f1_f5_chain_persistence_and_hand_checked_numbers` | ID/thời gian nguyên microsecond, DB CRUD, thêm thủ công 7 giao dịch, API/UI thu 8 triệu/chi 750 nghìn/chênh lệch 7,25 triệu; F3 7 ngày; feedback CSV; F5 10/8/7 tháng; chạy lại sau restart API/UI. |
| Giao dịch thủ công lỗi/trùng/owner; T09–T10/T32–T33 | `test_manual_validation_duplicate_and_no_import_ui` | Không còn uploader; thời điểm sai bị từ chối, trùng ID không ghi đè, payload giả owner bị từ chối; SQL kiểm tra dữ liệu thực. |
| Hai tài khoản/phiên; T13–T15/T42 | `test_two_sessions_owner_isolation_and_revoked_login` | Cùng ID hai owner vẫn độc lập; sửa/xóa/xem chéo 404, thu hồi phiên đưa UI về đăng nhập. |
| F3 thiếu lịch sử; T21/T40 | `test_forecast_boundaries_and_new_account` | 27/28 ngày, ngày ngoài khoảng, tài khoản không metadata không suy diễn ngày chi 0. |
| Model thiếu/hỏng; T23 | `test_model_failure_keeps_core_working` | Baseline 679.000 VND (tổng chi 15–21/08), anomaly unavailable, thêm giao dịch thủ công vẫn hoạt động. |
| Feedback cũ/lỗi; T25b/T26/T30 | `test_stale_feedback_requires_new_confirmation`, `test_network_loss_never_reports_feedback_saved` | Snapshot cũ bị từ chối, không ghi nhãn; mất kết nối không báo lưu thành công. |
| Kỳ rỗng/F5 biên; T17/T19–T20/T37–T39 | `test_savings_edges_and_empty_statistics` | Không chia 0; đủ mục tiêu 0 tháng, không thể đạt khi thu không đủ, chi tùy chọn 0 cho ba kịch bản bằng nhau. |
| Hiệu năng ứng dụng | `test_warm_http_latency` | Hai endpoint, mỗi endpoint 20 lần sau nạp model, một user; ghi toàn bộ mẫu/median/p95/max, mục tiêu mỗi mẫu ≤3 giây. |
| Lỗi form được review phát hiện | `test_submitted_id_and_exact_timestamp_survive_form_rerun` | Form giữ ID và timestamp người dùng nhập khi submit sau thời gian chờ. Đây là test form có client giả; các ca browser phía trên mới là bằng chứng tích hợp HTTP thật. |

Fixture ML: manifest `k1_synthetic_three_users` v1.0.0, 1.191 dòng, ngày demo 21/08/2026 và khoảng 22–28/08; model v1.0.0. Các số này minh họa kỹ thuật trên synthetic. Bảy giao dịch thống kê tháng 11 được thêm qua form thủ công từ fixture JSON, không đổi lịch sử dự báo tháng 8. Runner Flutter kiểm tra CRUD qua UI rồi tạo fixture thống kê bằng JSON API; receipt ghi rõ phạm vi này. Không còn luồng nhập giao dịch CSV; CSV seed, dữ liệu ML nội bộ và xuất feedback vẫn được giữ. Mỗi ca có DB độc lập.

## Điều kiện bàn giao

Các luồng bắt buộc của #22 phải đạt; không còn lỗi mất dữ liệu, lộ chéo hoặc chặn demo. CI backend, frontend và integrated-acceptance phải xanh trên commit được chốt. Duy review UI, Nhân review phần ML và có bằng chứng nhận bản tích hợp; không thay review của họ bằng kết quả agent.

Bộ này không chứng nhận đã chạy toàn bộ T01–T42, đã thử với người dùng tự nguyện (#26), hoặc đã cài sạch độc lập (#24). Các ca chưa thực hiện giữ trạng thái chưa chạy trong hồ sơ tương ứng. Đóng gói/phát hành #23 và xác nhận nguồn/rubric/hạn chính thức #6 tiếp tục theo issue riêng.
