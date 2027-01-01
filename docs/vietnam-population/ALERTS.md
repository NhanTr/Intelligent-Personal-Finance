# Cảnh báo bất thường (F4) học từ người Việt mẫu

**Kết luận:** mô hình mới `v1.1.0` đạt 12/13 điều kiện đặt trước, trượt đề kiểm tra của bộ sinh cũ.

**Quyết định (01/01/2027): bật v1.1.0** dù trượt một điều kiện, vì mô hình tìm ra nhiều sự kiện hơn và hỏi lại ít khoản thật
hơn trên cả hai ngân hàng.

Điều quan trọng nhất khi trình bày: **phần cải thiện đến từ cách tính, gần như không đến từ dữ liệu khảo sát.**

## Đã thay gì

| | v1.0.0 | v1.1.0 |
|---|---|---|
| Học từ | 8 người của bộ sinh cũ | 300 người mẫu theo KSMS 2024; thêm 200 người để chọn ngưỡng |
| Nhìn vào | 8 con số và 11 loại chi | 4 con số, đều so với chính người đó |

Bốn con số: cao hơn mức thường trả; cao hơn mức thường trả của loại chi đó; cao hơn khoản lớn nhất từ trước tới nay;
dồn dập hơn thường lệ trong 24 giờ. Người mẫu là đúng nhóm đã dùng trong [thử nghiệm dự báo](TRAINING_TRIAL.md), nên hai mô
hình có thể dùng chung một bộ dữ liệu.

Lý do phải đổi cách tính: nếu chỉ thay dữ liệu, mô hình vẫn hỏi lại nhiều khoản chỉ vì loại chi đó hiếm hoặc số tiền lớn
tuyệt đối. Trên khách Sber phát triển, v1.0.0 hỏi lại 55% khoản y tế và 43% khoản mua sắm bình thường.

## Dữ liệu huấn luyện

Tất cả là **dữ liệu mô phỏng**, không có giao dịch của người thật.

| Dùng để | Dữ liệu |
|---|---|
| Học | 300 người mẫu (30 người mỗi nhóm, 10 nhóm), 260 ngày từ 01/05/2025, khoảng 96.000 khoản chi, hạt giống 20270101 |
| Chọn ngưỡng | 200 người mẫu khác, 260 ngày từ 01/07/2025, hạt giống 51207 |
| Mức chi và cơ cấu chi của người mẫu | KSMS 2024 của Cục Thống kê (`data/reference/ksms_2024.csv`) |
| Nhịp chi theo ngày của người mẫu | Số tổng hợp từ 2.946 khách Sber, Nga (`data/reference/spending_rhythm.json`) |

Giao dịch thật của Sber và Berka chỉ dùng để chọn cách tính và chấm điểm, không dùng để huấn luyện.

## Cách chấm

Không ai biết khoản nào của người thật là bất thường. Vì vậy lấy giao dịch thật của hai ngân hàng nước ngoài rồi cài thêm
ba sự kiện cho mỗi người: một khoản lớn nhất từ trước tới nay (gấp 1,5–3 lần), một khoản gấp 8–14 lần mức thường của loại chi,
và sáu khoản liên tiếp trong 40 phút. Khoản định kỳ được loại ra như trong ứng dụng.

- **Sber:** 2.000 khách có số kết thúc bằng 90–99, chưa từng dùng ở việc nào. Nhịp chi của người mẫu đo từ khách khác của
  cùng ngân hàng này.
- **Berka:** 258 tài khoản kết thúc bằng 8 hoặc 9, từng dùng để chấm dự báo nhưng chưa từng dùng cho cảnh báo.
- Số tiền được nhân để mức chi trung bình bằng mức của khảo sát, rồi chấm lại ở mức của bộ sinh cũ.

Điều kiện nằm trong `GATE` của `scripts/train_alerts_vietnam.py`, viết trước kết quả đầu tiên và không nới. Cách tính được
chọn trên nhóm phát triển. Nhóm cuối chỉ chạy một lần. Số đầy đủ: [alerts_report.json](alerts_report.json).

## Kết quả cuối (mức chi của khảo sát)

