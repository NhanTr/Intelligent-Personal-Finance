# Dự báo chi tiêu cá nhân (F3 v2)

Chức năng trả lời một câu hỏi: **trong 7 ngày tới tôi sẽ chi khoảng bao nhiêu, và có vượt ngân sách không?**
Tài liệu này mô tả cách làm, số đo và giới hạn. Mọi số đo mô hình ở đây đến từ **dữ liệu mô phỏng**.

## Vì sao cần bản v2

Bản v1 học số tiền tuyệt đối từ 8 hồ sơ mô phỏng và cần 28 ngày lịch sử do người dùng tự xác nhận.
Với người có mức chi khác các hồ sơ đó, v1 sai rất nhiều. Bản v2 chia mọi số tiền cho mức chi thường ngày
của chính người dùng, nên cùng một mô hình dùng được cho người chi ít lẫn người chi nhiều.

Ba tài khoản demo vẫn dùng v1. Gói mô hình v1, tập kiểm tra cuối và số liệu đã báo cáo không thay đổi.

## Đối chiếu tiêu chí hệ thống thông minh

| Tiêu chí trong bài giảng | Cách đáp ứng | Xem ở đâu |
|---|---|---|
| C1: mục tiêu có ý nghĩa; C3: mục tiêu đo được | Dự báo tổng chi 7 ngày và so với ngân sách; đo bằng WAPE, MAE và độ phủ của khoảng dự báo | Màn Dự báo, `holdout_report.json` |
| C1: cải thiện theo thời gian nhờ tương tác | Lưu dự báo, đối chiếu khi tuần kết thúc, tự điều chỉnh cho từng người | `forecast_learning.py` |
| C3: trải nghiệm giảm thiểu sai sót | Khoảng thấp–cao, mức tin cậy, lý do, từ chối đưa số khi thiếu dữ liệu | Màn Dự báo |
| C3: tạo dữ liệu để phát triển | Mỗi dự báo lưu ngữ cảnh, kết quả thật và phản hồi của người dùng | Bảng `forecast_log` |
| C3: khái quát hóa, phân bố lỗi | Đánh giá trên 100 người mô phỏng chưa từng dùng để huấn luyện; báo lỗi theo từng người | `holdout_report.json` |
| C3: đánh giá ngoại tuyến và trực tuyến | Ngoại tuyến: tập giữ riêng. Trực tuyến: sai số thật sau mỗi 7 ngày | Mục "Dự báo trước so với thực tế" |
| C1: hỗ trợ ra quyết định | Mức chi tối đa mỗi ngày để không vượt ngân sách tháng | Màn Dự báo |
| C4: lưu tri thức, kiểm tra, vận hành | Mô hình có phiên bản và mã băm; thiếu mô hình thì dùng mức chi trung bình và ghi rõ | `artifacts/forecast/` |

## Người dùng nhận được gì

| Lịch sử | Kết quả |
|---|---|
| Chưa đặt số dư đầu kỳ | Hướng dẫn đặt số dư trong Ví |
| Dưới 7 ngày | Tiến độ và ngày dự kiến có dự báo, không đưa số |
| 7–27 ngày | Dự báo sớm, khoảng rộng, tin cậy thấp |
| Từ 28 ngày | Dự báo đầy đủ |

Lịch sử bắt đầu từ khoảng người dùng đã xác nhận. Nếu chưa xác nhận, ứng dụng lấy ngày trọn vẹn đầu tiên sau
số dư đầu kỳ **muộn nhất** của các ví đang dùng và ghi là "ước tính". Ngày đầu không bao giờ được suy từ giao dịch.
Lịch sử ước tính luôn có độ tin cậy thấp. Muốn đạt mức cao cần lịch sử đã xác nhận, ít nhất 4 tuần đối chiếu,
sai số không quá 30% và ít nhất 70% số tuần nằm trong khoảng dự báo.

## Mô hình

- **Đầu vào:** 18 đặc trưng tương đối, gồm nhịp chi 7 và 14 ngày, mức dao động, tỷ lệ ngày không chi, thời điểm
  trong tuần/tháng và khoản chi cùng ngày của tháng trước. Chỉ dùng dữ liệu đến hết ngày dự báo.
