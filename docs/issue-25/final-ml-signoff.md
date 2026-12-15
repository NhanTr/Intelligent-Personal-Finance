# Biên bản Ký Xác nhận Cuối Phần Dữ liệu / Học máy (`ML Final Sign-off`) — `N4-03` (#25)

> **Trạng thái sau xác nhận Khoa 15/12/2026: đánh giá test đã hoàn tất, chờ nghiệm thu PR.** Các hash/số liệu và chữ ký do Nhân bàn giao dưới đây phản ánh ngày 13/12, SHA `bd63933`. Test đã đánh giá đúng một lần sau xác nhận Khoa, `unlock_count=1`; kết quả bổ sung do Codex thực hiện, chờ nghiệm thu PR #65. #24 vẫn cần phần xác nhận cài sạch độc lập. Hai lượt rà mẫu bổ sung do Codex thực hiện theo ủy quyền Khoa, không phải hai người độc lập. Ruleset hiện yêu cầu 0 approval (xem #58); #57 vẫn chờ phát hành. Hồ sơ khóa cấu hình mới lưu tại [integration-review-20261215](../integration-review-20261215/README.md).

- **Issue:** [#25 — `[N4-03]` Xác nhận dữ liệu/mô hình cuối và diễn tập phần ML](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/25)
- **Người ký xác nhận (Chủ sở hữu gói `N1–N4`):** Nhân (`@NhanTr`)
- **Người rà soát & nhận gói phát hành (`#29 K4-02`):** Khoa (`@KhoaTryHard`)
- **Người đối soát giao diện, slide & video demo (`#27 D4-03`):** Duy (`@khanhduy123qwe-ux`)
- **Nhánh bàn giao:** `docs/nhan-n4-final-ml-signoff-20261213-220855` (tạo từ `origin/develop` tại SHA `bd63933e98609df77cf07f8cc5fed2a0dfacd718`)
- **Thời điểm kiểm chứng & ký xác nhận:** `2026-12-13 22:10 Asia/Saigon (UTC+7)`

---

## 1. Xác nhận Toàn vẹn Nguồn Dữ liệu, Model Active, Seed, Audit Khóa Test và Không Chứa PII

### 1.1. Kiểm toán Bảo mật & Ẩn danh Dữ liệu (`PII Audit = 0 vi phạm`)
Đã quét tự động toàn bộ `26` tệp văn bản dữ liệu, mẫu hợp đồng và siêu dữ liệu trong `data/`, `artifacts/synthetic/`, `artifacts/models/` và `contracts/samples/`:
- **Email cá nhân thật:** `0` bản ghi (`[]`).
- **Số điện thoại / Số tài khoản / Họ tên thật:** `0` bản ghi.
- **Tập định danh người dùng duy nhất trong toàn bộ CSV:** `['user_001', 'user_002', 'user_003', 'user_004', 'user_005', 'user_006', 'user_007', 'user_008', 'user_short_001']` (100% mã mô phỏng ẩn danh).

### 1.2. Đối chiếu Artifact Bản Nộp, Seed và Trạng thái Khóa Kiểm toán
| Hạng mục | Giá trị khóa bản nộp | Mã băm SHA-256 / Bằng chứng |
| :--- | :--- | :--- |
| Nguồn dữ liệu active | `synthetic` (`9` hồ sơ, `4,182` giao dịch hợp lệ, `116` chuyển nội bộ đã tách, `2026-01-01` → `2026-10-27`) | Sinh tái lập từ `configs/default.yaml` (`seed = 42`, `config_hash = 1968cd04cb6f343d`) |
| Con trỏ model active | `artifacts/models/active.json` → `v1.0.0` | `502964d296162dfbd2e2c1be3238f895c30ab939ef443c703ea12aed6889890c` |
| Model Bundle nhị phân | `artifacts/synthetic/models/v1.0.0/bundle.joblib` (`scikit-learn==1.9.1`) | `03ebf53ea3151afef3f019188c7d9d275d3895202ab31d7f627e1492bd21665f` |
| Metadata mô hình `v1.0.0` | `artifacts/synthetic/models/v1.0.0/metadata.json` | `7cd5f82c112a78afeaabd12dd523c2fdd88f08142f3fc3db26bffaa7e74a2d43` |
| Manifest Demo tích hợp | `data/demo/k1_demo_manifest.json` (`1,191` giao dịch 3 user `U001–U003` đến `2026-08-21`) | `e40d9f86536d2f5df4c01c2c7de5f6be629df2163eaef08586318529370eb390` |
| Trạng thái đánh giá Tập `Test` | **Đã đánh giá một lần (`unlock_count=1`)** tại `2026-12-15T18:39:52.772519+07:00` | [Audit/metrics/hash](../integration-review-20261215/final-test/README.md); model/ngưỡng giữ nguyên; không chạy lại để diễn tập |
| Đóng băng tính năng giai đoạn cuối | **`0` lỗi ML chặn demo**; không thêm mô hình hay tính năng mới | Smoke test `v1.0.0` đạt 100%: `F3 (21/08) = 709,187.02 VND`, `F3 (27/01) = insufficient_data`, `F4 = 26/365` |

---

## 2. Đối soát Số liệu và Nguồn xác nhận Giữa Code — Model Card — Báo cáo — Slide — Demo

Bản bàn giao của Nhân ngày 13/12 đối chiếu các số liệu validation/benchmark giữa [`docs/model_card.md`](../model_card.md), chương báo cáo ML [`docs/issue-19/chuong-du-lieu-ml-thuc-nghiem.md`](../issue-19/chuong-du-lieu-ml-thuc-nghiem.md), nội dung slide [`docs/issue-19/slide-ml-ky-thuat.md`](../issue-19/slide-ml-ky-thuat.md) và chương giao diện/demo Flutter của Duy [`docs/issue-27/chuong-ui-kiem-thu.md`](../issue-27/chuong-ui-kiem-thu.md) theo 5 tầng dữ liệu dưới đây. Các hàng test và rà AI được Codex cập nhật ngày 15/12 theo xác nhận Khoa; không gán phần cập nhật thành chữ ký mới của Nhân:

| Tầng dữ liệu / Đánh giá | Số liệu và nguồn xác nhận | Quy tắc trình bày bắt buộc khi ghép bản cuối |
| :--- | :--- | :--- |
| **1. Validation `synthetic` (F3 & F4)** | - F3 (`n = 64` cửa sổ = 8 hồ sơ × 8 mốc, đơn vị VND): Baseline MAE `2,325,125` · LinearReg MAE `1,009,690` (`+56.57%`) · **RandomForest MAE `500,308 VND` (`+78.48%`, RMSE `1,024,847 VND`)**.<br>- Rolling CV 3 folds (`40` mẫu/fold): RF MAE `558,801` → `498,556` → `259,808 VND`.<br>- F4 (`n = 782` khoản chi): `threshold = 0.076514`, cảnh báo **`40 / 782` (`5.12%`)**. | Ghi rõ là kết quả trên tập **Validation của dữ liệu mô phỏng `synthetic`**, dùng để chọn mô hình/ngưỡng; không gọi là hiệu quả thực tế bên ngoài. |
| **2. Tập `Test` Độc lập (`29/08–27/10`)** | RF MAE **317,216 VND**, RMSE **428,210 VND**, cải thiện **86.40%**; baseline MAE 2,332,547 VND; LR 761,424 VND; `64` cửa sổ. F4 **44/779 (5.65%)** | Một lần đánh giá sau khóa cấu hình, số đo synthetic; không tối ưu theo test. [Nguồn](../integration-review-20261215/final-test/test_metrics.json) |
| **3. Benchmark Chèn Bất thường Mô phỏng** | Tệp riêng `anomaly_eval.csv` (`n = 461`, `48` bất thường chèn): báo `69` cảnh báo (`45` TP, `24` FP, `3` FN) → `Precision = 0.652`, `Recall = 0.938`, `F1 = 0.769`. | Báo cáo ở bảng riêng, không gộp vào tỷ lệ cảnh báo Validation thường, không gọi điểm là xác suất gian lận. |
| **4. Rà validation 60 mẫu bằng AI theo ủy quyền (`#14`)** | Hai lượt Codex thay phần Khoa/Duy: 58 hợp lý, 2 thiếu ngữ cảnh/lượt, từ 30 top_alert + 30 random_sample; Khoa đã chấp nhận ngoại lệ phương pháp. | Số người rà độc lập = 0; không diễn giải như nhãn hai người hay ground truth, không dùng để đổi ngưỡng. |
| **5. Số liệu Demo Tích hợp & Độ trễ SLA** | - Tài khoản `U001` tại `2026-08-21` dự báo tuần `22–28/08/2026`: **`709,187.02 VND`** (UI hiển thị **`709.187 VND`**).<br>- Độ trễ Python ML (`25` lượt, macOS arm64 Py3.12.11): `Mean = 71.00 ms`, **`P95 = 75.60 ms`**.<br>- Độ trễ HTTP API (`20` lượt/API, `#27`): Forecast **`P95 = 78.63 ms`**, Anomaly **`P95 = 147.39 ms`** (đều `<< 3,000 ms`). | Nêu rõ cấu hình máy đo và phân biệt độ trễ backend/ML với thời gian dựng giao diện trình duyệt; không quy đổi dự báo 7 ngày thành dự báo tháng. |

---

## 3. Danh mục Tổng hợp Toàn bộ Bàn giao Gói `N1–N4` & `OPS-01` Gửi Khoa (`#29`)

| Issue | Hạng mục bàn giao | Nhánh phiên bản (giữ nguyên lịch sử) | Commit SHA đã đối chiếu | Pull Request |
| :--- | :--- | :--- | :--- | :--- |
| **[#10 N1-01](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/10)** | Nghiệm thu dữ liệu, model `v1.0.0`, contract ML, đối soát CSV 200 dòng & nguồn 60 mẫu `#14` | `docs/nhan-n1-ml-handoff-20261212-232427` | `a370e162d64bcb141db6d1b10e66b7d6827acfef` | [PR #55](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/55) |
| **[#18 N3-02](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/18)** | Sửa adapter namespace `[user_id, transaction_id]` đa user & chứng minh `HTTP Feedback → CSV → Retrain → Quality Gate` | `test/nhan-n3-feedback-retrain-20261212-234042` | `7a1b553eaeb6145b6b6d4e172c74a966e1c8f220` | [PR #56](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/56) |
| **[#5 OPS-01](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/5)** | Tắt Rebase merge, kích hoạt 2 rulesets `protect-develop` (`29399493`) & `protect-main` (`29399494`), mở PR `develop → main` & lưu JSON kiểm chứng | `develop → main` &<br>`chore/nhan-n4-repo-settings-20261213-123921` | `bd63933e98609df77cf07f8cc5fed2a0dfacd718` &<br>`7a3b970009256d568ba08d7ece2979f67e34783b` | [PR #57](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/57) &<br>[PR #58](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/58) |
| **[#17 N3-01](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/17)** | Hồ sơ kiểm toán chia tập/purge/nhân quả, nâng cấp `model_card.py` và đề xuất khóa cấu hình cuối trước khi mở test 1 lần | `test/nhan-n3-final-evaluation-20261213-135010` | `88f40fc33f0378497bed9281425cc8749ff6dd36` | [PR #59](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/59) |
| **[#19 N4-01](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/19)** | Chương báo cáo Dữ liệu/ML/Thực nghiệm hoàn chỉnh & nội dung Slide kỹ thuật 3 phút | `docs/nhan-n4-ml-report-20261213-142932` | `d6d73d7e662ccf0a06d1b8aa4ff43a8198238947` | [PR #60](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/60) |
| **[#24 N4-02](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/24)** | Cài sạch từ `git archive` + `venv` mới trên macOS `arm64`, xác minh 5/5 luồng `F1–F5`, restart, fallback & tái lập ML | `test/nhan-n4-clean-install-20261213-144237` | `965ece6ada8f12e658c4220a45fdcc7039001eb7` | [PR #61](https://github.com/NhanTr/Intelligent-Personal-Finance/pull/61) |
| **[#25 N4-03](https://github.com/NhanTr/Intelligent-Personal-Finance/issues/25)** | Biên bản ký xác nhận cuối phần ML, kiểm toán PII = 0 & kịch bản diễn tập 3 phút + bộ Q&A bảo vệ | `docs/nhan-n4-final-ml-signoff-20261213-220855` | *(commit của PR này)* | *(PR của nhánh này)* |

## 4. Đối chiếu bổ sung sau xác nhận của Khoa

Codex đã đồng bộ kết quả một lần từ cùng metrics vào model card, chương báo cáo, nội dung slide ML và kịch bản Q&A. Bản ký xác nhận Nhân ngày 13/12 vẫn là lịch sử bàn giao; phần bổ sung ngày 15/12 không ký thay Nhân/Duy. Bằng chứng GitHub approval của PR #65 vẫn cần người khác theo CONTRIBUTING. Các phiếu test xuất sau chạy để trống nhãn, không dùng chỉnh ngưỡng.
