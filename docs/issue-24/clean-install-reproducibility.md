# Biên bản Cài sạch Bản Ứng viên Độc lập và Xác minh Khả năng Tái lập — `N4-02` (#24)

> **Giới hạn sau review 15/12/2026:** bằng chứng bên dưới thuộc SHA `bd63933`, không chứng nhận ứng viên hiện tại. Các ca trong bảng chủ yếu chứng minh HTTP/API; chưa có log/ảnh đủ để xác nhận thao tác Flutter trong lượt cài macOS này. Giữ #24 mở đến khi đối chiếu SHA ứng viên mới, cài sạch và có kết quả UI/API tương ứng. Khoa đã bổ sung hướng dẫn POSIX và pin Flutter trong đợt tích hợp; kiểm chứng bổ sung do Codex thực hiện sẽ ghi riêng, không gán cho Nhân.

- **Issue:** [#24 — `[N4-02]` Cài sạch bản ứng viên và xác minh khả năng tái lập](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/24)
- **Người thực hiện (Người cài độc lập thứ hai):** Nhân (`@NhanTr`)
- **Người rà soát & chủ sở hữu đóng gói `#23`:** Khoa (`@KhoaTryHard`)
- **Nhánh bàn giao:** `test/nhan-n4-clean-install-20261213-144237`
- **SHA ứng viên được kiểm chứng (`origin/develop`):** **`bd63933e98609df77cf07f8cc5fed2a0dfacd718`**
- **Thời điểm thực nghiệm:** `2026-12-13 14:43–14:46 Asia/Saigon (UTC+7)`

---

## 1. Cấu hình Máy Độc lập & Phương pháp Cài Sạch Cô lập 100%

Để bảo đảm **không phụ thuộc bất kỳ đường dẫn máy Windows của Khoa/Duy hay `.venv` / SQLite có sẵn trên máy Nhân**, bài kiểm chứng trích xuất trực tiếp cây mã nguồn sạch từ `git archive bd63933e98609df77cf07f8cc5fed2a0dfacd718` ra thư mục tạm mới hoàn toàn (`/tmp/ipf-clean-24-*/clean-repo`) với một môi trường ảo trống (`UV_PROJECT_ENVIRONMENT=/tmp/ipf-clean-24-*/clean-venv`):

- **Hệ điều hành & Kiến trúc:** `macOS-27.2.1-arm64-arm-64bit-Mach-O` (`Apple Silicon arm64`, shell `zsh`) — khác hoàn toàn nền tảng Windows PowerShell của Khoa và Duy.
- **Trình quản lý gói & Runtime khóa:** `uv 0.12.1` · **`Python 3.12.11`** (`uv.lock` khớp `55` gói khóa cứng: `fastapi==0.165.0`, `uvicorn==0.55.0`, `scikit-learn==1.9.1`, `pandas==2.3.3`, `numpy==2.5.5`, `joblib==1.6.0`, `pydantic==2.14.4`).
- **Phiên bản Model & Dữ liệu Demo nạp khi chạy:**
  - Model bundle: `v1.0.0` (`artifacts/models/active.json` → `../synthetic/models/v1.0.0`, SHA-256 `bundle.joblib`: `03ebf53ea3151afef3f019188c7d9d275d3895202ab31d7f627e1492bd21665f`).
  - Manifest seed demo: `data/demo/k1_demo_manifest.json` (`dataset_id = k1_synthetic_three_users`, `version = 1.0.0`, `1,191` giao dịch: `388` `user_001` + `389` `user_002` + `414` `user_003`).

### Lệnh cài đặt & khởi chạy từ đầu trên macOS / Linux (`zsh` / `bash`) tương đương `README.md`
```bash
# 1. Cài đặt bộ phụ thuộc khóa Python 3.12 vào venv sạch
uv sync --python 3.12 --frozen

# 2. Khởi tạo SQLite schema v2 và seed dữ liệu demo tin cậy
CLEAN_DB=".cache/clean-demo/finance.sqlite3"
uv run --no-sync python -m finance_api --db-path "$CLEAN_DB" init-db
uv run --no-sync python -m finance_api --db-path "$CLEAN_DB" seed-demo --manifest data/demo/k1_demo_manifest.json

# 3. Khởi động dịch vụ HTTP (nạp bundle v1.0.0 một lần trong lifespan)
uv run --no-sync python -m finance_api --db-path "$CLEAN_DB" serve --port 8000
```

---

## 2. Kết quả Kiểm chứng Thực tế: Khởi tạo, 5 Luồng `F1–F5`, Restart, Xử lý Lỗi và Tái lập ML

| Hạng mục / Ca kiểm chứng | Lệnh / Thao tác thực tế trên bản cài sạch | Expected | Actual (Log thực đo) | Kết luận |
| :--- | :--- | :--- | :--- | :---: |
| **1. Cài đặt khóa `uv.lock`** | `uv sync --python 3.12 --frozen` trên `clean-venv` trống | Cài thành công Python `3.12.x`, không lệch phiên bản ML/API | Thành công (`Python 3.12.11`), nạp đúng `bundle.joblib` không cảnh báo lệch `scikit-learn` | **Đạt** |
| **2. Chặn chạy khi chưa `init-db`** | Gọi `python -m finance_api --db-path <missing> serve` trước khi tạo DB | Thoát mã `1`, không tự tạo DB rỗng ngầm, chỉ dẫn chạy `init-db` | `exit: 1` · `Command failed: DB file does not exist; run python -m finance_api init-db first` | **Đạt** |
| **3. `init-db` & `seed-demo` + chống seed đè** | Chạy `init-db`, `seed-demo` lần 1, rồi gọi lại `seed-demo` lần 2 | Schema v2 sẵn sàng, nạp 3 tài khoản / `1,191` dòng; lần 2 từ chối mã `1` và giữ nguyên dữ liệu | `DB schema ready (version 2)` → `Seeded three demo accounts and 1191 transactions.` → Lần 2 `exit: 1` (`Demo seed requires an initialized, empty DB; existing data was kept`) | **Đạt** |
| **4. Health & Luồng `F1` (Auth, CRUD, Tách user)** | `GET /health`, đăng nhập `user_001` & `user_002`, `GET /categories`, `POST /transactions` (`123,456 VND`), `user_002` đọc trộm ID của `user_001` | Health `0.3.0`; đủ `12` danh mục; tạo `201` giữ microsecond UTC+7; truy cập chéo trả `404 NOT_FOUND` | `{'status': 'ok', 'contract_version': '0.3.0'}`; `POST 201`; `user_002 GET` trả **`404`** | **Đạt** |
| **5. Luồng `F2` (Thống kê mô tả)** | `GET /stats?start_date=2026-08-01&end_date=2026-08-21` trên phiên `user_001` | Trả tổng thu/chi/chênh lệch nguyên VND, đã loại chuyển khoản nội bộ | `{'income_vnd': 4558000, 'expense_vnd': 3842000, 'balance_vnd': 716000}` | **Đạt** |
| **6. Luồng `F3` (Dự báo 7 ngày & Biên `< 28` ngày)** | `GET /forecast?as_of_date=2026-08-21` và `?as_of_date=2026-01-27` (`27` ngày) | `21/08`: `status="ok"`, `v1.0.0`, `709,187.02 VND`; `27/01`: `status="insufficient_data"`, `days_available=27` | `predicted_total_vnd = 709187.02` (`v1.0.0`); `27d -> insufficient_data` | **Đạt** |
| **7. Luồng `F4` (Cảnh báo, Fingerprint & CSV Export)** | `GET /anomalies`, lấy `Transaction-Fingerprint` đơn lẻ trên `syn_user_001_00002`, `POST .../feedback`, `GET /feedback/export` | Chấm `365` khoản chi (`26` cảnh báo), lưu feedback `200`, xuất đúng CSV 5 cột | `flagged = 26 / 365`; lưu `syn_user_001_00002` thành công và xuất trong CSV `/feedback/export` | **Đạt** |
| **8. Luồng `F5` (Ngân sách & 3 kịch bản tiết kiệm)** | `PUT /budget` (`12M / 2M / 8M / 4M / 3M`) cho `user_001`; kiểm tra `GET /budget` từ `user_002` | `user_001`: `configured` → 3 kịch bản `[10, 8, 7]` tháng; `user_002`: `not_configured` | Khớp 100% (`months = [10, 8, 7]`, `user_002` tách biệt hoàn toàn) | **Đạt** |
| **9. Restart Server không mất dữ liệu** | Dừng tiến trình `uvicorn` số 1, khởi động tiến trình mới trên cùng file SQLite, dùng lại Bearer token cũ | Phiên đăng nhập, giao dịch `persist_after_restart_001`, ngân sách F5 và phản hồi F4 còn nguyên | Cả 4 lệnh `GET /auth/me`, `/transactions/...`, `/budget`, `/feedback/export` đều trả `200` khớp trước restart | **Đạt** |
| **10. Thiếu file Model (`Fallback an toàn`)** | Đặt `FINANCE_MODEL_POINTER` trỏ tới đường dẫn không tồn tại rồi khởi động server | Server không crash; F3 trả `fallback_baseline`, F4 trả `model_unavailable` | `F3 -> status="fallback_baseline"` (`679,000.0 VND`), `F4 -> status="model_unavailable"` (`items=[]`) | **Đạt** |
| **11. Tái lập ML Validation (Giữ khóa Tập `Test`)** | Chạy `scripts/generate_data.py` và `scripts/evaluate.py --dataset synthetic` (không truyền `--unlock-test`) trên cây cài sạch | Sinh đúng `4,182` giao dịch / `9` hồ sơ; tái lập `random_forest` Validation MAE `500,307.65 VND`; **không mở khóa `test`** | `Reproduced RF Validation MAE: 500307.65 VND`; `[synthetic] Validation & rolling CV complete. Test split remains LOCKED (policy 2A)`; `test_evaluation_lock exists: False` | **Đạt** |

---

## 3. Ghi nhận Phát hiện Đa nền tảng & Đề xuất Bổ sung Hướng dẫn cho `#23 (K4-01)`

Không phát hiện lỗi phần mềm chặn chạy hay lỗi phụ thuộc đường dẫn cứng máy Khoa (`0` blocker trên Python Backend / SQLite / ML). Tuy nhiên, dưới góc nhìn người cài độc lập trên **macOS (`zsh`)**, Nhân ghi nhận **2 điểm nhỏ về tài liệu hướng dẫn** để `@KhoaTryHard` bổ sung vào gói đóng gói ứng viên [`#23 K4-01`](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/23):

1. **Bổ sung khối lệnh POSIX (`bash`/`zsh`) song song với PowerShell trong `README.md` và `mobile/README.md`:**
   - Hiện tại các khối lệnh khởi tạo biến môi trường và đường dẫn (`$env:FINANCE_DB_PATH`, `$somayDb = Join-Path $PWD ...`, `Push-Location` / `Pop-Location`) chỉ viết cho Windows PowerShell. Người dùng macOS/Linux cần đổi sang cú pháp `CLEAN_DB=".cache/somay-flutter/finance.sqlite3"` như mục 1 ở trên.
2. **Ghi chú rõ yêu cầu khớp đúng phiên bản `Flutter 3.50.2` khi chạy `--enforce-lockfile`:**
   - Trong `mobile/README.md` có lệnh `flutter pub get --enforce-lockfile` (thiết kế cho `Flutter 3.50.2` như trong `.github/workflows/ci.yml`). Trên máy macOS cài Flutter qua Homebrew ở phiên bản khác (ví dụ `Flutter 3.47.5` / `Dart 3.13.4`), SDK pin gói transitive `test_api` ở `0.7.12` thay vì `0.7.14` nên `--enforce-lockfile` sẽ từ chối hoặc làm bẩn `mobile/pubspec.lock` nếu chạy `flutter pub get` thường. Hướng dẫn `#23` nên nhấn mạnh cài đúng `Flutter 3.50.2` (hoặc tải artifact `flutter-web-<sha>` từ CI nếu máy demo không cài đúng phiên bản Flutter SDK).

---

## 4. Trạng thái Nghiệm thu `#24`
- Bản tích hợp tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718` đã chứng minh **cài sạch và tái lập thành công 100%** trên máy thứ hai độc lập (`macOS arm64`, `Python 3.12.11`).
- Khi `@KhoaTryHard` chốt đóng gói chính thức tại `#23`, nếu SHA ứng viên cuối có cập nhật thêm tài liệu hướng dẫn, Nhân sẵn sàng chạy xác nhận lại SHA mới để chốt đóng `#24`.
