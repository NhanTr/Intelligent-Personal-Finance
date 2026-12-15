"""Read-only SePay v2 adapter. Provider data never determines local ownership."""

import threading
import time
import math
from datetime import datetime
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken


class BankingError(Exception):
    def __init__(self, status, code, message, retry_after=None):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
        self.retry_after = retry_after


class SecretStore:
    def __init__(self, key: str | None):
        self.key = key

    def _fernet(self):
        if not self.key:
            raise BankingError(503, "SEPAY_KEY_MISSING", "Máy chủ chưa cấu hình khóa bảo vệ kết nối ngân hàng.")
        try:
            return Fernet(self.key.encode("ascii"))
        except (ValueError, UnicodeError):
            raise BankingError(503, "SEPAY_KEY_INVALID", "Khóa bảo vệ kết nối không hợp lệ.") from None

    def encrypt(self, value):
        return self._fernet().encrypt(value.encode()).decode()

    def decrypt(self, value):
        try:
            return self._fernet().decrypt(value.encode()).decode()
        except (InvalidToken, AttributeError):
            raise BankingError(503, "SEPAY_KEY_INVALID", "Không mở được kết nối. Kiểm tra khóa bảo vệ trên máy chủ.") from None


class ReadLimiter:
    """One limiter across connections and HTTP/worker clients, at most 2 calls/s."""
    def __init__(self):
        self.lock = threading.Lock()
        self.next_call = 0.0
        self.blocked_until = 0.0

    def defer(self, seconds):
        with self.lock:
            self.blocked_until = max(self.blocked_until, time.monotonic() + seconds)

    def wait(self):
        with self.lock:
            now = time.monotonic()
            if now < self.blocked_until:
                raise BankingError(503, "SEPAY_RATE_LIMITED", "SePay đang giới hạn truy cập. Hệ thống sẽ thử lại.", math.ceil(self.blocked_until - now))
            if self.next_call > now:
                time.sleep(self.next_call - now)
            self.next_call = time.monotonic() + 0.5


def provider_uuid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise BankingError(502, "SEPAY_DATA_INVALID", "SePay trả mã giao dịch hoặc tài khoản không hợp lệ.") from None


class SePayClient:
    def __init__(self, environment="live", *, transport=None, limiter=None):
        if environment not in ("live", "sandbox"):
            raise ValueError("Invalid SePay environment")
        self.environment = environment
        self.base = "https://userapi.sepay.vn/v2" if environment == "live" else "https://userapi-sandbox.sepay.vn/v2"
        self.limiter = limiter or ReadLimiter()
        self.http = httpx.Client(timeout=httpx.Timeout(15, connect=5), transport=transport, follow_redirects=False)

    def close(self):
        self.http.close()

    def _get(self, path, token, params):
        self.limiter.wait()
        try:
            response = self.http.get(self.base + path, headers={"Authorization": f"Bearer {token}"}, params=params)
        except httpx.HTTPError:
            raise BankingError(502, "SEPAY_UNAVAILABLE", "Chưa kết nối được SePay; hệ thống sẽ thử đồng bộ lại.") from None
        if response.status_code in (401, 403):
            raise BankingError(409, "SEPAY_TOKEN_INVALID", "Token SePay không hợp lệ hoặc đã hết quyền. Vui lòng cập nhật token.")
        if response.status_code == 429:
            try:
                delay = max(1, min(3600, int(response.headers.get("Retry-After", "60"))))
            except ValueError:
                delay = 60
            if hasattr(self.limiter, "defer"):
                self.limiter.defer(delay)
            raise BankingError(503, "SEPAY_RATE_LIMITED", "SePay đang giới hạn truy cập. Hệ thống sẽ thử lại.", delay)
        if response.status_code != 200:
            raise BankingError(502, "SEPAY_UNAVAILABLE", "SePay chưa sẵn sàng; hệ thống sẽ thử lại.")
        try:
            data = response.json()
            if not isinstance(data, dict) or not isinstance(data["data"], list):
                raise ValueError()
            pagination = data["meta"]["pagination"]
            if not isinstance(pagination["has_more"], bool):
                raise ValueError()
            return data["data"], pagination["has_more"]
        except (ValueError, KeyError, TypeError):
            raise BankingError(502, "SEPAY_DATA_INVALID", "Dữ liệu phân trang SePay không hợp lệ.") from None

    def pages(self, path, token, **params):
        seen = set()
        for page in range(1, 10001):
            items, more = self._get(path, token, {**params, "page": page, "per_page": 100, "timestamp_format": "iso8601"})
            if more and not items:
                raise BankingError(502, "SEPAY_DATA_INVALID", "SePay trả trang rỗng chưa hoàn tất.")
            for item in items:
                if not isinstance(item, dict):
                    raise BankingError(502, "SEPAY_DATA_INVALID", "Dữ liệu SePay không hợp lệ.")
                identity = provider_uuid(item.get("id"))
                if identity in seen:
                    raise BankingError(502, "SEPAY_PAGES_CHANGED", "Danh sách SePay thay đổi trong lúc đọc; đang thử lại.")
                seen.add(identity)
                yield item
            if not more:
                return
        raise BankingError(502, "SEPAY_DATA_INVALID", "Vượt giới hạn trang đồng bộ; chưa đánh dấu hoàn tất.")

    def accounts(self, token):
        return list(self.pages("/bank-accounts", token))

    def transactions(self, token, account_id, start, end):
        # Filters use documented local SQL datetime, independently of ISO response format.
        from finance_ml.schema import VN_TZ
        start = datetime.fromisoformat(start).astimezone(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")
        end = datetime.fromisoformat(end).astimezone(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")
        return self.pages("/transactions", token, bank_account_id=account_id,
                          transaction_date_from=start, transaction_date_to=end,
                          transaction_date_sort="asc")
