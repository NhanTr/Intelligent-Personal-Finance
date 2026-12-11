# Hồi quy sơ bộ Flutter — D4-04 (#28)

Lượt chạy trên **Flutter Web → FastAPI → SQLite → model v1.0.0**, commit tích hợp `5749bc37eaf4b35984e9c3384ffa95cfd8474cef`. Dùng Windows 11, Python 3.12.13, Flutter 3.50.2, Chromium 145 và manifest `k1_synthetic_three_users` (1.191 dòng trước khi nhập). SQLite tạo riêng cho mỗi lượt.

- **5/5 luồng F1–F5 đạt.** App thực hiện đăng nhập thật, CRUD kèm dấu thời gian chính xác, nhập CSV, đối soát tổng quan, dự báo, lưu phản hồi và lưu giả định.
- Lượt chạy xác nhận mật khẩu sai, chặn nhập lại 7 dòng, thu hồi token khi đăng xuất và cách ly ngân sách U001/U002.
- 20 yêu cầu HTTP ấm cho mỗi endpoint ML. Chậm nhất **82,3 ms** cho dự báo và **196,9 ms** cho cảnh báo. [Số đo gốc](evidence/latency.json)

[Ma trận hồi quy 42 mã ca](ma-tran-hoi-quy.csv) ghi 11 ca có đủ bằng chứng Flutter, 3 ca mới có một phần bằng chứng và 28 ca chưa chạy trên Flutter trong lượt này. Trạng thái ứng viên để chưa chạy.

[Biên nhận Flutter](evidence/receipt.json) · [Ảnh Dashboard](evidence/f2-dashboard.png) · [Hướng dẫn sử dụng](huong-dan-su-dung.md) · [PR tích hợp #49](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/49)

Biên nhận gắn với cây Git b50a94b78e53 và ghi checkout sạch lúc chạy. Khi #49 vào develop, chạy lại nghiệm thu phát hành để ghi SHA của develop.

## Chạy lại trên bản ứng viên #23

Ghi SHA, máy, dataset, phiên bản model và liên kết gói trước khi chạy. Sau lượt cài sạch #24, tái lập theo [hướng dẫn Flutter tại commit tích hợp](https://github.com/NhanTr/Intelligent-Personal-Finance/blob/5749bc37eaf4b35984e9c3384ffa95cfd8474cef/mobile/README.md). Chạy bộ Flutter test, runner trình duyệt và lưu ảnh/JUnit hoặc biên nhận tương ứng.

```powershell
uv run --no-sync python scripts/ci/run_flutter_acceptance.py --output .cache/issue-28/flutter-candidate
```

Trên SHA ứng viên, đối chiếu từng tiêu chí cần retest, log và lỗi còn lại. Tiêu chí phát hành vẫn là ít nhất 95% tổng ca và 100% ca quan trọng, không có lỗi mất dữ liệu, lộ chéo hoặc chặn demo. Ma trận 42 ca tại [hồ sơ #26](../issue-26/README.md) giữ kết quả lịch sử theo SHA đã ghi trong báo cáo.

## Các mục chờ trước khi chốt

- [ ] Nhận SHA và gói ứng viên #23. Hoàn tất cài sạch độc lập #24.
- [ ] Chạy hồi quy cuối trên SHA ứng viên và ghi trạng thái từng mã T01–T42, dùng minh chứng Flutter cho ca giao diện.
- [ ] Nhận số liệu #19 và tài liệu #27. Đối chiếu slide, ảnh, video và hướng dẫn với đúng bản nộp.
- [ ] Diễn tập nhóm 10 phút trên máy trình diễn và máy dự phòng. Lưu thời lượng, kết quả phát video và biên bản bàn giao.