| | Sber, v1.0.0 | Sber, v1.1.0 | Berka, v1.0.0 | Berka, v1.1.0 |
|---|---:|---:|---:|---:|
| Tìm ra sự kiện cài thêm | 71,8% | **89,5%** | 67,6% | **88,5%** |
| – khoản lớn nhất từ trước tới nay | 97,8% | 100% | 86,8% | 86,1% |
| – gấp 8–14 lần mức của loại chi | 72,0% | 79,2% | 93,8% | 79,5% |
| – sáu khoản liên tiếp | 45,7% | 89,4% | 22,1% | 100% |
| Khoản thật bị hỏi lại | 13,0% | **6,0%** | 10,4% | **3,3%** |

Ở mức chi của bộ sinh cũ, v1.1.0 cho kết quả gần như giống hệt: 88,9% và 88,5%.

**Dữ liệu hay cách tính?** Cho mỗi bản hỏi lại đúng 5% khoản thật, tỷ lệ tìm ra sự kiện là:

| Học từ | Cách tính | Sber | Berka |
|---|---|---:|---:|
| Bộ sinh cũ | cũ (v1.0.0) | 55,4% | 48,6% |
| Người Việt mẫu | cũ | 62,9% | 12,4% |
| Bộ sinh cũ | mới | 85,2% | 90,6% |
| **Người Việt mẫu** | **mới (v1.1.0)** | **85,9%** | **91,5%** |

Với cách tính mới, đổi dữ liệu chỉ thêm chưa tới 1 điểm. Lợi ích rõ hơn của người mẫu là ngưỡng sát thực tế hơn: hỏi lại 6,0%
khoản thật của khách Sber, so với 9,0% nếu chọn ngưỡng trên bộ sinh cũ.

## Điều kiện trượt

Đề kiểm tra của bộ sinh cũ có 48 khoản. v1.1.0 tìm được 31 và báo nhầm 9; v1.0.0 tìm được 43 và báo nhầm 22. Điều kiện cần ít nhất
39. Đề này đếm từng khoản trong chuỗi dồn dập, nên những khoản đầu chuỗi bị tính là sót dù chuỗi vẫn được phát hiện. Bốn trong sáu
khoản tăng đột biến cũng bị sót thật.

## Giới hạn

- **"Khoản thật bị hỏi lại" không hẳn là báo nhầm:** người thật cũng có lúc chi bất thường, nhưng không có nhãn để biết.
- Sự kiện được cài thêm theo định nghĩa của nhóm. 89% không phải là "độ chính xác trên người Việt".
- Năm khoản chi đầu tiên của người mới không bao giờ bị hỏi, vì chưa biết thói quen.
- Sổ mới mở dễ bị hỏi nhầm hơn: trên nhóm Sber dùng để phát triển, 8,5% khoản thật trong tuần đầu bị hỏi, so với 5,8% sau 60 ngày.
  Bản demo F4.1 có một ví dụ: bữa tối 139.000 ₫ ở ngày thứ ba. Ba cách sửa đã thử không giảm tỷ lệ chung (vẫn 6,0%) nên chưa áp dụng.
- KSMS không có giờ giao dịch, nên mô hình không dùng giờ. Một khoản nhỏ lúc 3 giờ sáng sẽ không bị hỏi.
- `scripts/retrain.py` chưa huấn luyện lại được mô hình này từ phản hồi. Nó không còn tự thay mô hình đang dùng nếu mô hình đó học từ
  bộ dữ liệu khác.

## Một bộ dữ liệu cho những mô hình nào?

| Mô hình | Dùng chung người Việt mẫu? |
|---|---|
| Cảnh báo bất thường | Được, bản `v1.1.0` |
| Dự báo cuối tháng | Đã thử, trượt 2 điều kiện; ứng dụng vẫn dùng `month-v1.0.0` |
| Phân loại giao dịch, Hỏi Sổ Mây | Không. Hai mô hình này học từ câu chữ, khảo sát không có câu chữ nào |

## Chạy lại

```bash
uv run python scripts/train_alerts_vietnam.py fit
uv run python scripts/train_alerts_vietnam.py check
uv run python scripts/train_alerts_vietnam.py build
```

Lệnh đã dùng để bật trong ứng dụng, dù một điều kiện trượt:

```bash
uv run python scripts/train_alerts_vietnam.py activate --despite-failed
```

Trả lại bản cũ: sửa `artifacts/models/active.json` thành `"version": "v1.0.0"`, `"dataset_name": "synthetic"` và
`"bundle_dir": "../synthetic/models/v1.0.0"`.
