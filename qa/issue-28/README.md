# Kiểm thử hồi quy trước khi chốt bản ứng viên — D4-04 (#28)

## Phạm vi

Lượt chạy sơ bộ ngày 10/12/2026 trên `develop` SHA `e025080f9879b02247631c2926025fd850c5b515`. Môi trường Windows 11 build 26300, Python 3.12.13, Chromium 145, manifest demo v1.0.0 gồm 1.191 giao dịch và model v1.0.0. Mỗi ca dùng SQLite cách ly. [Hồ sơ #26](../issue-26/README.md) là nguồn ma trận, kết quả hiệu năng và ranh giới phạm vi kỹ thuật.

- [Kết quả chạy sơ bộ](evidence/results.json) và [đối chiếu T01–T42](evidence/cases.csv).
- [Biên nhận bộ tích hợp](evidence/k3-browser/receipt.json) và [JUnit K3](evidence/k3-browser/junit.xml).
- [JUnit các ca bổ sung](evidence/supplement/junit.xml).
- [Hướng dẫn sử dụng Sổ Mây](huong-dan-su-dung.md).

Kết quả sơ bộ **42/42 ca đạt**, gồm **39/39 ca quan trọng**. Bộ K3 đạt **13/13** và bộ bổ sung đạt **18/18** ca pytest. Ma trận giữ kỳ vọng đã xác định trong #26 và liên kết từng mã ca tới JUnit mới. Lượt này không ghi nhận mất dữ liệu, lộ chéo hoặc lỗi chặn demo.

## Tái lập trên SHA ứng viên khi #23 bàn giao

Ghi SHA, máy, bản dữ liệu, model và link gói trước khi chạy. Cài riêng theo #24. Từ gốc bản ứng viên dùng Python 3.12 và phụ thuộc khóa:

```powershell
uv sync --python 3.12 --frozen --extra ui --group acceptance
uv run --no-sync python -m playwright install chromium
uv run --no-sync python scripts/ci/run_acceptance.py --output .cache/issue-28/candidate/k3-browser
$env:FINANCE_ACCEPTANCE_OUTPUT = (Join-Path $PWD '.cache/issue-28/candidate/supplement')
uv run --no-sync python -m pytest -p acceptance.conftest qa/issue-26/test_supplement.py -v -o junit_family=xunit1 --junitxml .cache/issue-28/candidate/supplement/junit.xml
```

Chạy lại các ca có lỗi hoặc thay đổi sau #26 trước, sau đó chạy đủ các nhóm F1–F5 và các tình huống quan trọng. Đối chiếu 42 ca theo mã, 39 ca quan trọng và trạng thái bản ứng viên. Ngưỡng là ít nhất 95% tổng ca, 100% ca quan trọng và không có lỗi mất dữ liệu, lộ chéo hoặc chặn demo. Ghi SHA, mã lỗi/PR sửa, kết quả retest và bằng chứng cho từng lỗi nếu có.

## Các mục chờ xác nhận

- [ ] Khoa công bố SHA bản ứng viên và gói #23. Nhân cài sạch độc lập theo #24. Nhóm xác nhận M4.
- [ ] Chạy regression cuối trên đúng SHA ứng viên. Ghi ca thay đổi, kết quả, lỗi còn lại và link bằng chứng.
- [ ] Hoàn tất #27 và #19 trước khi chốt hướng dẫn, ảnh, slide và video. Đối chiếu các con số với bản nộp.
- [ ] Nhóm diễn tập 10 phút trên máy trình diễn và máy dự phòng. Ghi thao tác F1–F5, thời lượng thực tế, kết quả phát video và lỗi cần xử lý.
- [ ] Nhân xác nhận nội dung ML. Khoa nhận gói và lưu xác nhận cuối cùng.

Lượt chạy sơ bộ dùng bản tích hợp `develop` nêu ở đầu hồ sơ. Biên bản kiểm thử bản ứng viên, diễn tập nhóm và xác nhận bàn giao sẽ được ghi sau khi có các đầu ra tương ứng.
