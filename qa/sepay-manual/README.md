# Kịch bản test thủ công — tiền mặt và SePay

| Thuộc tính | Giá trị |
|---|---|
| Trạng thái tài liệu | Sẵn sàng sử dụng; chưa phải biên bản test đã chạy |
| Chủ trì nghiệm thu | Chủ dự án và người kiểm thử thủ công |
| Phạm vi | Flutter Web, FastAPI 0.3.0, tiền mặt, SePay, số dư, chuyển nội bộ và F1–F5 |
| Phiên bản ứng dụng đối chiếu | `fix/khoa-k4-flutter-input-focus-20261212-211632` |
| Commit ứng dụng | `37bb8ab4b942acfb12c9266439dea96591f12ec3` |
| Ngày rà soát tài liệu | 12/12/2026, Asia/Saigon |
| Tính chất | Kịch bản chuẩn cho phiên bản trên; kết quả thực tế ghi riêng theo từng lượt |

Tài liệu dành cho anh/chị kiểm thử bằng thao tác trên Chrome. Đây là kịch bản test **phiên bản SePay hiện tại**, tách khỏi [hồ sơ hồi quy lịch sử #28](../issue-28/README.md). Hướng dẫn vận hành và ý nghĩa dữ liệu nằm tại [SePay](../../docs/SEPAY.md); giao diện chính là [Flutter](../../mobile/README.md).

Mọi ca bắt đầu ở trạng thái **Chưa chạy**. Kết quả kiểm thử tự động hoặc ảnh SePay giả lập trong repo không thay thế bằng chứng test thủ công hay nghiệm thu MB thật. [Bảng kết quả mẫu](ket-qua-mau.csv) có đủ TC01–TC42, là biểu mẫu ghi nhận, không phải tính năng nhập giao dịch CSV.

## 1. Chuẩn bị và thứ tự thực hiện

### Môi trường

- Windows/PowerShell, Python 3.12, uv, Flutter 3.50.2 và Chrome. Chạy các lệnh ở gốc repo.
- Dùng database test mới; tạo hai tài khoản cá nhân `qa_a`, `qa_b`. Không dùng database cá nhân đang vận hành để thử sửa/xóa dữ liệu.
- Test SePay thật cần API token của anh, MB đã kết nối SePay, `cloudflared` và mạng hoạt động. Anh tự thực hiện giao dịch bằng ứng dụng ngân hàng; Sổ Mây chỉ đọc dữ liệu.
- TC25–TC27 cần hai tài khoản **cùng chủ** đều có giao dịch qua SePay. Thiếu tài khoản thứ hai thì ghi **Chưa chạy — thiếu tài khoản thứ hai**; không tính thành Đạt.
- Nhập token trong ứng dụng. Ảnh/log bàn giao phải che token, khóa webhook và thông tin tài khoản. Dữ liệu kết quả thực tế giữ riêng, không commit thông tin ngân hàng vào repo.

Ghi branch và commit thực tế vào bản kết quả của từng lượt trước khi bắt đầu:

```powershell
git branch --show-current
git rev-parse HEAD
```

Nhánh tài liệu có thể khác nhánh ứng dụng ghi ở đầu trang; nếu chỉ có thay đổi tài liệu thì hành vi vẫn đối chiếu commit `37bb8ab`. Nếu code đã đổi, rà lại kỳ vọng trước khi sử dụng.

### Database cá nhân và khóa mã hóa

```powershell
uv sync --python 3.12 --frozen

$qaDb = Join-Path $PWD '.cache/manual-20261212/personal.sqlite3'
uv run --no-sync python -m finance_api --db-path $qaDb init-db
uv run --no-sync python -m finance_api --db-path $qaDb create-user qa_a
uv run --no-sync python -m finance_api --db-path $qaDb create-user qa_b
```

Mỗi lệnh `create-user` hỏi mật khẩu hai lần, nhập ẩn, dài 12–256 ký tự. Chỉ tạo mỗi tài khoản một lần. Nếu chạy một lượt mới từ đầu, đổi tên thư mục database; không xóa hoặc ghi đè lượt cũ.

Tạo khóa test một lần, giữ lại khi khởi động lại:

```powershell
uv run --no-sync python -c "from pathlib import Path; from cryptography.fernet import Fernet; p=Path('.env.qa-sepay.secret'); p.exists() or p.write_bytes(Fernet.generate_key())"
$env:FINANCE_SEPAY_KEY = (Get-Content -LiteralPath '.env.qa-sepay.secret' -Raw).Trim()
$env:FINANCE_SEPAY_ENV = 'live'
```

Chỉ đặt `sandbox` khi dùng tài khoản/token sandbox và **database khác**. Không dùng token live để thử endpoint sandbox. Nếu thiếu/sai khóa mã hóa, kết nối phải báo lỗi; không tự ghi đè khóa để tiếp tục.

### Build và mở ứng dụng

Nếu `flutter` chưa có trên PATH nhưng đã có SDK tại `.cache/flutter` của workspace này, có thể thêm tạm cho cửa sổ PowerShell:

```powershell
$env:Path = "$(Join-Path $PWD '.cache/flutter/bin');$env:Path"
```

Build một lần, chạy server tại cổng 8000:

```powershell
Push-Location mobile
flutter pub get --enforce-lockfile
flutter build web --no-pub --no-web-resources-cdn
Pop-Location

uv run --no-sync python -m finance_api --db-path $qaDb serve --web-dir mobile/build/web
```

Mở `http://127.0.0.1:8000`, bật **Tài khoản cá nhân**. Khi dừng server dùng Ctrl+C, sau đó chạy lại cùng DB và khóa; không seed-demo vào DB này. Mỗi cửa sổ PowerShell có biến riêng, cần thiết lập lại `$qaDb` và khóa khi mở cửa sổ mới.

### Dữ liệu và thời gian

- `D` là ngày test theo Việt Nam; `T0` là `D` lúc `08:00:00+07:00`. Nếu chưa đến 09:30 ngày test, chọn `D` là ngày hôm trước để toàn bộ dữ liệu mẫu nằm trong quá khứ.
- Dùng cùng `D` cho TC04–TC12: thu lúc 09:00, chi thứ nhất lúc 09:10, chi thứ hai lúc 09:20. Thay ký hiệu `D` bằng ngày thực, ví dụ `2026-12-12T09:00:00+07:00`; không nhập chữ `D` vào form.
- Số tiền nhập chỉ có chữ số, ví dụ `1000000`, không nhập `1.000.000` hoặc ký hiệu tiền.
- Tiền mặt test: số dư đầu kỳ **1.000.000 ₫**, thu **2.000.000 ₫**, chi **50.000 ₫** và **150.000 ₫**.
- Ngân hàng thật: ghi số dư `B0` và thời điểm `TB` thực tế trước test. Không dùng số dư giả. Tạm tránh các giao dịch ngoài kịch bản; nếu có, bổ sung vào phép đối chiếu và ghi rõ phí.
- UI làm mới khoảng 15 giây khi đang hoạt động; worker đồng bộ định kỳ khoảng 60 giây. Chờ **SePay có giao dịch trước**, sau đó quan sát Sổ Mây tối đa 120 giây. Nếu chưa có, bấm **Đồng bộ ngay**, ghi thời gian/trạng thái ở cả hai hệ thống và đánh dấu chưa đạt hoặc chưa đủ bằng chứng, không tự coi là đã nhận.

### Thứ tự

Chạy TC01–TC12 trên `qa_a`, sau đó ca biên tiền mặt trên `qa_b`. Quay về `qa_a` để chạy TC13–TC28. Các khoản thử quy tắc sau TC21 làm thay đổi số dư, vì vậy chụp mốc đối chiếu ngay sau TC19 trước khi chạy tiếp. Chạy nhóm gián đoạn TC29–TC34 cuối phần ngân hàng và khôi phục kết nối sau mỗi ca. Chạy cách ly/CSV/ML/tiết kiệm/giao diện TC35–TC42 sau đó; TC38–TC39 dùng database demo riêng.

## 2. Đăng nhập, tiền mặt và thống kê

Các kỳ vọng số học TC04–TC12 áp dụng khi `qa_a` chỉ có đúng dữ liệu mẫu ở trên. Mở **Tổng quan**, chọn kỳ ngày `D` để đối chiếu thu/chi; **tiền đang theo dõi** không phụ thuộc bộ lọc thống kê.

| ID | Thao tác và dữ liệu | Kết quả mong đợi |
|---|---|---|
| **TC01** | Bật Tài khoản cá nhân; nhập `qa_a`, thử sai mật khẩu rồi dùng mật khẩu đúng, bấm **Vào không gian tài chính**. | Sai mật khẩu có thông báo; đăng nhập đúng mở không gian cá nhân, hiển thị `qa_a`. |
| **TC02** | Khi chưa tạo gì, mở **Thu chi**, **Tổng quan**, **Ví & NH**. | Giao dịch trống, tiền mặt/tổng tiền chưa xác định. Không có dữ liệu demo. |
| **TC03** | Trong Ví & NH, chọn **Tạo ví tiền mặt**. | Có đúng một ví tiền mặt; chưa có số dư đầu kỳ. |
| **TC04** | Chọn **Xác nhận số dư**, nhập `1000000`, mốc `T0`, lý do `QA số dư đầu kỳ`; xác nhận. Mở **Lịch sử xác nhận**. | Tiền mặt **1.000.000 ₫**, có mốc và lý do trong lịch sử. Không sinh giao dịch Thu 1 triệu; thu/chi vẫn 0. |
| **TC05** | Thu chi → **Thêm giao dịch**: Thu, `2000000`, Lương, ghi chú `QA-THU-01`, thời điểm `D` 09:00, **Lưu**. | Một giao dịch nguồn Tiền mặt; ví **3.000.000 ₫**. |
| **TC06** | Thêm Chi `50000`, Ăn uống, `QA-CHI-01`, `D` 09:10; thêm Chi `150000`, Di chuyển, `QA-CHI-02`, `D` 09:20. | Ví **2.800.000 ₫**. Thống kê ngày D: thu **2.000.000**, chi **200.000**, chênh **1.800.000 ₫**. |
| **TC07** | Menu giao dịch `QA-CHI-01` → **Sửa**; đổi `50000` thành `60000`, lưu. | Ví **2.790.000 ₫**; chi **210.000 ₫**. Cập nhật dòng cũ, không sinh dòng mới. |
| **TC08** | Sửa ghi chú thành `QA-CHI-01 đã sửa`, lưu. | Ghi chú đổi; ví vẫn **2.790.000 ₫**, thu/chi không đổi. |
| **TC09** | Menu `QA-CHI-02` → **Xóa**; kiểm tra hộp thoại rồi xác nhận Xóa. | Chỉ dòng này mất; ví **2.940.000 ₫**. Thu **2.000.000**, chi **60.000**, chênh **1.940.000 ₫**. |
| **TC10** | Lọc loại Chi, danh mục Ăn uống, ngày D; cuối cùng **Bỏ lọc**. | Bộ lọc tìm khoản chi 60.000; bỏ lọc thấy hai giao dịch còn lại. Số dư ví không đổi theo bộ lọc. |
| **TC11** | Mở form tạo mới; thử lần lượt tiền rỗng, `0`, `-1000`, `1.5`; thử thời điểm chỉ có ngày hoặc thiếu timezone. Điền các trường khác hợp lệ rồi Lưu; cuối cùng Hủy. | Từng đầu vào sai bị từ chối; không tăng số giao dịch, không đổi số dư. Timestamp hợp lệ có giờ và múi giờ, tối đa 6 số lẻ. |
| **TC12** | Tải lại trang, đăng nhập lại nếu được yêu cầu. Dừng/chạy backend cùng DB, đăng nhập và kiểm tra tiếp. | Hai giao dịch và số dư **2.940.000 ₫** còn nguyên. Không kỳ vọng phiên đăng nhập tự tồn tại sau tải lại trình duyệt. |

### Kiểm tra thêm mốc đầu kỳ trên `qa_b`

Ghi các kết quả này vào ghi chú TC04/TC11 của bảng kết quả; không thêm vào ví `qa_a`.

1. Đổi tài khoản sang `qa_b`, tạo ví, xác nhận `100000` tại `T0`.
2. Thêm một khoản Chi `1000` **đúng T0**. Số dư vẫn **100.000 ₫**, vì mốc đầu kỳ bao gồm mọi giao dịch đến hết T0; thống kê ngày D vẫn có chi 1.000.
3. Sửa thời điểm khoản chi thành T0 + 1 phút: số dư **99.000 ₫**.
4. Thử xác nhận ở tương lai, trước T0 hoặc tiền âm: bị từ chối, không thêm checkpoint. Nhập số dư `0` tại một mốc sau giao dịch nhưng không ở tương lai: hợp lệ, không tạo khoản Chi điều chỉnh.
5. Ghi trạng thái cuối của `qa_b` để dùng TC35; `qa_b` lúc này có dữ liệu riêng, không còn là tài khoản trống. Quay về `qa_a`.

## 3. SePay, số dư ngân hàng và chuyển nội bộ

### Chuẩn bị webhook cho TC17

Trong cửa sổ PowerShell thứ hai tại gốc repo:

```powershell
$qaDb = Join-Path $PWD '.cache/manual-20261212/personal.sqlite3'
$env:FINANCE_SEPAY_KEY = (Get-Content -LiteralPath '.env.qa-sepay.secret' -Raw).Trim()
$env:FINANCE_SEPAY_ENV = 'live'
uv run --no-sync python -m finance_api --db-path $qaDb serve-webhooks --port 8001
```

Trong cửa sổ thứ ba:

```powershell
cloudflared tunnel --url http://127.0.0.1:8001
```

Nhập origin HTTPS được cấp vào ô **Địa chỉ HTTPS tunnel** trong Ví & NH, bấm **Cập nhật địa chỉ webhook**. Sao chép URL callback và khóa webhook ứng dụng đã tạo sang SePay. Cấu hình JSON, HMAC-SHA256, đúng tài khoản đã chọn, cả tiền vào/ra, bật gửi lại khi lỗi, không lọc prefix/mã/nội dung. Chi tiết tại [hướng dẫn cấu hình](../../docs/SEPAY.md#kết-nối-sepay-và-tunnel).

Tunnel chỉ trỏ cổng webhook 8001. Mở `<origin-tunnel>/docs` và `<origin-tunnel>/auth/login` phải không có trang quản lý/API tài khoản. Khi tunnel đổi URL, cập nhật cả ứng dụng lẫn SePay.

| ID | Thao tác và dữ liệu | Kết quả mong đợi |
|---|---|---|
| **TC13** | Ví & NH → Kết nối SePay, nhập một token sai, bấm **Kiểm tra và lưu kết nối**. | Báo lỗi; không có kết nối hoạt động; tiền mặt/giao dịch đã có không mất. |
| **TC14** | Nhập token đúng trong ứng dụng và lưu. Ghi thời gian lưu; tải lại và đăng nhập nếu cần. | Có danh sách tài khoản thuộc kết nối. Ô token được xóa sau lưu, không hiển thị lại token đã lưu. Sao chép khóa webhook được hiển thị lúc tạo; nếu bỏ lỡ, tạo khóa mới ở TC17. |
| **TC15** | Chọn MB → **Theo dõi tài khoản đã chọn**. Mở danh sách ví trước khi nhập số dư. | Có ví đúng tài khoản MB; số dư chưa xác định. Tổng tiền báo chưa đầy đủ; không tự coi ngân hàng là 0. |
| **TC16** | Ghi số dư MB thực tế `B0` tại thời điểm `TB`, đảm bảo đã bao gồm mọi biến động đến TB; xác nhận đúng mốc trên ví MB, bấm **Đồng bộ ngay**, chờ hoàn tất. | MB bằng **B0** nếu chưa có biến động sau TB; tiền mặt **2.940.000**; tổng **B0 + 2.940.000 ₫**. Nhãn Số dư tính toán; không sinh Thu B0. |
| **TC17** | Thiết lập webhook như trên; gửi sự kiện đúng tài khoản từ SePay. Nếu nút test dùng số tài khoản mẫu khác, dùng một sự kiện hợp lệ thuộc tài khoản đã chọn hoặc kết hợp giao dịch TC18; ghi rõ cách thử. | Có thời điểm xác minh webhook và thời điểm đồng bộ riêng. Chỉ lưu token thành công chưa đủ để kết luận webhook đã nhận. |
| **TC18** | Anh thực hiện giao dịch thử **20.000 ₫ vào MB** sau TB từ bên ngoài phạm vi tài khoản cùng chủ đang test. Chờ SePay rồi Sổ Mây, đối chiếu ID, số tiền, thời điểm và nội dung. | Đúng một dòng Thu nguồn SePay, đúng ví. MB tăng **20.000**, tiền mặt không đổi. Ghi thời gian xuất hiện ở hai hệ thống. |
| **TC19** | Anh thực hiện giao dịch thử **10.000 ₫ ra MB**, nội dung `QA CAFE`, đến bên ngoài phạm vi tài khoản cùng chủ đang test. Đối chiếu như TC18. | Đúng một dòng Chi nguồn SePay; mặc định Ăn uống nếu nội dung SePay có CAFE và chưa có quy tắc riêng xung đột. MB giảm **10.000**, tiền mặt không đổi. |
| **TC20** | Mở sửa giao dịch SePay; thử sửa tiền, thời điểm, đổi Thu thành Chi hoặc ngược lại; kiểm tra menu. | Tiền/thời điểm khóa; không đổi ngược chiều; không có Xóa. Chuyển nội bộ vẫn là lựa chọn phân loại hợp lệ. |
| **TC21** | Đổi `QA CAFE` sang Mua sắm và ghi chú `QA ngân hàng đã sửa`; lưu, đồng bộ lại rồi tải lại/đăng nhập. | Danh mục và ghi chú giữ nguyên. Số dư và tổng chi không đổi; thống kê chuyển chi từ Ăn uống sang Mua sắm. |
| **TC22** | Thêm quy tắc: từ khóa `QA SIEUTHI`, Mua sắm, Tiền ra. Phát sinh khoản ra thử `1000` có nội dung này. | Giao dịch nhận mới phân loại Mua sắm. Quy tắc không tự sửa giao dịch cũ và không được tạo ngầm chỉ vì sửa một danh mục. |
| **TC23** | Phát sinh khoản thử `1000` có nội dung không khớp, ví dụ `QA ZZXQ 01`. Để thử mâu thuẫn, thêm hai quy tắc **khác từ khóa**: `QA XUNG` → Ăn uống, `XUNG DOT` → Mua sắm, cùng Tiền ra; phát sinh khoản thử `1000` với nội dung `QA XUNG DOT`. Sau đó sửa danh mục thủ công. | Không khớp hoặc khớp nhiều danh mục: Khác / Cần xem lại. Sửa tay bỏ nhãn cần xem lại. Không thử tạo hai quy tắc có cùng từ khóa/chiều vì API chặn trùng. |
| **TC24** | Ghi số lượng và ID giao dịch; bấm Đồng bộ ngay nhiều lần, tải lại, khởi động backend lại. Nếu SePay hỗ trợ gửi lại, gửi lại đúng sự kiện cũ. | Không thêm dòng hoặc cộng/trừ lại số dư cho cùng giao dịch; không hợp nhất hai giao dịch thật khác ID chỉ vì cùng số tiền. |

Chụp mốc ngay sau TC19, **trước TC22–TC23**. Nếu không có phí hoặc biến động khác, MB = **B0 + 10.000 ₫**, tổng = **B0 + 2.950.000 ₫**. Các khoản thử tiếp theo cần ghi riêng và cộng/trừ vào đối chiếu. Nếu dùng tài khoản khác cũng thuộc anh để tạo TC18–TC19, phân loại nội bộ thay vì nghiệm thu là thu nhập/chi tiêu thực.

### Chuyển giữa tài khoản cùng chủ

Kết nối tài khoản thứ hai và xác nhận số dư trước các ca dưới. Ghi số dư từng ví, tổng tiền và thu/chi ngay trước khi chuyển. Gợi ý yêu cầu hai chiều khác ví, cùng số tiền, thời gian cách nhau không quá 24 giờ; chỉ xác nhận sau khi kiểm tra đúng hai giao dịch của mình.

| ID | Thao tác và dữ liệu | Kết quả mong đợi |
|---|---|---|
| **TC25** | Anh chuyển **5.000 ₫ từ MB sang tài khoản thứ hai** bằng app ngân hàng. Chờ cả hai giao dịch xuất hiện trên SePay và Sổ Mây. | Có hai dòng gốc: MB −5.000, ví kia +5.000. Tổng tiền không đổi nếu không phí; tiền mặt không đổi. Trước khi xác nhận, báo cáo thu/chi có thể còn tính hai dòng theo phân loại ban đầu. |
| **TC26** | Ví & NH → Chuyển giữa tài khoản của bạn → kiểm tra đúng cặp, bấm **Xác nhận**; đối chiếu Thu chi và Tổng quan. | Hai dòng thành Chuyển nội bộ, loại khỏi thu nhập/chi tiêu. Không có dòng ngân hàng thứ ba. Thao tác ghép không làm đổi số dư ví/tổng tiền; mỗi giao dịch chỉ thuộc một cặp. |
| **TC27** | Menu trên một dòng đã ghép → **Hủy liên kết chuyển nội bộ**. Kiểm tra cả hai; cuối ca ghép lại. | Hai dòng về Khác / Cần xem lại; lịch sử và số dư giữ nguyên. Ghép lại đúng cặp khôi phục phân loại nội bộ. |
| **TC28** | Dùng một giao dịch cùng chủ chỉ có một phía được theo dõi, chưa ghép; sửa Loại giao dịch thành Chuyển nội bộ và danh mục tương ứng, lưu. | Loại khỏi thu/chi; giữ nguyên chiều ngân hàng và số dư. Không tự tạo ví hoặc dòng ngân hàng đối ứng; tổng tiền **đang theo dõi** có thể đổi vì phía kia chưa được theo dõi. |

Nếu có phí `F`, tổng tiền giảm đúng `F`. Phí tách riêng là khoản chi. Hai dòng không bằng tiền hoặc khoản gộp phí không được tự ghép thành cặp 5.000; ghi dữ liệu thực tế và phân loại thủ công theo [quy tắc vận hành](../../docs/SEPAY.md#số-dư-giao-dịch-và-chuyển-nội-bộ).

## 4. Gián đoạn, dữ liệu và hồi quy F1–F5

Khôi phục mạng, server, tunnel và cấu hình webhook sau từng ca lỗi; ghi số dư/ID trước và sau. Nếu đã thay token hoặc khóa, cập nhật SePay trước ca tiếp theo.

| ID | Thao tác và dữ liệu | Kết quả mong đợi |
|---|---|---|
| **TC29** | Tắt riêng tunnel, giữ backend chạy; phát sinh một giao dịch có nội dung nhận diện riêng, đợi SePay ghi nhận và worker đồng bộ. Sau đó bật tunnel lại, cập nhật URL nếu đổi. | Giao dịch vẫn có thể về qua API định kỳ. Tắt tunnel không đồng nghĩa ngừng lấy giao dịch; không nhân đôi khi webhook được gửi bù. |
| **TC30** | Dừng backend và gateway, giữ nguyên DB/khóa. Phát sinh giao dịch rồi chờ SePay có; chạy lại cả hai, cập nhật tunnel nếu cần. | Lấy bù đúng một lần; dữ liệu cũ, phân loại sửa tay và số dư vẫn còn. |
| **TC31** | Ngắt mạng **máy chạy backend** trên 120 giây trong khi vẫn xem localhost; quan sát số dư/lỗi rồi nối lại mạng, đồng bộ và chờ hoàn tất. | Không thay số dư đã biết thành 0; báo đang chờ cập nhật/lỗi. Có thể vẫn hiển thị giá trị cũ kèm cảnh báo. Khôi phục mạng lấy tiếp dữ liệu. |
| **TC32** | Ghi thời điểm xác minh; chọn **Tạo khóa webhook mới**. Gửi sự kiện với cấu hình SePay còn khóa cũ, quan sát log giao webhook; cập nhật khóa mới và thử lại. | Đặt lại xác minh; chữ ký khóa cũ bị từ chối (401), khóa mới được nhận (200). Không kết luận webhook thành công chỉ từ giao dịch xuất hiện, vì API vẫn đồng bộ độc lập. Không phát tán khóa trong bằng chứng. |
| **TC33** | Ghi số giao dịch và ví; chọn Ngắt kết nối, xác nhận; kiểm tra lịch sử. Kết nối lại đúng token; cập nhật khóa webhook mới nếu được tạo và gửi thử. | Lịch sử không mất, ví ngân hàng chưa cập nhật khi ngắt. Kết nối lại giữ ví/ánh xạ, không nhân đôi giao dịch; cần xác minh lại webhook khi đổi khóa. |
| **TC34** | Ghi thống kê; xác nhận lại số dư một ví ở thời điểm hiện tại với lý do `QA đối soát`, mở Lịch sử xác nhận. | Có checkpoint mới; dùng mốc mới để tính số dư. Không tạo khoản thu/chi giả hoặc làm đổi báo cáo thu/chi chỉ vì xác nhận số dư. |
| **TC35** | Đổi `qa_a` → `qa_b`; kiểm tra Thu chi, Ví & NH, quy tắc, Tiết kiệm; quay lại qa_a. | Chỉ thấy dữ liệu của từng người; qa_b không thấy token, ngân hàng, quy tắc hay giả định của qa_a. Dữ liệu tiền mặt riêng của qa_b ở ca biên vẫn còn. |
| **TC36** | Kiểm tra Thu chi desktop/mobile, mở `/docs` hoặc `/openapi.json`. | Không có nút/uploader nhập CSV, không có `POST /transactions/import`. Sao chép CSV phản hồi ở Cảnh báo vẫn tồn tại; CSV seed/ML không phải luồng nhập giao dịch của người dùng. |
| **TC37** | Tài khoản cá nhân mới mở Dự báo; ở Ví & NH chọn **Xác nhận khoảng lịch sử đầy đủ**, xác nhận khoảng ngắn thực sự đã ghi đủ; quay lại Dự báo, tải lại/đăng nhập nếu cần. | Chưa đủ lịch sử, cần tối thiểu **28 ngày**; không tạo dự báo giả. Không xác nhận một khoảng dài chưa được ghi đầy đủ chỉ để mở dự báo. |
| **TC38** | Trên database demo riêng như hướng dẫn dưới, đăng nhập U001, mở Dự báo với model v1.0.0 hiện tại. | Mốc **21/08/2026**, khoảng **22–28/08/2026**, hiển thị **709.187 ₫**. Nếu model thiếu/hỏng phải ghi đúng trạng thái fallback, không tính là đạt kỳ vọng model này. |
| **TC39** | U001 → Cảnh báo → xem lý do → **Đúng · cần xem xét**; đổi màn hình, quay lại, đăng nhập lại rồi sao chép CSV phản hồi. | Có thông báo xác nhận, phản hồi lưu bền vững. CSV phản hồi chỉ thuộc người đăng nhập. Chọn Đúng là thao tác gán nhãn, không tạo hoặc sửa giao dịch tiền. |
| **TC40** | Trên qa_a: Tiết kiệm, nhập theo thứ tự **Mục tiêu 12000000; Đã tiết kiệm 2000000; Thu nhập mỗi tháng 8000000; Chi thiết yếu 4000000; Chi tùy chọn 3000000**, bấm **Lưu và so sánh kịch bản**. Đăng nhập lại, rồi so sánh với qa_b. | Kịch bản 0% / 10% / 20% giảm chi tùy chọn lần lượt **10 / 8 / 7 tháng**. Giả định được lưu cho qa_a, không lộ sang qa_b; không tự lấy tổng số dư ngân hàng thay các giả định. |
| **TC41** | Thử đã tiết kiệm ≥ mục tiêu; tiếp theo dùng mục tiêu `1000000`, đã tiết kiệm `0`, thu nhập `3000000`, thiết yếu `4000000`, tùy chọn `0`, lưu từng bộ. Cuối ca khôi phục bộ TC40. | Đã đủ mục tiêu: **0 tháng**. Bộ thu nhập 3 triệu/thiết yếu 4 triệu: cả ba kịch bản chưa thể đạt; không chia 0 hoặc có số tháng âm. |
| **TC42** | Chrome DevTools → 390 × 844, đi qua cả sáu mục; mở form tiền mặt, form sửa ngân hàng, Ví & NH, thử lưu/hủy. Kiểm tra lại desktop rộng 1360px. | Không tràn ngang, nội dung/nút đọc được, không mất chữ đang nhập. Giao diện mobile có thể cuộn dọc; khóa dữ liệu ngân hàng và kết quả số học giống desktop. |

### Database demo cho TC38–TC39

Chạy ở cửa sổ khác, tại gốc repo; dùng tên mới nếu đã có một lượt demo. Không kết nối ngân hàng thật vào DB này.

```powershell
$qaDemoDb = Join-Path $PWD '.cache/manual-20261212/demo.sqlite3'
uv run --no-sync python -m finance_api --db-path $qaDemoDb init-db
uv run --no-sync python -m finance_api --db-path $qaDemoDb seed-demo --manifest data/demo/k1_demo_manifest.json
uv run --no-sync python -m finance_api --db-path $qaDemoDb serve --port 8002 --web-dir mobile/build/web
```

Mở `http://127.0.0.1:8002`, tắt Tài khoản cá nhân, chọn **U001**, mật khẩu `demo`. Không bật bản offline `SOMAY_OFFLINE_DEMO`; số **845.000 ₫** là fixture giao diện offline, không phải kỳ vọng backend/model tại TC38. U003 của backend có 414 giao dịch seed, không dùng làm tài khoản trống.

## 5. Ghi kết quả, bằng chứng và điều kiện đạt

Sao chép [ket-qua-mau.csv](ket-qua-mau.csv) sang thư mục riêng hoặc `.cache/` trước khi điền. Bản mẫu trong Git phải giữ đủ 42 ca ở Chưa chạy. Có thể mở bằng Excel với mã hóa UTF-8; đây chỉ là bảng kết quả QA.

Mỗi dòng gồm mã ca, tên ca, branch/SHA, môi trường, thời gian UTC+7, người test, thực tế, trạng thái, bằng chứng, mã lỗi và ghi chú. Trạng thái dùng **Đạt / Không đạt / Chưa chạy**. Thiếu token, giao dịch live, mạng hoặc tài khoản thứ hai: ghi lý do Chưa chạy, không suy ra Đạt từ kiểm thử tự động. Các bước nhỏ trong một ca phải được kiểm đủ; nếu chỉ chạy một phần, giữ Chưa chạy và nêu phần còn thiếu.

Với lỗi, ghi thứ tự thao tác tái hiện, kỳ vọng, thực tế, ID giao dịch, số dư trước/sau, mốc số dư và lần đồng bộ. Đối chiếu ngân hàng/SePay/Sổ Mây cùng mốc thời gian; che dữ liệu nhạy cảm. Trong báo cáo đếm riêng tổng Đạt, Không đạt và Chưa chạy, không loại ca chưa chạy để làm tăng tỷ lệ đạt.

Điều kiện nghiệm thu:

- Không mất, trùng hoặc lộ chéo giao dịch; lưu lại và khởi động lại giữ dữ liệu.
- Thu/chi và số dư khớp; số dư đầu kỳ/điều chỉnh không trở thành thu nhập hoặc chi tiêu.
- Giao dịch ngân hàng giữ số tiền, thời điểm, chiều; phân loại sửa tay không bị đồng bộ ghi đè.
- Chuyển nội bộ không làm tăng thu nhập/chi tiêu; không sinh dòng ngân hàng hoặc tiền mặt đối ứng ngoài ý muốn.
- Sau gián đoạn lấy bù đúng; số dư cũ hoặc thiếu có trạng thái rõ, không mặc định bằng 0.
- Chỉ báo nghiệm thu MB live hoặc chuyển giữa hai ngân hàng khi ca tương ứng đã chạy với bằng chứng. Lỗi mất dữ liệu, sai tiền, truy cập chéo hoặc chặn luồng chính phải được xử lý trước khi chốt.

Kịch bản này không chạy migration trên dữ liệu đang vận hành, không kiểm tải lớn, không tự huấn luyện ML và không thay thế toàn bộ test bảo mật/API. Các hợp đồng kỹ thuật tham chiếu tại [OpenAPI](../../contracts/openapi.yaml); dữ liệu và công thức thực tế của phiên bản là căn cứ khi báo lỗi.
