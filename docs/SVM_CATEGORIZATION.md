# Phân loại thu/chi bằng SVM — bản demo local

## Kế hoạch và phạm vi đã triển khai

Branch được tạo từ develop và tích hợp phiên bản danh mục 7a6d110 trước khi sửa mã.
Hai bộ TF-IDF (word 1–2, char 3–5) + LinearSVC phân loại riêng Thu và Chi.
Chọn C trong 0.1/1/10 bằng Macro-F1 validation. Mô hình F3/F4 giữ nguyên.
Lựa chọn thủ công > quy tắc cá nhân > SVM. Quy tắc cá nhân mâu thuẫn cần xác nhận.
Nếu thiếu/hỏng mô hình, dùng bộ quy tắc cũ; lỗi mô hình không chặn đồng bộ.
Chỉ giao dịch mới tự được phân loại. Không tự cập nhật lịch sử hoặc chuyển nội bộ.

Nhập tay: lựa chọn Tự phân loại, preview sau 400ms, bỏ kết quả đến muộn; server tính lại
trên nội dung cuối cùng. Người dùng có thể chọn danh mục cụ thể bất cứ lúc nào.
Thu chi: bấm danh mục để xem tối đa ba gợi ý và xác nhận/sửa. Danh mục cá nhân được
hỗ trợ qua quy tắc và thao tác chọn của người dùng, không phải nhãn SVM mới.

## Dữ liệu và giới hạn

`data/classification/demo.csv`: 1.440 biến thể từ 240 nội dung gốc biên soạn;
120 hàng cho mỗi cặp chiều/danh mục (9 Chi, 3 Thu). Sáu biến thể cùng nhóm được
giữ cùng train/validation/test 60/20/20, kiểm tra trùng văn bản đã chuẩn hóa.
Đây là **dữ liệu mô phỏng được tác giả gán nhãn**, không phải 1.440 giao dịch thật
độc lập hoặc một bộ sao kê được người dùng xác nhận. Không có đánh giá độc lập của
người gán nhãn thứ hai. Các biến thể cùng nhóm tương quan; cần nêu số nhóm khi báo cáo.

Điều kiện tự gán theo nhãn: ít nhất 20 hàng validation được chấp nhận, precision >=95%,
đồng thời vượt ngưỡng margin và gap đã chọn. Khác/nội dung thiếu luôn cần xác nhận.
Điểm SVM là margin, không phải xác suất. Ngưỡng không được điều chỉnh từ kết quả test.

Kết quả test giữ riêng (216 Chi/36 nhóm, 72 Thu/12 nhóm):

| Chỉ số | Chi | Thu |
|---|---:|---:|
| Macro-F1 SVM | 0,6943 | 1,0000 |
| Macro-F1 quy tắc cũ | 0,3537 | 0,4127 |
| Đúng trong top 3 | 88,89% | 100% |
| Số hàng tự phân loại | 30/216 | 5/72 |
| Precision trong phần tự phân loại | 30/30 | 5/5 |

Top 3 của Thu gồm đủ ba nhãn nên không phải thước đo phân biệt hữu ích cho riêng Thu.
Coverage tự động còn thấp: 13,89% Chi và 6,94% Thu; phần còn lại cần xác nhận.
100% trên tập con nhỏ này không phải bảo đảm chính xác thực tế. Báo cáo đầy đủ gồm
precision/recall từng nhóm và confusion matrix ở `artifacts/categorization/svm-demo-v1/report.json`.

## Chạy và cập nhật mô hình

Model local được nạp một lần khi khởi động; không gọi LLM hay dịch vụ AI.
`FINANCE_CLASSIFIER_ENABLED=0` tắt SVM; `FINANCE_CLASSIFIER_POINTER` chỉ định pointer
do người vận hành quản lý. Không nạp joblib từ upload của người dùng.
Bundle public demo v1 được commit để máy mới chạy được; thay phiên bản cần restart backend.

```powershell
.venv/Scripts/python.exe scripts/build_classification_corpus.py
.venv/Scripts/python.exe scripts/train_categorization.py --version svm-demo-v2 --promote
```

Chỉ thêm `--evaluate-test` cho lượt đánh giá đã chốt. Không ghi đè một phiên bản cũ.
Huấn luyện lại từ CSV xuất riêng: thêm `--feedback-csv <duong-dan-local>`.
Chỉ nhận nhãn user_confirmed tương thích, đưa vào train và từ chối trùng held-out.
Promotion so sánh lại mô hình cũ/mới trên cùng validation, không được giảm Macro-F1
ở bất kỳ chiều nào. Dữ liệu phản hồi và artifact retrain riêng không đưa vào Git.
Chỉ dữ liệu demo mới được đưa vào kho artifacts public; không tự gộp dữ liệu các tài khoản.

