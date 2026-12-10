# Hồ sơ QA tích hợp · Issue #26

Phiên chạy ngày **09/12/2026** (giờ Việt Nam). SHA develop được chạy **`d21ecc44dd6df92ca0ff077d7118fc852b03b97d`**. Dữ liệu đi qua **Chromium → Streamlit → HTTP/FastAPI → SQLite → model v1.0.0**. Bản kiểm tra kỹ thuật lấy từ develop đang chạy được sau PR #43; [issue bàn giao #22](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/22) còn mở khi bắt đầu.

## Kết quả

- **42/42 ca đạt**, 0 ca không đạt, 0 ca chưa chạy. Tỷ lệ đạt **100%**. Cả **39/39 ca quan trọng** đều đạt.
- Nhóm bắt buộc đạt **10/10** thu chi/CSV, **5/5** phiên và tách dữ liệu, **5/5** thống kê/tiết kiệm, **6/6** ML và **4/4** khởi chạy/lỗi.
- Kiểm tra tách phiên, rollback CSV, xác nhận lỗi feedback và giữ dữ liệu qua restart có bằng chứng theo mã ca. [Ảnh Dashboard trên màn 390 px](evidence/k3-browser/test_desktop_and_mobile_render_without_horizontal_overflow/dashboard-390.png) · [Log thiếu tệp demo](evidence/startup-missing-data.log).
- [Ma trận T01–T42](cases.csv) ghi SHA, môi trường, input, bước, kỳ vọng, thực tế và minh chứng. [Kế hoạch chốt trước chạy](plan.json) ghi các nhóm và danh sách ca quan trọng. [Tổng hợp máy đọc](summary.json).

## Hiệu năng API trên máy Windows

Intel Core i7-12700H (20 luồng logic), Windows 11 build 26300, Python 3.12.13, Chromium 145. Dữ liệu `k1_synthetic_three_users` v1.0.0 có 1.191 giao dịch, dùng phiên U001 và SQLite riêng. Mỗi API có một lượt nạp model trước khi đo, sau đó **20 request nối tiếp** qua HTTP loopback bằng đồng hồ `perf_counter`.

- **Dự báo 7 ngày** · Median 69,2 ms, p95 73,4 ms, tối đa 74,3 ms.
- **Cảnh báo bất thường** · Median 130,3 ms, p95 136,1 ms, tối đa 137,5 ms.

Ngưỡng là **3.000 ms cho từng lượt**. [40 số đo gốc](evidence/latency.json) · [Receipt gắn SHA và hash dữ liệu](evidence/k3-browser/receipt.json).

## Tái lập

Từ gốc repo, dùng môi trường khóa trên Python 3.12. Chạy bộ K3 trước, sau đó thêm các ca còn thiếu của #26. Mỗi bộ ghi log và JUnit riêng. Mỗi ca dùng SQLite cách ly từ cùng manifest dữ liệu mô phỏng. Phạm vi đo là API ứng dụng trong bản tích hợp.

```powershell
uv sync --python 3.12 --frozen --extra ui --group acceptance
uv run --no-sync python -m playwright install chromium
uv run --no-sync python scripts/ci/run_acceptance.py --output .cache/issue-26/k3-browser
$env:FINANCE_ACCEPTANCE_OUTPUT = (Join-Path (Get-Location) '.cache/issue-26/qa26-replay')
uv run --no-sync python -m pytest -p acceptance.conftest qa/issue-26/test_supplement.py -v -o junit_family=xunit1 --junitxml .cache/issue-26/qa26-replay/junit.xml
```

## Phạm vi nghiệm thu #26

Ngày 10/12/2026, Duy xác nhận nghiệm thu #26 theo các tiêu chí kỹ thuật. Phạm vi này miễn thử F1–F5 với 3–5 người tự nguyện, chờ thành viên review và chờ xác nhận bàn giao từ người phụ trách #22. Số lượt thử tự nguyện thực tế là **0**. [Phiếu thử F1–F5](volunteer-trial.md) được lưu để dùng khi có người tham gia.

Kết quả kỹ thuật lấy từ bản tích hợp tại SHA ghi ở đầu hồ sơ. Trạng thái bàn giao do [issue #22](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/22) theo dõi.
