"""Explicit local configuration, shared by the CLI and server."""

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(Path(os.environ.get("FINANCE_DB_PATH", "data/runtime/finance.sqlite3")))
