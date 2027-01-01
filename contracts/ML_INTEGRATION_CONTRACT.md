# Hợp đồng Tích hợp Học máy (ML Integration Contract — K3 & D3)

Tài liệu này khóa giao diện giữa package `finance_ml` (Nhân), backend `FastAPI` (Khoa — `K2/K3`) và giao diện `Flutter` (Duy — `D2/D3`).

---

## 1. Môi trường & Khóa Phiên bản Thư viện

- **Python:** `3.12.x`
- **Cài đặt đồng bộ:** Cài đúng danh sách pin cứng trong `requirements-ml.txt` (`scikit-learn==1.9.1`, `pandas==2.3.3`, `numpy==2.5.5`, `joblib==1.6.0`, `pydantic==2.14.4`) và cài package `pip install --no-deps -e .` để đảm bảo nạp `.joblib` không lệch phiên bản.
- **Nạp mô hình 1 lần khi khởi động FastAPI:**

```python
from pathlib import Path
from finance_ml.inference.loader import ModelBundleLoader

# Nạp 1 lần trong lifespan/startup của FastAPI; F4 trả model_unavailable nếu thiếu model
ML_BUNDLE = ModelBundleLoader(Path("artifacts/models/active.json"), allow_baseline_fallback=True).load()
```

---

## 2. API Python Suy luận cho Khoa (`FastAPI`)

### 2.1. F3 — Dự báo chi tiêu cuối tháng

FastAPI nạp `month-v1.0.0` từ `artifacts/month_outlook/active.json` bằng
`finance_ml.models.month_outlook.load_month_forecaster`. Bộ dự báo tháng hoạt động độc lập với F4.
`GET /forecast/month` dùng tài khoản của phiên đăng nhập và mốc ngày do máy chủ xác định.
Khi đủ lịch sử, `expected` chứa tổng chi dự kiến, khoảng thấp và cao, cùng khả năng vượt ngân sách nếu có.
Các trạng thái `short_history`, `no_spending` và `model_unavailable` giữ nguyên phần thông tin ngân sách.

Phiên bản HTTP 0.16.0 ngừng dự báo tuần cho cả tài khoản cá nhân và demo.
Dữ liệu cũ trong `forecast_log` được giữ lại. Không còn hàm dự báo tuần trong gói Python.


### 2.2. F4 — Chấm điểm bất thường giao dịch & Giải thích ngữ cảnh

```python
from finance_ml.inference.predictor import detect_anomalies

batch = detect_anomalies(
    transactions_df=user_tx_df,          # Toàn bộ lịch sử của user để tính đặc trưng nhân quả chính xác
    user_id="user_001",
    bundle=ML_BUNDLE,
    target_transaction_ids=None,         # Hoặc truyền danh sách ID mới nhập để chỉ lấy kết quả các dòng đó
)
payload_dict = batch.model_dump(mode="json")
```

`detect_anomalies` luôn trả `review_group="review"`. Lớp HTTP mới xếp nhóm, vì cần câu trả lời đã lưu của người
dùng và khoản định kỳ từ `finance_ml.recurring.find_bills` (quy tắc thuần, không có mô hình cần huấn luyện).

**Các trạng thái `status` trả về:**
- `"ok"`: Trả danh sách `items`, mỗi phần tử gồm `anomaly_score`, `threshold`, `is_anomaly` và `reasons: list[str]` (tiếng Việt giải thích lý do để UI hiển thị kèm nút xác nhận **Đúng / Sai**).
- `"model_unavailable"`: File model chưa sẵn sàng; trả danh sách rỗng an toàn, không làm lỗi luồng thêm giao dịch.

---

### 2.3. F4.1 dùng lại F4

`finance_api.risk.service` gọi `detect_anomalies` với đúng mô hình đang chạy và chỉ dùng `is_anomaly`; `anomaly_score` và `threshold` được lưu để
truy vết, không quy đổi thành điểm. Mô hình thiếu hoặc lỗi thì F4.1 chạy bằng luật (`rules_only`). Câu trả lời F4.1 không ghi vào
`anomaly_feedback` và không vào file huấn luyện lại. Xem `docs/F4_1_INTELLIGENT_TRANSACTION_RISK_ALERT.md`.

## 3. Lưu Phản hồi & Huấn luyện lại (`Feedback Loop`)

Khi người dùng bấm xác nhận cảnh báo đúng/sai trên UI (`D3`), backend của Khoa (`K3`) lưu bảng phản hồi với đúng 5 trường:
- `transaction_id` (`str`)
- `user_id` (`str`)
- `is_confirmed_anomaly` (`bool`: `true` nếu người dùng xác nhận đúng là bất thường, `false` nếu báo nhầm)
- `model_version` (`str`: lấy từ `AnomalyBatchResult.model_version`)
- `created_at` (`ISO-8601 datetime`)

HTTP request còn yêu cầu `transaction_fingerprint` từ header của lần lấy chi tiết
cảnh báo đơn lẻ. Đây là điều kiện chống phản hồi cũ, không phải trường thứ sáu của
FeedbackRecord/CSV. Backend so sánh trong cùng transaction ghi DB; khác dấu trả
`409 STALE_TRANSACTION`. Xem [quy tắc fingerprint HTTP](HTTP_API_CONTRACT.md#snapshot-và-lưu-feedback-f4).

Khi cần huấn luyện lại mô hình từ dữ liệu cập nhật + file CSV phản hồi xuất từ DB, chạy:

```bash
uv run python scripts/retrain.py \
  --dataset synthetic \
  --version v1.1.0 \
  --feedback-csv path/to/feedback.csv
```

Mặc định, ứng viên phải nạp được, chấm điểm thành công và đạt giới hạn tỷ lệ cảnh báo trên tập validation. Huấn luyện lại trên synthetic không thay thế mô hình Vietnam đang phục vụ ứng dụng.

---

## 4. Tệp JSON Mẫu (`contracts/samples/`)

Duy (`D1–D3`) và Khoa (`K1–K3`) có thể dùng trực tiếp các mẫu JSON đã kiểm tra hợp lệ bằng Pydantic tại:
- `contracts/samples/anomaly_request.json`
- `contracts/samples/anomaly_response.json`