## API / lưu trữ

Contract 0.7.0, SQLite v5, backup trước migration. Hai bảng classification_predictions
và classification_feedback tham chiếu chủ tài khoản/giao dịch, cascade khi xóa giao dịch.

- POST `/classification/preview`: type income/expense, content tối đa 2.000 ký tự.
  Trả category/source/needs_review/model_version/dataset_kind/reason/candidates.
- POST `/transactions`: classification_mode mặc định manual giữ client cũ; auto bỏ
  category, không gửi custom_category_id hoặc bật is_internal_transfer.
- Transaction thêm classification_model_version; classification_source có svm;
  bộ lọc automatic gồm rule và svm đã qua điều kiện tự gán.
- GET `/transactions/{id}/classification`: gợi ý hiện tại cùng fingerprint.
- PATCH `/transactions/{id}`: có thể gửi classification_fingerprint khi xác nhận;
  trả 409 nếu giao dịch đã thay đổi. Xác nhận cùng nhãn cũng được lưu là feedback.
- GET `/classification/feedback/export`: CSV riêng theo chủ tài khoản, chỉ nhãn xác nhận
  vẫn khớp nội dung/chiều/danh mục hiện tại. Che chuỗi mã số dài; người vận hành cần
  tiếp tục rà thông tin riêng trong văn bản trước khi chia sẻ dữ liệu này.

Preview không tạo dữ liệu học; kết quả auto không được coi là nhãn đúng. Sửa ghi chú
không xác nhận danh mục. Đồng bộ lại không ghi đè lựa chọn. Cookie mutations dùng CSRF.

## Nghiệm thu thủ công

1. Thu chi → Thêm → giữ Tự phân loại → nhập `khám bệnh tại phòng khám`; kiểm tra gợi ý,
   lưu và thấy trạng thái tự phân loại bằng mô hình.
2. Nhập nội dung `Nguyen Van A chuyen tien`; lưu ở Khác/Cần phân loại, rồi chọn danh mục.
3. Chọn danh mục cụ thể trước khi lưu; kiểm tra lựa chọn thắng dự đoán.
4. Tạo quy tắc cá nhân cho nội dung trên; kiểm tra quy tắc được ưu tiên.
5. Xem Cách phân loại; kiểm tra mobile, đổi Thu/Chi nhanh và mạng lỗi.
6. Giao dịch ngân hàng giả lập có nội dung tương ứng được phân loại khi nhập mới;
   sau khi sửa danh mục, đồng bộ lại phải giữ nguyên tiền/thời gian/chiều và lựa chọn.

Bản live dùng bản sao database cá nhân. Không seed dữ liệu mô phỏng hoặc tạo giao dịch
ngân hàng giả trong database MB để nghiệm thu.

## Bản chạy thử ngày 19/12/2026

- Branch: `feat/khoa-k4-svm-categorization-20261219-065420`, từ develop và kế thừa phần danh mục/quy tắc của PR #73.
- Web local: `http://localhost:8511`, dùng `.cache/svm-live/personal.sqlite3`, tách khỏi bản nguồn `.cache/ledger-live/personal.sqlite3`.
- Đã đối chiếu giữ nguyên 2 chủ tài khoản, 2 ví và 12 giao dịch nguồn. Đồng bộ live nhận thêm 3 giao dịch; cả 3 có nguồn phân loại SVM và cần người dùng xác nhận. Đây là kiểm tra tích hợp, không phải bằng chứng độ chính xác mô hình.
- Google OAuth chưa được cấu hình trong tiến trình local này (`google_enabled=false`); dùng tên đăng nhập/mật khẩu tài khoản hiện có. Không thay đổi mật khẩu hoặc tạo tài khoản trong dữ liệu cá nhân.
- Flutter release Web build thành công; hash JavaScript phục vụ qua HTTP khớp bản build.
- Flutter: 36 tests qua; analyze không có error/warning, còn 78 thông báo mức info (chủ yếu deprecation/style SDK).
- Playwright: nhập nội dung, xem gợi ý, lưu tự động, xử lý nội dung chưa rõ; ảnh màn hình ở 390/768/1360px trong `.cache/svm-evidence/`. Google được giả lập trong test, database test tách biệt dữ liệu MB.
- Kiểm tra hồi quy giao diện lọc, danh mục riêng và quy tắc qua bài `qa/e2e/test_ledger_categories.py`.

- Backend: toàn bộ 579 tests qua trong lần chạy cuối (`.cache/svm-full-final.xml`). Browser xác nhận gợi ý chuyển sang manual và xuất phản hồi đã xác nhận cũng qua.
