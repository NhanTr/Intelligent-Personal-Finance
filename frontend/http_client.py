"""Session-scoped HTTP adapter for the integrated Streamlit application."""

from __future__ import annotations

import os
import csv
import io
import re
from urllib.parse import quote

import httpx
from pydantic import ValidationError

from finance_api.csv_import import CsvImportResult
from finance_api.models import CategoryList, ErrorResponse, LoginResult, Transaction, TransactionPage, User
from finance_api.reporting_models import BudgetResult, StatsResult
from frontend.ml_contract import MLContractError, parse_anomaly_batch, parse_feedback, parse_forecast


class HttpApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *, details=None, csv_result=None, retry_after=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details or []
        self.csv_result = csv_result
        self.retry_after = retry_after


class HttpApiClient:
    def __init__(self, base_url: str | None = None, *, session=None):
        self._session = session or httpx.Client(
            base_url=(base_url or os.getenv("FINANCE_API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/"),
            timeout=httpx.Timeout(15, connect=3), follow_redirects=False, trust_env=False,
        )
        self.token: str | None = None
        self.user: dict | None = None

    def clear_session(self) -> None:
        self.token = None
        self.user = None

    def close(self) -> None:
        self.clear_session()
        self._session.close()

    @staticmethod
    def _parse(response, model) -> dict:
        try:
            return model.model_validate_json(response.content).model_dump(mode="json")
        except (ValidationError, ValueError) as exc:
            raise HttpApiError(response.status_code, "INVALID_RESPONSE", "Dữ liệu API trả về không hợp lệ.") from exc

    def _request(self, method: str, path: str, **kwargs):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            response = self._session.request(method, path, headers=headers, **kwargs)
        except (httpx.HTTPError, OSError) as exc:
            raise HttpApiError(0, "CONNECTION_ERROR", "Không kết nối được API. Kiểm tra dịch vụ và thử lại; thao tác ghi có thể đã tới server.") from exc
        if response.status_code == 401:
            self.clear_session()
        if not 200 <= response.status_code < 300:
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if isinstance(payload, dict) and "accepted" in payload:
                csv_result = self._parse(response, CsvImportResult)
                raise HttpApiError(response.status_code, "CSV_REJECTED", "CSV bị từ chối toàn bộ.", csv_result=csv_result)
            error = self._parse(response, ErrorResponse)["error"]
            raise HttpApiError(response.status_code, error["code"], error["message"],
                               details=error["details"], retry_after=response.headers.get("Retry-After"))
        return response

    def _owned(self, result: dict) -> dict:
        if self.user is None or result.get("user_id") != self.user["user_id"]:
            raise HttpApiError(200, "INVALID_RESPONSE", "Dữ liệu API không khớp tài khoản đang đăng nhập.")
        return result

    def login(self, user_id: str, password: str) -> dict:
        self.clear_session()
        canonical = {"U001": "user_001", "U002": "user_002", "U003": "user_003"}.get(user_id, user_id)
        result = self._parse(self._request("POST", "/auth/login", json={"user_id": canonical, "password": password}), LoginResult)
        if result["user"]["user_id"] != canonical:
            raise HttpApiError(200, "INVALID_RESPONSE", "Tài khoản API trả về không khớp yêu cầu.")
        self.token, self.user = result["access_token"], result["user"]
        return self.user

    def me(self) -> dict:
        result = self._owned(self._parse(self._request("GET", "/auth/me"), User))
        self.user = result
        return result

    def logout(self) -> None:
        try:
            self._request("POST", "/auth/logout")
        finally:
            self.clear_session()

    def categories(self) -> list[dict]:
        return self._parse(self._request("GET", "/categories"), CategoryList)["items"]

    def transaction_page(self, filters: dict | None = None, *, offset: int = 0, limit: int = 50) -> dict:
        params = {**(filters or {}), "offset": offset, "limit": limit}
        result = self._parse(self._request("GET", "/transactions", params=params), TransactionPage)
        if result["offset"] != offset or result["limit"] != limit:
            raise HttpApiError(200, "INVALID_RESPONSE", "Phân trang API không khớp yêu cầu.")
        for item in result["items"]:
            self._owned(item)
        return result

    def transactions(self, filters: dict | None = None) -> list[dict]:
        items, offset = [], 0
        while True:
            page = self.transaction_page(filters, offset=offset, limit=100)
            items.extend(page["items"])
            offset += len(page["items"])
            if offset >= page["total"]:
                return items
            if not page["items"]:
                raise HttpApiError(200, "INVALID_RESPONSE", "Phân trang API không tiến triển; vui lòng tải lại.")

    def transaction(self, transaction_id: str) -> dict:
        return self._owned(self._parse(self._request("GET", f"/transactions/{quote(transaction_id, safe='')}"), Transaction))

    def create_transaction(self, payload: dict) -> dict:
        return self._owned(self._parse(self._request("POST", "/transactions", json=payload), Transaction))

    def patch_transaction(self, transaction_id: str, fields: dict) -> dict:
        return self._owned(self._parse(self._request("PATCH", f"/transactions/{quote(transaction_id, safe='')}", json=fields), Transaction))

    def delete_transaction(self, transaction_id: str) -> None:
        self._request("DELETE", f"/transactions/{quote(transaction_id, safe='')}")

    def import_csv(self, filename: str, content: bytes) -> dict:
        return self._parse(self._request("POST", "/transactions/import", files={"file": (filename, content, "text/csv")}), CsvImportResult)

    def stats(self, start_date: str | None = None, end_date: str | None = None) -> dict:
        params = {key: value for key, value in (("start_date", start_date), ("end_date", end_date)) if value}
        return self._owned(self._parse(self._request("GET", "/stats", params=params), StatsResult))

    def budget(self) -> dict:
        result = self._parse(self._request("GET", "/budget"), BudgetResult)
        if (result["status"] == "configured") != (result["budget"] is not None):
            raise HttpApiError(200, "INVALID_RESPONSE", "Trạng thái ngân sách API không hợp lệ.")
        if result["budget"]:
            self._owned(result["budget"])
        return result

    def save_budget(self, values: dict) -> dict:
        result = self._parse(self._request("PUT", "/budget", json=values), BudgetResult)
        if result["status"] != "configured" or result["budget"] is None:
            raise HttpApiError(200, "INVALID_RESPONSE", "API chưa xác nhận lưu ngân sách.")
        self._owned(result["budget"])
        return result

    def _ml(self, response, parser) -> dict:
        try:
            return parser(response.json(), expected_user_id=self.user["user_id"] if self.user else None)
        except (ValueError, MLContractError) as exc:
            raise HttpApiError(200, "INVALID_RESPONSE", "Dữ liệu ML API trả về không hợp lệ.") from exc

    def forecast(self, as_of_date: str | None = None) -> dict:
        params = {"as_of_date": as_of_date} if as_of_date else {}
        return self._owned(self._ml(self._request("GET", "/forecast", params=params), parse_forecast))

    def anomalies(self) -> dict:
        return self._owned(self._ml(self._request("GET", "/anomalies"), parse_anomaly_batch))

    def alert_detail(self, transaction_id: str) -> tuple[dict, str]:
        response = self._request("GET", "/anomalies", params={"transaction_id": transaction_id})
        batch = self._owned(self._ml(response, parse_anomaly_batch))
        if batch["status"] == "model_unavailable":
            raise HttpApiError(503, "MODEL_UNAVAILABLE", "Mô hình chưa sẵn sàng; chưa thể xác nhận cảnh báo.")
        fingerprint = response.headers.get("Transaction-Fingerprint", "")
        if (len(batch["items"]) != 1 or batch["items"][0]["transaction_id"] != transaction_id
                or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None):
            raise HttpApiError(200, "INVALID_RESPONSE", "Không lấy được snapshot cảnh báo hợp lệ.")
        return batch, fingerprint

    def save_feedback(self, transaction_id: str, confirmed: bool, model_version: str, fingerprint: str) -> dict:
        response = self._request("POST", f"/anomalies/{quote(transaction_id, safe='')}/feedback", json={
            "is_confirmed_anomaly": confirmed, "model_version": model_version, "transaction_fingerprint": fingerprint,
        })
        result = self._owned(self._ml(response, parse_feedback))
        if (result["transaction_id"] != transaction_id or result["model_version"] != model_version
                or result["is_confirmed_anomaly"] is not confirmed):
            raise HttpApiError(200, "INVALID_RESPONSE", "Phản hồi API không khớp lựa chọn vừa gửi.")
        return result

    def feedback_records(self, content: bytes) -> list[dict]:
        fields = ["transaction_id", "user_id", "is_confirmed_anomaly", "model_version", "created_at"]
        try:
            reader = csv.DictReader(io.StringIO(content.decode("utf-8")), strict=True)
            if reader.fieldnames != fields:
                raise ValueError("CSV header")
            records = []
            for row in reader:
                if set(row) != set(fields) or any(value is None for value in row.values()) or row["is_confirmed_anomaly"] not in ("true", "false"):
                    raise ValueError("CSV row")
                row["is_confirmed_anomaly"] = row["is_confirmed_anomaly"] == "true"
                records.append(self._owned(parse_feedback(row, self.user["user_id"] if self.user else None)))
            return records
        except (ValueError, UnicodeError, csv.Error, MLContractError) as exc:
            raise HttpApiError(200, "INVALID_RESPONSE", "CSV feedback API không hợp lệ.") from exc

    def feedback_export(self) -> bytes:
        response = self._request("GET", "/feedback/export")
        self.feedback_records(response.content)
        return response.content