- **Thuật toán:** gradient boosting tối ưu sai số tuyệt đối. Được chọn trong 4 ứng viên bằng kiểm định chéo theo người
  trên 160 người mô phỏng.
- **Khoảng 80%:** lấy từ sai số trên những người không có mặt trong lần huấn luyện đó.
- **Lý do:** thay từng nhóm tín hiệu bằng giá trị trung vị rồi xem dự báo thay đổi bao nhiêu.

## Vòng tự cải thiện

1. Mỗi ngày máy chủ đang chạy, hệ thống lưu một dự báo cho từng tài khoản cá nhân, kể cả khi người dùng không mở màn hình.
2. Khi đủ 7 ngày, tổng chi thật được ghi cạnh dự báo.
3. Từ 4 tuần không chồng nhau, hệ thống chọn cách sai ít hơn giữa mô hình và mức chi trung bình, rồi tính hệ số
   điều chỉnh trong giới hạn 0,6–1,6. Hệ số chỉ được dùng nếu nó giảm sai số trên những tuần không tham gia tính hệ số.
4. Phản hồi "Hợp lý / Quá cao / Quá thấp" được lưu để phân tích, không tự sửa mô hình.

Vòng này điều chỉnh kết quả cho từng người, **không huấn luyện lại mô hình chung**. Dữ liệu của người này không ảnh hưởng người khác.
Kết quả "chạy lại trên lịch sử" luôn có nhãn riêng và không tham gia điều chỉnh.

## Kết quả trên tập giữ riêng

Mô hình được khóa ở commit `ec6ba30`. Sau đó tập gồm 100 người mô phỏng mới (hạt giống khác) được mở đúng một lần.
Điều kiện chấp nhận viết trước khi mở: tốt hơn mọi cách so sánh và khoảng 80% phải phủ 70–90%. Cả 7 điều kiện đều đạt.

| WAPE (thấp hơn là tốt hơn) | 7–27 ngày | Từ 28 ngày |
|---|---:|---:|
| Tổng 7 ngày gần nhất | 84,9% | 84,9% |
| Mức chi trung bình | 77,8% | 62,5% |
| Mô hình v1 | không hỗ trợ | 155,6% |
| **Mô hình v2** | **61,1%** | **41,3%** |
| Độ phủ khoảng dự báo của v2 | 80,2% | 80,3% |

Phân bố lỗi theo người khi có từ 28 ngày: trung vị WAPE là 40%, nhưng 10% số người có WAPE trên 63%.

## Giới hạn

- Người giữ riêng là người mới nhưng do **cùng một bộ sinh dữ liệu** với tập huấn luyện v2 tạo ra. Vì vậy so sánh này có lợi cho v2,
  còn v1 học từ bộ sinh khác. Kết quả chưa chứng minh độ chính xác trên người dùng thật.
- v2 có xu hướng **dự báo thấp**: tổng dự báo thấp hơn thực tế khoảng 20% khi dưới 28 ngày và 9% khi từ 28 ngày.
  Lý do là mô hình nhắm vào mức dễ xảy ra nhất, còn các khoản lớn bất ngờ kéo tổng thật lên. Nên đọc cả đầu cao của khoảng dự báo.
- Khi lịch sử chưa đủ một tháng, tiền nhà và hóa đơn định kỳ có thể chưa được tính.
- Ngày hôm nay thường chưa ghi hết nên dự báo buổi sáng có thể khác buổi tối.
- Cần ít nhất 4 tuần vận hành mới có điều chỉnh cá nhân.

## Chạy lại

```bash
uv run python scripts/train_personal_forecast.py train     # khoảng 30 giây, chỉ dùng tập phát triển
```

Lệnh `holdout` từ chối chạy lần thứ hai vì báo cáo đã tồn tại. Muốn đánh giá mô hình mới, hãy đặt phiên bản mới và hạt giống mới;
không xóa báo cáo cũ để chạy lại.
Test: `tests/test_personal_forecast_model.py`, `tests/test_personal_forecast_api.py`, `mobile/test/personal_forecast_test.dart`.
