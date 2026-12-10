# Bàn giao giao diện, kiểm thử và demo — D4-03 (#27)

Bản review ngày 10/12/2026 cho Sổ Mây. Video và ảnh chụp từ bản tích hợp `e025080f9879b02247631c2926025fd850c5b515` chạy Chromium, Streamlit, FastAPI, SQLite và model v1.0.0. Kết quả QA #26 gắn với SHA `d21ecc44dd6df92ca0ff077d7118fc852b03b97d` và được đưa vào `develop` trong PR #45.

- [Chương báo cáo UI và QA](chuong-ui-kiem-thu.md)
- [Slide trình bày có ghi chú](so-may-demo.pptx)
- [Kịch bản 10 phút và phương án dự phòng](kich-ban-10-phut.md)
- [Video F1–F5 có phụ đề](demo/so-may-f1-f5.webm) và [biên nhận quay](demo/recording.json)

Mở video bằng Chromium hoặc Edge. Video ghi trực tiếp giao diện có phụ đề tiếng Việt và dùng tài khoản demo U001. Khi ghép bản trình chiếu nhóm, gắn video bằng đường dẫn tương đối hoặc để bên cạnh slide và mở thử trước buổi trình bày.

## Quay lại trên bản develop

Dùng Python 3.12, phụ thuộc đã khóa và Chromium theo [bộ chạy tích hợp](../../acceptance/README.md). Từ gốc repo, chạy trên Windows PowerShell:

```powershell
uv sync --python 3.12 --frozen --extra ui --group acceptance
uv run --no-sync python -m playwright install chromium
$env:PYTHONPATH = (Join-Path $PWD 'src') + [IO.Path]::PathSeparator + $PWD.Path
uv run --no-sync python docs/issue-27/record_demo.py --output .cache/issue-27/replay
```

Script tạo SQLite mới từ manifest demo, dùng các bộ định vị UI trong bộ kiểm thử tích hợp, xác nhận kết quả F1–F5 và dừng các tiến trình do nó tạo. Đầu ra gồm video, ảnh và SHA của lượt quay.

## Điều kiện chốt #27

Khoa đối chiếu phần kiến trúc và nhận gói bàn giao. Nhân bổ sung số liệu đánh giá ML đã xác nhận từ #19 trước khi ghép bản cuối. Nhóm diễn tập đủ 10 phút, ghi thời lượng và kiểm tra video trên máy trình diễn. Tài liệu này đã có lượt thao tác F1–F5 bằng Chromium và có kịch bản cho lượt diễn tập cả nhóm.
