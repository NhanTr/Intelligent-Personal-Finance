# Người Việt mẫu theo nhóm chi tiêu

Dữ liệu ở đây là **dữ liệu mô phỏng**, không phải giao dịch của người Việt thật. Mức chi và cơ cấu chi
của từng nhóm được hiệu chỉnh theo bảng chi tiêu của Khảo sát mức sống dân cư (KSMS) 2024. Tài liệu này
ghi rõ phần nào có căn cứ, phần nào là giả định và phần nào không đạt.

## Nguồn

| Phần | Nguồn | Tệp |
|---|---|---|
| Mức chi và cơ cấu chi | Cục Thống kê, *Kết quả Khảo sát mức sống dân cư Việt Nam năm 2024* ([trang](https://www.nso.gov.vn/du-lieu-va-so-lieu-thong-ke/2026/03/ket-qua-khao-sat-muc-song-dan-cu-viet-nam-nam-2024/), [PDF](https://www.nso.gov.vn/wp-content/uploads/2026/03/Sach-Khao-sat-muc-song-dan-cu-2024.pdf)) | `data/reference/ksms_2024.csv`, mỗi số kèm bảng và trang |
| Nhịp chi theo ngày | Giao dịch thẻ ẩn danh của Sber (Nga, 2017–2018), 2.946 khách | `data/reference/spending_rhythm.json`, chỉ có số tổng hợp |

KSMS không cho biết người ta chi vào ngày nào, nên nhịp chi phải mượn từ người Nga. **Chưa có bằng chứng
nhịp này đúng với người Việt.**

## Mười nhóm

Chia theo thành thị hoặc nông thôn và 5 nhóm thu nhập. Tổng chi là số công bố (bảng 6.7, nghìn
đồng/người/tháng). Cơ cấu là **ước tính**: KSMS công bố cơ cấu theo thu nhập (6.14) và theo khu vực
(6.10) ở hai bảng riêng, nên hai bảng được kết hợp bằng phương pháp khớp tỷ lệ lặp (IPF).

| Nhóm | Tổng chi | Ăn uống | Nhà ở, điện nước | Đi lại, điện thoại | Mua sắm | Y tế | Giáo dục | Giải trí | Khác |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Thành thị 1 | 2.038,6 | 50,7% | 10,8% | 11,3% | 9,0% | 5,5% | 7,3% | 0,9% | 4,6% |
| Thành thị 2 | 2.838,2 | 48,9% | 10,8% | 11,1% | 9,3% | 4,6% | 9,2% | 1,4% | 4,7% |
| Thành thị 3 | 3.390,8 | 47,1% | 11,1% | 12,0% | 9,1% | 4,4% | 9,9% | 1,9% | 4,6% |
| Thành thị 4 | 4.064,0 | 45,1% | 11,4% | 13,3% | 9,3% | 4,3% | 9,1% | 2,7% | 4,7% |
| Thành thị 5 | 5.629,6 | 43,9% | 11,6% | 14,1% | 9,5% | 4,3% | 8,7% | 3,2% | 4,8% |
| Nông thôn 1 | 1.319,1 | 52,7% | 11,0% | 11,6% | 9,9% | 5,8% | 4,2% | 0,7% | 4,2% |
| Nông thôn 2 | 1.861,6 | 50,2% | 10,0% | 13,4% | 10,1% | 5,9% | 5,3% | 0,9% | 4,3% |
| Nông thôn 3 | 2.324,7 | 48,6% | 9,5% | 14,2% | 10,3% | 5,6% | 6,3% | 1,1% | 4,5% |
| Nông thôn 4 | 2.668,3 | 48,4% | 9,6% | 13,6% | 10,7% | 5,0% | 6,8% | 1,4% | 4,6% |
| Nông thôn 5 | 3.416,1 | 45,9% | 10,0% | 15,0% | 10,3% | 4,7% | 7,7% | 2,1% | 4,4% |

Chất đốt được tính vào nhà ở, điện nước vì ứng dụng xếp các khoản này vào hóa đơn.

## Kết quả kiểm tra cuối: 13/15 điều kiện đạt

Ngưỡng nằm trong `GATE` của `scripts/validate_vietnam.py`, viết trước lần đo đầu tiên và không nới lần nào.
Bước cuối chỉ chạy một lần. Số đầy đủ: [final_report.json](final_report.json).

| Lớp | Câu hỏi | Kết quả | Đạt |
|---|---|---|---|
| 1 | Khớp bảng KSMS đã dùng? | Lệch lớn nhất 0,13% (ngưỡng 2%) | Đạt |
| 2 | Cơ cấu chi của 6 vùng (bảng 6.12, không dùng khi sinh)? | Lệch trung bình 1,04 điểm (ngưỡng 1,5) | Đạt |
| 2 | Tốt hơn việc lấy cơ cấu chung cả nước? | 1,04 so với 1,03 điểm | **Không đạt** |
| 2 | Tỷ lệ hộ chi y tế trên 10% (bảng 6.25, không dùng khi sinh)? | 6,3% so với 9,0% của KSMS (ngưỡng 4,5–18%) | Đạt, nhưng thấp hơn thật |
| 2 | Nhóm nghèo nhất gặp nhiều hơn nhóm giàu nhất? | 9,4% và 3,9%; KSMS: 11% và 7% | Đạt |
| 3 | Máy có phân biệt được nhịp mẫu với nhịp thật? | AUC 0,828 (ngưỡng 0,80; 0,5 là không phân biệt được) | **Không đạt** |
| 3 | Giống thật hơn bộ sinh cũ? | 0,828 so với 0,991 | Đạt |
| 4 | Học chỉ từ người mẫu rồi dự báo người thật (8 điều kiện) | Xem bảng dưới | Đạt cả 8 |

Lớp 4, sai số WAPE trung bình của 5 lần huấn luyện (thấp hơn là tốt hơn):

| Người thật | Số người | Lấy trung bình | Học từ bộ sinh cũ | Học từ người mẫu mới |
|---|---:|---:|---:|---:|
| Sber, dưới 28 ngày | 800 | 79,3% | 68,2% | **67,2%** |
| Sber, từ 28 ngày | 800 | 70,4% | 70,4% | **63,4%** |
| Berka, dưới 28 ngày | 795 | 170,8% | 174,5% | **159,8%** |
| Berka, từ 28 ngày | 799 | 122,8% | 116,2% | **107,5%** |

## Đọc kết quả thế nào cho đúng

- **Lớp 1 không chứng minh gì nhiều.** Bộ sinh được chỉnh cho khớp các bảng này nên khớp là đương nhiên;
  lớp 1 chỉ cho thấy không có lỗi tính toán.
- **Không dùng bộ này để nói về từng vùng.** Cơ cấu suy từ mức chi không hơn cơ cấu chung cả nước, nên khác
  biệt giữa các vùng không chỉ do mức chi.
- **Nhịp chi gần với thật nhưng vẫn phân biệt được.** Còn lệch ở ngày chi lớn nhất (9,6% so với 8,8%
  tổng chi) và quãng nghỉ dài nhất (5 so với 6 ngày).
- **Kết quả trên Berka đáng tin hơn kết quả trên Sber.** Nhịp chi được đo từ khách Sber khác, nhưng vẫn cùng
  một ngân hàng. Berka thì hoàn toàn khác nguồn. Tuy vậy, sai số trên Berka vẫn rất cao và dao động nhiều
  giữa các lần huấn luyện.
- **Lớp 3 và 4 kiểm tra trên người Nga và Séc**, không phải người Việt.

## Giả định, không phải số liệu khảo sát

| Giả định | Giá trị |
|---|---|
| Người thuê nhà | 15% ở thành thị, 5% ở nông thôn; tiền nhà ở gấp 5 lần trung bình của nhóm |
| Người đóng học phí hằng tháng | 50% |
| Độ lệch giữa người với người của tiền điện nước, tiền thuê, học phí | 0,3; 0,2; 0,5 (thang log) |
| Khác biệt giữa người với người trong cùng nhóm | Như khách Sber |
| Số người một hộ khi so với bảng 6.25 | 3 và 4 xen kẽ (trung bình của KSMS là 3,5) |

KSMS tính bình quân đầu người trong hộ, gồm cả trẻ em và người già. Một người dùng ứng dụng có thể chi
nhiều hơn. Sinh viên và người trẻ thuê trọ không có nhóm riêng.

## Những lần chỉnh trước khi kiểm tra cuối

Cả ba lần chỉnh đều dựa trên nhóm phát triển, không đụng đến nhóm kiểm tra cuối:

1. Thay phân phối số tiền có công thức sẵn bằng phân vị đo từ khách Sber.
2. Thêm mức chi chung của mỗi người, vì người trả nhiều cho một loại thường trả nhiều cho loại khác. Cùng
   lúc, lớp 4 chuyển từ một lần huấn luyện sang trung bình 5 lần, vì một lần dao động quá lớn trên Berka.
3. Tính tỷ trọng theo từng khách thay vì cộng dồn tiền của mọi khách. Cùng lúc, lớp 1 và phần y tế tăng từ
   300 lên 900 người mỗi nhóm.

Khách Sber ở ba bước (đo nhịp, chỉnh, kiểm tra cuối) không trùng nhau. Tài khoản Berka kết thúc bằng 8 hoặc 9
chưa từng dùng cho bộ sinh này, nhưng đã dùng để kiểm tra mô hình dự báo trước đây. Toàn bộ khách Sber từng
được đếm gộp khi khảo sát bộ dữ liệu ban đầu.

## Câu có thể dùng trong báo cáo

> Nhóm tạo người dùng mô phỏng cho 10 nhóm dân cư, hiệu chỉnh theo bảng chi tiêu của KSMS 2024 (Cục Thống
> kê). Trong 15 điều kiện đặt trước, 13 điều kiện đạt. Mô hình học chỉ từ dữ liệu này dự báo người dùng thật ở
> hai ngân hàng nước ngoài tốt hơn cách lấy trung bình và bộ sinh cũ. Nhóm chưa kiểm chứng được trên giao
> dịch của người Việt.

Không nên viết "dữ liệu người Việt thật" hay "độ chính xác trên người Việt". Muốn nói vậy vẫn cần giao dịch
thật của người Việt, dù chỉ vài người.

## Chạy lại

```bash
uv run python scripts/prepare_sber_data.py
uv run python scripts/prepare_bank_data.py
uv run python scripts/validate_vietnam.py measure
uv run python scripts/validate_vietnam.py check
uv run python scripts/validate_vietnam.py export
```

`export` ghi 100 người (10 người mỗi nhóm, 26 tuần) vào `data/processed/vietnam/transactions.csv`, tệp này không
đưa vào Git. Mô hình của ứng dụng chưa dùng dữ liệu này. Cảnh báo bất thường học từ dữ liệu này: [ALERTS.md](ALERTS.md).
