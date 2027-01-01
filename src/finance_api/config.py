"""Explicit local configuration, shared by the CLI and server."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    model_pointer: Path = Path("artifacts/models/active.json")
    sepay_key: str | None = None
    sepay_environment: str = "live"
    sepay_public_url: str | None = None

    app_origin: str = "http://localhost:8507"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    risk_alerts: bool = True
    risk_policy: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(Path(os.environ.get("FINANCE_DB_PATH", "data/runtime/finance.sqlite3")),
                   Path(os.environ.get("FINANCE_MODEL_POINTER", "artifacts/models/active.json")),
                   os.environ.get("FINANCE_SEPAY_KEY"), os.environ.get("FINANCE_SEPAY_ENV", "live"),
                   os.environ.get("FINANCE_SEPAY_PUBLIC_URL"),
                   os.environ.get("FINANCE_APP_ORIGIN", "http://localhost:8507").rstrip("/"),
                   os.environ.get("FINANCE_GOOGLE_CLIENT_ID"),
                   os.environ.get("FINANCE_GOOGLE_CLIENT_SECRET"),
                   os.environ.get("FINANCE_RISK_ALERTS_ENABLED", "1") != "0",
                   os.environ.get("FINANCE_RISK_POLICY"))
