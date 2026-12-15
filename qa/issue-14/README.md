# Rà độc lập cảnh báo validation — D4-01 (#14)

## Cập nhật theo ủy quyền ngày 15/12/2026

Khoa yêu cầu Codex thực hiện thay cả hai phần Khoa và Duy. Kết quả tại
[hồ sơ AI](ai-review-20261215/summary.json) gồm hai phiếu 60/60 có lý do và
[ngữ cảnh nhân quả](ai-review-20261215/causal-context.json). Mỗi lượt có 58 nhãn
`hop_ly`, 2 `khong_du_ngu_canh` (hai khoản y tế có rất ít lịch sử). Nhóm
`top_alert`: 28 hợp lý, 2 thiếu ngữ cảnh; nhóm ngẫu nhiên: 30 hợp lý.

Hai phiếu cùng do AI thực hiện từ cùng nguồn; số bất đồng bằng 0 không đo độ
tin cậy giữa hai người. Không phải nhãn độc lập của Khoa/Duy hoặc ground truth
gian lận. Giữ phiếu và CSV nguồn gốc nguyên vẹn; bản ghép có provenance tại
[reviewed-validation.csv](ai-review-20261215/reviewed-validation.csv). Các nhãn
không được đưa vào retrain hoặc dùng đổi ngưỡng model v1.0.0.

Khoa đã chấp nhận ngoại lệ phương pháp này cùng cấu hình/hash trước lần đánh giá test ngày 15/12/2026. [Xác nhận và audit](../../docs/integration-review-20261215/final-test/README.md) ghi rõ người thực hiện Codex, số người rà độc lập vẫn là 0. #14/#17 chờ nghiệm thu hồ sơ PR #65.

## Bộ mẫu để Nhân xác nhận

Dùng [CSV xuất từ validation](../../artifacts/synthetic/anomaly_manual_review_validation.csv) tại commit `e025080f9879b02247631c2926025fd850c5b515`. SHA-256 của tệp nguồn là `b803e80c4ab4f569f4e02761ec175d69262079fbde1dca3d71ecabf59479632e`. Phiên bản nguồn là [bundle synthetic v1.0.0](../../artifacts/synthetic/models/v1.0.0/metadata.json), cấu hình `1968cd04cb6f343d`, seed 42. Metadata ghi kỳ validation từ 30/06 đến 28/08/2026. Các dòng đã chọn có thời điểm từ 02/07 đến 28/08/2026 theo UTC+7.

Đối chiếu tệp tại ngày 10/12/2026 cho kết quả **60 dòng, 60 mã giao dịch duy nhất, 8 tài khoản synthetic, 30 `top_alert` và 30 `random_sample`**. [Mã xuất mẫu](../../src/finance_ml/reporting/review_export.py) xếp hạng theo điểm giảm dần và mã giao dịch để phá hòa, rồi rút 30 dòng từ phần còn lại bằng seed cố định. Nhân xác nhận mẫu khớp tập validation và đầu ra bàn giao #10 trước khi bắt đầu hai lượt chính thức. Biên bản này chỉ kiểm tra tính toàn vẹn của tệp đã xuất.

## Tiêu chí chốt trước khi gán nhãn

Mỗi người tải một bản riêng của [phiếu gán nhãn](review-sheet.csv). Phiếu có cùng mã, tài khoản, thời điểm, số tiền và danh mục như tệp nguồn. Trình tự theo mã giao dịch và phiếu ẩn nhóm lấy mẫu, điểm, cờ và lý do phía model để hai lượt đầu độc lập. Cần thêm ngữ cảnh thì yêu cầu cùng một bộ đối chiếu lịch sử cùng tài khoản chỉ sử dụng dữ liệu có trước thời điểm giao dịch trong train hoặc validation. Ghi nguồn ngữ cảnh và thời điểm đối chiếu trong ghi chú.

- `can_kiem_tra` · Có bằng chứng cụ thể giao dịch lệch đáng kể khỏi hành vi quen thuộc của tài khoản hoặc có chi tiết cần xác minh. Nêu rõ dấu hiệu và ngữ cảnh đối chiếu.
- `hop_ly` · Ngữ cảnh hiện có giải thích được giao dịch, chẳng hạn số tiền và nhịp chi phù hợp khoản định kỳ cùng danh mục. Ghi lý do.
- `khong_du_ngu_canh` · Chưa có đủ bằng chứng để chọn một trong hai nhãn kia. Ghi phần ngữ cảnh còn thiếu. Số tiền lớn tự nó không đủ để kết luận.

Duy và Khoa hoàn thành 60 dòng riêng, ghi thời điểm và phiên bản tệp nguồn. Mỗi người bàn giao toàn bộ nhãn và lý do sau khi xong lượt của mình. Giữ nguyên hai phiếu gốc trước khi đối chiếu.

## Sau hai lượt độc lập

Ghép phiếu theo `transaction_id`. Xác thực đủ 60 mã duy nhất mỗi phiếu, đủ nhãn trong ba giá trị cho phép và có ghi chú từng dòng. Điền vào bản bàn giao `duy_label` và `khoa_label` từ đúng lượt đánh giá. Giữ các cột nguồn, ghi bất đồng theo mã và nguyên nhân trong `reviewer_notes` hoặc biên bản liên kết. Báo số lượng theo nhóm mẫu, số đồng ý, số bất đồng và số thiếu ngữ cảnh. Nhân xem xét cảnh báo sai dựa trên các kết luận đã đối chiếu, nêu rõ cỡ mẫu và giới hạn chọn mẫu, rồi dùng kết quả cho #17 và #19.

Tập này là **validation synthetic chọn theo điểm và lấy mẫu bổ sung**. Tỷ lệ theo nhóm chỉ mô tả 60 dòng đã rà. Nhãn bất thường chèn sẵn thuộc dữ liệu mô phỏng và cần báo cáo riêng với nhãn nhận xét thủ công. Tại thời điểm chuẩn bị phiếu, tập test cuối kỳ giữ khóa; trạng thái hiện tại đã đánh giá một lần theo audit final-test.

## Trạng thái bàn giao

- Đã kiểm tra phiên bản, hash và cấu trúc bộ mẫu, đồng thời chuẩn bị tiêu chí và phiếu gán nhãn.
- Cột nhãn nguồn có **Duy 0/60, Khoa 0/60**. Chưa có số bất đồng hay kết luận cảnh báo sai.
- Nhân đã xác nhận nguồn; phương pháp hai người ban đầu được thay bằng hai lượt AI theo ủy quyền và chấp nhận của Khoa. Không tự điền hoặc nhận danh tính người khác.
