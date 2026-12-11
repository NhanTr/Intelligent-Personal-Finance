# Bàn giao giao diện, kiểm thử và demo Flutter — D4-03 (#27)

Bản review Sổ Mây dùng **Flutter Web → FastAPI → SQLite → model v1.0.0** tại commit tích hợp `654e2a5b2dbd824cbc93b540b9196d9b8a9a7b53` của PR #49. Tài khoản U001 dùng manifest `k1_synthetic_three_users` v1.0.0 với 1.191 giao dịch demo.

- [Chương báo cáo UI và QA](chuong-ui-kiem-thu.md)
- [PowerPoint có ghi chú trình bày](so-may-demo.pptx)
- [Kịch bản 10 phút](kich-ban-10-phut.md)
- [Video Flutter F1–F5 có phụ đề](demo/so-may-f1-f5.webm) · [Biên nhận quay](demo/recording.json)
- [Biên nhận QA Flutter](demo/qa-flutter.json) · [40 số đo HTTP](demo/latency.json)

Mở video bằng Chromium hoặc Edge, có ứng dụng thật và phụ đề tiếng Việt. Để trình diễn trực tiếp, cài và chạy theo [hướng dẫn Flutter tại đúng SHA](https://github.com/NhanTr/Intelligent-Personal-Finance/blob/654e2a5b2dbd824cbc93b540b9196d9b8a9a7b53/mobile/README.md). Chạy lại video từ bản Flutter Web đã build bằng lệnh sau:

```powershell
uv run --no-sync python scripts/ci/run_flutter_acceptance.py --record --output .cache/issue-27/flutter
```

Biên nhận gắn với cây Git 8632804f1d9b và ghi checkout sạch lúc chạy. Khi #49 vào develop, chạy lại nghiệm thu phát hành để ghi SHA của develop.

Nhân xác nhận các số liệu chất lượng ML từ #19, Khoa duyệt kiến trúc và nhận gói. Nhóm còn lượt diễn tập 10 phút và kiểm tra trên máy trình diễn.

[PR tích hợp Flutter #49](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/49)
