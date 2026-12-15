# Hồ sơ lịch sử issue #28

Các kết quả và ma trận dưới đây thuộc phiên bản trước khi loại bỏ nhập CSV và thêm
SePay; không chứng nhận develop hiện tại. Bộ test đang duy trì nằm ở `qa/e2e/`,
và [hướng dẫn chạy hiện hành](../../acceptance/README.md#e2e-hiện-hành-flutter-sepay-và-mb-thật).
Giữ nguyên bằng chứng cũ để đối chiếu. Không chạy `assemble.py --write` để ghi đè
lịch sử bằng kết quả mới.


# Hồi quy Flutter trên develop — D4-04 (#28)

Hồ sơ ghi lượt đối chiếu ngày **11/12/2026** và lượt sau review ngày **12/12/2026**. Các lượt kiểm tra dùng Flutter Web, Chromium 145, FastAPI, SQLite và model v1.0.0. Commit nguồn là `a59a75bc5d57193f2ae25dc13bcf474367e08f44`, cây Git `1524a9315e58532ebba2ba1ed4177e8433808cea`. Flutter 3.50.2 và Python 3.12.13 chạy trên Windows. Mỗi nhóm ca dùng bản sao SQLite riêng từ manifest `k1_synthetic_three_users` với 1.191 giao dịch synthetic.

## Kết quả và lịch sử kiểm thử

- **Lịch sử trước review.** Lượt hồi quy đầy đủ đầu tiên chạy 29 bài, có 22 đạt và 7 lỗi ở khâu tìm phần tử, nhập liệu hoặc chờ/đọc response của Playwright.
- Các bài được chạy lại theo nhóm trong các lượt regression-adaptive, regression-csv, regression-form, regression-ui và regression-retry. Một số lỗi Playwright xuất hiện ở lượt sau dù bài đã từng đạt.
- Kết quả 42/42 trước review là kết quả hợp các lượt. Một ca được tính đạt khi từng bài tương ứng có ít nhất một lượt đạt. JUnit gốc còn trong thư mục .cache/issue-28/ của worktree.
- **Sau review, 29/29 bài đạt trong một lượt đầy đủ.** Báo cáo `regression-final.xml` có đúng 29 tên bài duy nhất, 0 lỗi và 0 bài bỏ qua. Script xác thực kiểm SHA-256 của JUnit và dữ liệu đầu vào trước khi cập nhật hồ sơ. [Script xác thực](assemble.py)
- **42/42 ca đạt, gồm 39/39 ca quan trọng**, dựa trên lượt 29 bài đầy đủ và acceptance 5/5 chạy lại trên bản sửa local. Biên nhận lượt sau review ghi `worktree_dirty: true`. Biên nhận từ checkout sạch `a59a75b` được giữ để đối chiếu. [Ma trận T01–T42](ma-tran-hoi-quy.csv) · [Biên nhận hồi quy](evidence/flutter-regression.json) · [Acceptance sau review](evidence/review-acceptance.json)
- **5/5 luồng F1–F5 đạt** trên checkout sạch. Giao dịch giữ `2026-11-14T12:34:56.123456+07:00` sau khi mở lại bộ chọn và xác nhận giờ. [Biên nhận Flutter](evidence/receipt.json) · [Ảnh Dashboard](evidence/f2-dashboard.png)
- **15 Flutter test và 17 ca Python đối chứng đạt** ở lượt đối chiếu. Lượt sau review có thêm **36 ca Python về timestamp đạt**. Bộ hồi quy bổ sung kiểm tra rollback CSV, tách phiên và ID giao dịch giữa hai tài khoản, biên lịch sử 27/28 ngày, model thiếu/hỏng, phản hồi cũ và mất kết nối. [Bộ hồi quy](test_flutter_regression.py) · [Ảnh rollback CSV](evidence/csv-rollback.png) · [Ảnh model chưa sẵn sàng](evidence/model-unavailable.png) · [Ảnh cảnh báo đã đổi](evidence/stale-feedback.png)
- **40/40 lượt HTTP dưới 3 giây** sau nạp model trong lượt checkout sạch. Mỗi endpoint được đo 20 lần. Dự báo có p95 88,0 ms, tối đa 95,4 ms. Cảnh báo có p95 172,2 ms, tối đa 330,0 ms. [Số đo gốc](evidence/latency.json)

T09 xác nhận thông báo timestamp hiện bằng tiếng Việt từ API đến hộp thoại CSV. Dòng lỗi được chỉ đúng và cả tệp bị từ chối. [Ảnh T09 sau sửa](evidence/csv-rollback.png)

## Slide, video và hướng dẫn

Đã kiểm tra PowerPoint đủ 7 slide có ghi chú và thử phát video 49,9 giây ở đầu, giữa và cuối. Video được quay ở commit `5749bc3`. Video và bằng chứng hồi quy trên `a59a75b` ghi cùng SHA-256 của bundle Flutter Web `494140da…`. Tệp CSV và các lệnh ở hướng dẫn dùng đường dẫn trong repo. [Gói demo #27](../../docs/issue-27/README.md) · [Hướng dẫn người dùng Flutter](huong-dan-su-dung.md)

## Chạy lại

Build Flutter Web và cài phụ thuộc theo [hướng dẫn tích hợp](../../mobile/README.md). Chạy từ gốc repo với Chromium của Playwright.

```powershell
uv sync --python 3.12 --frozen --group acceptance
uv run --no-sync python -m playwright install chromium
uv run --no-sync python qa/issue-28/assemble.py --run-final
uv run --no-sync python scripts/ci/run_flutter_acceptance.py --output .cache/issue-28/review-acceptance
uv run --no-sync python -m pytest tests/test_api_csv_import.py tests/test_api_transactions.py -k "timestamp or six_fractional_digits or collect_errors_across_fields" --junitxml .cache/issue-28/timestamp-api.xml
uv run --no-sync python qa/issue-28/assemble.py --write
```

Lưu các lượt chạy theo nhóm dưới tên JUnit riêng. Script tổng hợp chỉ dùng `regression-final.xml` có đủ 29 bài đạt, khớp biên nhận lần chạy và dữ liệu đầu vào. Khi chạy lại trong cùng worktree, lưu riêng JUnit đầy đủ và biên nhận lần chạy trước. Bước tổng hợp dùng biên nhận checkout sạch đã lưu trong hồ sơ, cùng log Flutter test, JUnit Python đối chứng và biên nhận kiểm tra slide/video đã có dưới `.cache/issue-28/`. Ảnh và các JUnit gốc cũng nằm trong thư mục này. Ma trận `candidate_status` mô tả riêng lượt chạy trên gói ứng viên.

## Điều kiện chốt #28

- [x] Xác minh T01–T42 trên bản review local từ develop, lưu SHA gốc, dữ liệu, JUnit và ảnh.
- [x] Kiểm tra video, slide và hướng dẫn Flutter của gói đề xuất.
- [ ] Nhận SHA và gói ứng viên từ Khoa rồi xác minh cài sạch của Nhân. [#23](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/23) · [#24](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/24)
- [ ] Chạy lại hồi quy trên SHA ứng viên, ghi trạng thái từng mã ca. Ngưỡng là ít nhất 95% tổng ca, tất cả ca quan trọng đạt và không có lỗi mất dữ liệu, truy cập chéo hoặc chặn demo.
- [ ] Chốt số liệu ML và tài liệu bản nộp, diễn tập đủ 10 phút trên máy chính và máy dự phòng, lưu biên bản và bàn giao cho nhóm. [#19](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/19) · [#27](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/27)
