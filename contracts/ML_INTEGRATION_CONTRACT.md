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

# Nạp 1 lần trong lifespan/startup của FastAPI; tự động fallback về Baseline nếu thiếu file model
ML_BUNDLE = ModelBundleLoader(Path("artifacts/models/active.json"), allow_baseline_fallback=True).load()
```

---

## 2. API Python Suy luận cho Khoa (`FastAPI`)

### 2.1. F3 — Dự báo tổng chi 7 ngày tiếp theo

```python
from datetime import date
import json
from pathlib import Path
import pandas as pd
from finance_ml.inference.predictor import predict_next_7d

manifest = json.loads(Path("data/demo/k1_demo_manifest.json").read_text(encoding="utf-8"))
profile = next(p for p in manifest["profiles"] if p["user_id"] == "user_001")
as_of = date.fromisoformat(manifest["forecast_as_of_date"])
tracking_start = date.fromisoformat(profile["tracking_start_date"])
tracking_end = date.fromisoformat(profile["tracking_end_date"])
# Backend kiểm tra metadata đã xác nhận trước khi gọi predictor.
# Thiếu khoảng hoặc as_of ngoài khoảng: trả insufficient_data, không suy từ min/max giao dịch.
assert tracking_start <= as_of <= tracking_end

result = predict_next_7d(
    transactions_df=user_tx_df,          # DataFrame giao dịch của user_id lấy từ SQLite
    user_id="user_001",
    as_of_date=as_of,                    # Demo: 2026-08-21, dự báo 22–28/08 trước tập test
    bundle=ML_BUNDLE,
    tracking_start_date=tracking_start,  # Lịch sử đầy đủ từ manifest/DB; KHÔNG dùng ngày tạo tài khoản
)
payload_dict = result.model_dump(mode="json")
```

Metadata seed dùng [manifest demo chung](../data/demo/k1_demo_manifest.json); HTTP
login và `/auth/me` công khai `demo_context.forecast_as_of_date` để UI gửi cùng ngày
gốc. CSV demo 200 dòng cũ không xác nhận lịch sử đầy đủ đến ngày cuối file. Phần
kiểm tra khoảng thuộc HTTP adapter; predictor Python hiện có không tự biết ngày
kết thúc đã xác nhận. Hợp đồng HTTP 0.2.0 quy định việc kiểm tra này và cách seed.

**Các trạng thái `status` trả về cho UI của Duy (`D3`):**
- `"ok"`: Dự báo thành công từ mô hình đã chọn trên validation (`predicted_total_vnd` là số thực `>= 0`, đơn vị `"VND"`).
- `"fallback_baseline"`: Đang trả dự báo bằng tổng chi 7 ngày gần nhất (`baseline_last_7d`) do chưa có file model hoặc mô hình ML không vượt baseline.
- `"insufficient_data"`: Người dùng có `< 28` ngày lịch sử (`predicted_total_vnd = null`, kèm `days_available` và `min_days_required = 28`). UI hiển thị rõ thông báo chưa đủ lịch sử thay vì vẽ số `0`.

**Tài khoản cá nhân (0.8.0):** HTTP adapter dùng mô hình cá nhân (v3 từ 0.10.0) với tối thiểu 7 ngày và trả thêm `personal`;
hàm `predict_next_7d` cùng ba trạng thái trên giữ nguyên cho tài khoản demo. Chi tiết: [SMART_FORECAST](../docs/SMART_FORECAST.md).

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

Script tự động kiểm định phiên bản mới so với phiên bản đang chạy trên **cùng cửa sổ validation mới** và chỉ cập nhật `artifacts/models/active.json` nếu vượt qua cổng chất lượng.

---

## 4. Tệp JSON Mẫu (`contracts/samples/`)

Duy (`D1–D3`) và Khoa (`K1–K3`) có thể dùng trực tiếp các mẫu JSON đã kiểm tra hợp lệ bằng Pydantic tại:
- `contracts/samples/forecast_request.json`
- `contracts/samples/forecast_response_ok.json`
- `contracts/samples/forecast_response_insufficient.json`
- `contracts/samples/anomaly_request.json`
- `contracts/samples/anomaly_response.json`
