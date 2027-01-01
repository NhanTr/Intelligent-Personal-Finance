"""Messages for a phone while the app is closed. Nothing is sent unless it is configured.

Alerts inside the open app do not use this: the app reads them from the API. The text never holds an
amount, a bank or an account, because a lock screen can be read by anyone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import time
from typing import Protocol

import httpx

from .policy import RiskLevel

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RiskNotice:
    user_id: str
    alert_id: str
    level: RiskLevel

    @property
    def title(self) -> str:
        return "Cần kiểm tra ngay một giao dịch" if self.level == "CRITICAL" else "Có giao dịch cần bạn xác nhận"

    body = "Mở Sổ Mây để xem chi tiết."


class NotificationProvider(Protocol):
    def send(self, notice: RiskNotice) -> None: ...


class NoNotifications:
    def send(self, notice: RiskNotice) -> None:
        return None


@dataclass
class RecordingProvider:
    """For tests: remembers what would have been sent."""

    sent: list[RiskNotice] = field(default_factory=list)

    def send(self, notice: RiskNotice) -> None:
        self.sent.append(notice)


class FcmProvider:
    """Firebase Cloud Messaging, HTTP v1. Off by default and never tried against the real service."""

    TOKEN_URL = "https://oauth2.googleapis.com/token"
    SCOPE = "https://www.googleapis.com/auth/firebase.messaging"

    def __init__(self, account: dict, devices: dict[str, list[str]], client: httpx.Client | None = None):
        self.account, self.devices = account, devices
        self.client = client or httpx.Client(timeout=10)
        self._token, self._expires = "", 0.0

    def _access_token(self) -> str:
        if time.time() < self._expires - 60:
            return self._token
        from authlib.jose import jwt
        now = int(time.time())
        claim = {"iss": self.account["client_email"], "scope": self.SCOPE, "aud": self.TOKEN_URL, "iat": now, "exp": now + 3600}
        assertion = jwt.encode({"alg": "RS256"}, claim, self.account["private_key"]).decode()
        reply = self.client.post(self.TOKEN_URL, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
        reply.raise_for_status()
        self._token, self._expires = reply.json()["access_token"], now + reply.json()["expires_in"]
        return self._token

    def send(self, notice: RiskNotice) -> None:
        for device in self.devices.get(notice.user_id, []):
            self.client.post(
                f"https://fcm.googleapis.com/v1/projects/{self.account['project_id']}/messages:send",
                headers={"Authorization": "Bearer " + self._access_token()},
                json={"message": {"token": device, "notification": {"title": notice.title, "body": notice.body},
                                  "data": {"alert_id": notice.alert_id}, "android": {"priority": "high"}}}).raise_for_status()


def provider_from_env() -> NotificationProvider:
    if os.environ.get("FINANCE_FCM_ENABLED", "0") != "1":
        return NoNotifications()
    account = json.loads(Path(os.environ["FINANCE_FCM_CREDENTIALS"]).read_text(encoding="utf-8"))
    devices = json.loads(Path(os.environ["FINANCE_FCM_DEVICES"]).read_text(encoding="utf-8"))
    return FcmProvider(account, devices)


def deliver(provider: NotificationProvider, notices: list[RiskNotice]) -> None:
    for notice in notices:
        try:
            provider.send(notice)
        except Exception as exc:
            # The alert is already stored and shown in the app; a failed push must not undo that.
            logger.warning("Risk notification failed: %s", type(exc).__name__)
