# Dự báo chi tiêu cá nhân (F3 v3, kèm thử nghiệm v4)

Chức năng trả lời một câu hỏi: **trong 7 ngày tới tôi sẽ chi khoảng bao nhiêu, và có vượt ngân sách không?**
Tài liệu này mô tả cách làm, số đo và giới hạn.

## Các bản mô hình

| Bản | Học từ | Vấn đề |
|---|---|---|
| v1 | 8 hồ sơ mô phỏng, số tiền tuyệt đối | Cần 28 ngày lịch sử đã xác nhận; sai rất nhiều với người có mức chi khác |
| v2 | 160 người mô phỏng, số tiền tương đối | Tốt trên mô phỏng, nhưng trên tài khoản ngân hàng thật lại **kém hơn cách lấy trung bình** |
| **v3 (bản chính, trên `develop`)** | 2.700 tài khoản ngân hàng thật và 300 người mô phỏng | Với khách hàng thật chi tiêu dày, từ 28 ngày, **không hơn cách lấy trung bình** |
| v4 (thử nghiệm, chỉ trên nhánh này) | Như v3, thêm khoảng 3.000 khách hàng dùng thẻ thật | Chỉ hơn v3 rõ rệt ở một nhóm; xem [Thử nghiệm v4](#thử-nghiệm-v4) |

Ba tài khoản demo vẫn dùng v1. Mô hình, tập kiểm tra cuối và số liệu đã báo cáo của v1, v2 và v3 không thay đổi.
Các mục từ "Dữ liệu" đến "Giới hạn" mô tả v3; v4 giữ nguyên cách làm đó, trừ những điểm ghi ở mục "Thử nghiệm v4".

## Dữ liệu

- **Thật:** bộ [Berka / PKDD'99](https://relational.fel.cvut.cz/dataset/Financial), hơn một triệu giao dịch ẩn danh của
  4.500 tài khoản tại một ngân hàng Séc, 1993–1998. `scripts/prepare_bank_data.py` tải
  [bản sao công khai](https://github.com/ldaniel/fgv-exploratory-data-analysis) và kiểm tra mã băm.
- **Mô phỏng:** `population.py` sinh người dùng khác nhau về mức chi, tiền nhà, ngày trả hóa đơn và độ đều đặn.
- Bản sao không ghi giấy phép, nên dữ liệu gốc chỉ nằm trong `data/raw/` (Git bỏ qua). Repo chỉ lưu nguồn, mã băm và kết quả tổng hợp.
- Dữ liệu của người dùng ứng dụng không được dùng để huấn luyện.

Chia theo **người**, không chia theo ngày, nên không ai có mặt ở hai nhóm:

| Nhóm | Tài khoản thật (chữ số cuối) | Người mô phỏng | Dùng để |
|---|---|---:|---|
| Huấn luyện | 2–7 (60%) | 300 | Học mô hình |
| Tinh chỉnh | 0, 1 (20%) | 200 | Chọn mô hình, tính khoảng dự báo |
| Kiểm tra cuối | 8, 9 (20%) | 200 | Mở đúng một lần |

## Đối chiếu tiêu chí hệ thống thông minh

| Tiêu chí trong bài giảng | Cách đáp ứng | Xem ở đâu |
|---|---|---|
| C1: mục tiêu có ý nghĩa; C3: mục tiêu đo được | Dự báo tổng chi 7 ngày và so với ngân sách; đo bằng WAPE và độ phủ của khoảng dự báo | Màn Dự báo, `holdout_report.json` |
| C1: cải thiện theo thời gian nhờ tương tác | Lưu dự báo, đối chiếu khi tuần kết thúc, tự điều chỉnh cho từng người; tôn trọng câu trả lời "không phải khoản định kỳ" | `forecast_learning.py` |
| C3: dữ liệu không chỉ tự tạo | Học và kiểm tra trên tài khoản ngân hàng thật | `prepare_bank_data.py` |
| C3: khái quát hóa, phân bố lỗi | Đánh giá trên người chưa từng dùng; báo lỗi theo nguồn dữ liệu, độ dài lịch sử và theo người | `holdout_report.json` |
| C3: trải nghiệm giảm thiểu sai sót | Khoảng thấp–cao, mức tin cậy, lý do, từ chối đưa số khi thiếu dữ liệu | Màn Dự báo |
| C3: tạo dữ liệu để phát triển | Mỗi dự báo lưu ngữ cảnh, kết quả thật và phản hồi của người dùng | Bảng `forecast_log` |
| C3: đánh giá ngoại tuyến và trực tuyến | Ngoại tuyến: tập kiểm tra cuối. Trực tuyến: sai số thật sau mỗi 7 ngày | Mục "Dự báo trước so với thực tế" |
| C1: hỗ trợ ra quyết định | Mức chi thường ngày tối đa để không vượt ngân sách tháng, sau khi trừ khoản định kỳ chưa trả | Màn Dự báo |
| C4: lưu tri thức, kiểm tra, vận hành | Mô hình có phiên bản và mã băm; thiếu mô hình thì dùng mức chi trung bình và ghi rõ | `artifacts/forecast/` |

## Người dùng nhận được gì

| Lịch sử | Kết quả |
|---|---|
| Chưa đặt số dư đầu kỳ | Hướng dẫn đặt số dư trong Ví |
| Dưới 7 ngày | Tiến độ và ngày dự kiến có dự báo, không đưa số |
| 7–27 ngày | Dự báo sớm, khoảng rộng, tin cậy thấp |
| Từ 28 ngày | Dự báo đầy đủ |
| Có khoản định kỳ đến hạn | Tách riêng từng khoản và phần chi thường ngày |

Lịch sử bắt đầu từ khoảng người dùng đã xác nhận. Nếu chưa xác nhận, ứng dụng lấy ngày trọn vẹn đầu tiên sau
số dư đầu kỳ **muộn nhất** của các ví đang dùng và ghi là "ước tính". Ngày đầu không bao giờ được suy từ giao dịch.
Lịch sử ước tính luôn có độ tin cậy thấp. Muốn đạt mức cao cần lịch sử đã xác nhận, ít nhất 4 tuần đối chiếu,
sai số không quá 30% và ít nhất 70% số tuần nằm trong khoảng dự báo.

## Mô hình

- **Đơn vị:** mọi số tiền chia cho mức chi trung bình tuần trong 90 ngày của chính người dùng, nên cùng một mô hình dùng được
  cho người chi ít lẫn người chi nhiều.
- **Đầu vào:** 18 đặc trưng của v2 và 7 đặc trưng mới: khoản định kỳ đến hạn trong 7 ngày tới, mức chi ngoài khoản định kỳ, mức chi
  tháng gần nhất, mức chi cùng những ngày này ở các tháng trước, độ dài lịch sử và số giao dịch mỗi tuần.
  Chỉ dùng dữ liệu đến hết ngày dự báo.
- **Khoản định kỳ:** dùng chung quy tắc với màn Cảnh báo (`recurring.py`). Khoản quá hạn vài ngày mà chưa thấy trả vẫn được tính.
- **Thuật toán:** gradient boosting theo phân vị 55%, chọn trong 4 mức (50–65%) trên nhóm tinh chỉnh. Sai số của mỗi người được tính
  so với mức chi của chính họ. Tài khoản thật và người mô phỏng có tổng trọng số bằng nhau.
- **Khoảng 80%:** hai mô hình phân vị 10% và 90%, rồi dịch đầu cao để phủ đúng 80% số tuần của nhóm tinh chỉnh.
- **Lý do:** thay từng nhóm tín hiệu bằng giá trị thường gặp rồi xem dự báo thay đổi bao nhiêu.

## Vòng tự cải thiện

1. Mỗi ngày máy chủ đang chạy, hệ thống lưu một dự báo cho từng tài khoản cá nhân, kể cả khi người dùng không mở màn hình.
2. Khi đủ 7 ngày, tổng chi thật được ghi cạnh dự báo.
3. Từ 4 tuần không chồng nhau, hệ thống chọn cách sai ít hơn giữa mô hình và mức chi trung bình, rồi tính hệ số
   điều chỉnh trong giới hạn 0,6–1,6. Hệ số chỉ được dùng nếu nó giảm sai số trên những tuần không tham gia tính hệ số.
4. Phản hồi "Hợp lý / Quá cao / Quá thấp" được lưu để phân tích, không tự sửa mô hình.

Vòng này điều chỉnh kết quả cho từng người, **không huấn luyện lại mô hình chung**. Dữ liệu của người này không ảnh hưởng người khác.
Kết quả "chạy lại trên lịch sử" luôn có nhãn riêng và không tham gia điều chỉnh.

## Kết quả trên tập kiểm tra cuối

Mô hình được khóa ở commit `0625c64`, sau đó tập cuối được mở đúng một lần: 890 tài khoản thật và 200 người mô phỏng chưa từng dùng.
Điều kiện viết trước khi mở, và cả 10 điều kiện đều đạt:

- trên tài khoản thật, tốt hơn mức chi trung bình và v2, cả khi lịch sử ngắn lẫn đầy đủ;
- trên người mô phỏng, không kém v2 quá 2 điểm phần trăm;
- khoảng 80% phủ từ 70% đến 90% số tuần, ở cả bốn nhóm.

| WAPE (thấp hơn là tốt hơn) | Thật, từ 28 ngày | Thật, 7–14 ngày | Mô phỏng, từ 28 ngày | Mô phỏng, 7–14 ngày |
|---|---:|---:|---:|---:|
| Mức chi trung bình | 123,3% | 171,0% | 63,7% | 84,2% |
| Mô hình v2 | 173,0% | 310,8% | 41,2% | 63,6% |
| **Mô hình v3** | **74,7%** | **100,6%** | **39,4%** | **62,7%** |
| Độ phủ khoảng dự báo của v3 | 81,3% | 78,2% | 79,6% | 79,6% |

Từ 28 ngày, v3 tốt hơn mức chi trung bình ở 94% số tài khoản thật.

Quy tắc nhận diện khoản định kỳ, so với lệnh chuyển định kỳ của ngân hàng trên cùng 890 tài khoản: **đúng 99,0%** số khoản đã nhận,
**tìm được 94,4%** số khoản thật. Quy tắc không được xem danh sách lệnh này.

## Giới hạn

- **Tài khoản thật chỉ có 7–14 ngày lịch sử thì chưa dự báo được.** WAPE 100,6% không tốt hơn việc luôn đoán 0 đồng. Các tài khoản này chỉ
  có khoảng 3–4 khoản chi mỗi tháng. Vì vậy màn hình luôn ghi "Dự báo sớm" và tin cậy thấp.
- **v3 dự báo thấp:** tổng dự báo trên tài khoản thật từ 28 ngày thấp hơn thực tế 51%, vì phần lớn tiền nằm ở vài tuần chi rất lớn và khó đoán.
  Với người mô phỏng chi đều, mức này là 9%. Nên đọc cả đầu cao của khoảng dự báo; cảnh báo ngân sách cũng dùng đầu cao.
- Dữ liệu thật là tài khoản ngân hàng Séc thập niên 1990, không phải ví của người Việt hiện nay. Độ chính xác với người dùng ứng dụng
  chỉ biết được qua mục "Dự báo trước so với thực tế".
- Người mô phỏng kiểm tra do cùng bộ sinh với nhóm huấn luyện tạo ra, nên số ở hai cột mô phỏng có phần thuận lợi.
- Khoản định kỳ cần ít nhất hai lần trả mới nhận ra được.
- Ngày hôm nay thường chưa ghi hết nên dự báo buổi sáng có thể khác buổi tối.
- Cần ít nhất 4 tuần vận hành mới có điều chỉnh cá nhân.

## Thử nghiệm v4

**Quyết định: không đưa v4 vào `develop`.** v4 đạt các điều kiện đặt trước, nhưng chỉ hơn v3 rõ rệt ở khách Sber có từ 28 ngày lịch sử; các nhóm khác
gần như ngang hoặc kém nhẹ, và v4 dự báo thấp nhiều hơn trên chính nhóm Sber. Nhánh này giữ mã, mô hình và báo cáo để đối chiếu; `active.json` trên nhánh trỏ tới v4.

**Lý do.** Berka chỉ có khoảng 3,6 khoản chi mỗi tháng (trung vị), thưa hơn nhiều so với người ghi chi tiêu hằng ngày. v4 học thêm từ một nguồn thật dày hơn.

**Nguồn mới:** [Sber Age Group](https://huggingface.co/datasets/pytorch-lifestream/age-group-prediction), 26 triệu giao dịch thẻ ẩn danh của 30.000 khách
hàng cá nhân tại một ngân hàng Nga; trung vị 36 khoản chi mỗi tháng. `scripts/prepare_sber_data.py` tải đúng một phiên bản và kiểm tra mã băm.

- **Ngày thật.** Bộ gốc chỉ đánh số ngày 0–729. Ngày 0 là 01/01/2017: lượng mua hoa đạt đỉnh đúng 14/2, 8/3 và Ngày của Mẹ ở Nga trong cả hai năm,
  hai ngày vắng nhất là hai ngày 1/1. Đây là suy luận của nhóm, không phải thông tin do nguồn công bố.
- **Danh mục.** 204 nhóm chi được ánh xạ sang danh mục của ứng dụng. Mua ngoại tệ và giao dịch chứng khoán bị loại vì là tiền của chính người đó.
- **Giấy phép.** Nguồn không ghi, nên dữ liệu gốc chỉ nằm trong `data/raw/` như Berka.

| Nhóm | Berka (chữ số cuối) | Sber (hai chữ số cuối) | Người mô phỏng |
|---|---|---|---:|
| Huấn luyện | 2–7 | 00–09 | 300 |
| Tinh chỉnh | 0, 1 | 10–12 | 200 |
| Kiểm tra cuối | 8, 9 (**đã mở một lần cho v3**) | 13–15 (chưa dùng) | 200 (hạt giống mới) |

Vì nhóm Berka 8, 9 đã được xem khi đánh giá v3, với v4 nó chỉ dùng để kiểm tra không bị kém đi, không phải bằng chứng mới.

**Khác v3:** cùng 25 đặc trưng; cây lớn hơn (63 lá) cho giá trị dự báo; người mô phỏng có trọng số 1,5 vì dữ liệu thẻ gần như không có tiền thuê nhà.
Các lựa chọn này chỉ dựa trên nhóm tinh chỉnh.

**Điều kiện để thay v3**, viết trước khi huấn luyện: trên Sber phải tốt hơn cả cách lấy trung bình và v3; trên Berka và mô phỏng không kém v3 quá
2 điểm phần trăm; độ phủ 70–90% ở cả sáu nhóm. Tập kiểm tra cuối được mở đúng một lần và **cả 14 điều kiện đều đạt**.

Kết quả trên tập kiểm tra cuối (867 khách Sber, 889 tài khoản Berka, 200 người mô phỏng):

| WAPE | Lấy trung bình 28 ngày | v3 | v4 | Độ phủ của v4 |
|---|---:|---:|---:|---:|
| Sber, từ 28 ngày | 71,6% | 72,3% | **64,8%** | 77,3% |
| Sber, 7–14 ngày | 78,4% | 68,6% | **67,6%** | 79,9% |
| Berka, từ 28 ngày | 123,3% | 74,7% | **74,5%** | 81,8% |
| Berka, 7–14 ngày | 171,0% | **100,6%** | 101,9% | 78,5% |
| Mô phỏng, từ 28 ngày | 58,1% | **39,2%** | 40,1% | 83,8% |
| Mô phỏng, 7–14 ngày | 75,7% | **58,5%** | 58,9% | 81,9% |

- Trên khách Sber từ 28 ngày, v4 tốt hơn cách lấy trung bình ở **65% số người**; v3 chỉ 45%.
- Lịch sử càng dài v4 càng lợi trên Sber: 66,9% với 28 ngày, 64,5% với 60 ngày, 62,7% với 190 ngày. v3 không có xu hướng này.
- Đổi lại, v4 kém v3 từ 0,3 đến 1,2 điểm ở ba nhóm còn lại.
- v4 vẫn dự báo thấp khi có từ 28 ngày: 25% trên Sber, 51% trên Berka, 16% trên người mô phỏng. Trên Sber, v3 chỉ thấp 10%.
- Với 7–14 ngày lịch sử trên Berka, v4 vẫn không hơn việc luôn đoán 0 đồng.

Báo cáo ghi mô hình được khóa ở commit `511f3ab`. Lời nhắn của commit đó được sửa sau khi kiểm tra nên mã hiện tại là `bd97649`; nội dung tệp
không đổi (cùng mã cây `fe28341d`), và `model_sha256` trong báo cáo khớp với tệp mô hình v4.

**Giới hạn của Sber:** chỉ gồm khách có từ 700 giao dịch trong hai năm, nên không đại diện cho người ít dùng thẻ; không có thu nhập, tiền mặt hay nội dung giao dịch; là người Nga, không phải người Việt.

## Chạy lại

```bash
uv run python scripts/prepare_bank_data.py                 # tải dữ liệu công khai vào data/raw
uv run python scripts/prepare_sber_data.py                 # khoảng 150 MB, vào data/raw
uv run python scripts/train_personal_forecast.py train     # khoảng 2 phút, không đọc tập kiểm tra cuối
```

Lệnh `holdout` từ chối chạy lần thứ hai vì báo cáo đã tồn tại. Muốn đánh giá mô hình mới, hãy đặt phiên bản mới, hạt giống mới và một
phần tài khoản khác; không xóa báo cáo cũ để chạy lại. Mã huấn luyện v2 nằm ở commit `ec6ba30`, v3 ở `0625c64`.
Test: `tests/test_personal_forecast_model.py`, `tests/test_sber_data.py`, `tests/test_personal_forecast_api.py`, `mobile/test/personal_forecast_test.dart`.
