# Nghiệm thu tích hợp K3-02 — #22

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
