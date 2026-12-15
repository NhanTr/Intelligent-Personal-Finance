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

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(Path(os.environ.get("FINANCE_DB_PATH", "data/runtime/finance.sqlite3")),
                   Path(os.environ.get("FINANCE_MODEL_POINTER", "artifacts/models/active.json")),
                   os.environ.get("FINANCE_SEPAY_KEY"), os.environ.get("FINANCE_SEPAY_ENV", "live"),
                   os.environ.get("FINANCE_SEPAY_PUBLIC_URL"))
