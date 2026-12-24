"""Centralized configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    project_root: Path = PROJECT_ROOT
    database_path: Path = Path(
        os.getenv("DATABASE_PATH", str(PROJECT_ROOT / "data" / "nexora_support.db"))
    )
    knowledge_base_dir: Path = PROJECT_ROOT / "knowledge_base"
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    admin_passcode: str = os.getenv("ADMIN_PASSCODE", "admin123").strip()
    standard_refund_window_days: int = int(
        os.getenv("STANDARD_REFUND_WINDOW_DAYS", "30")
    )
    electronics_refund_window_days: int = int(
        os.getenv("ELECTRONICS_REFUND_WINDOW_DAYS", "15")
    )
    max_refund_amount: float = float(
        os.getenv("MAX_AUTO_DRAFT_REFUND_AMOUNT", "2000.00")
    )
    currency_symbol: str = "$"

    def resolved_db_path(self) -> Path:
        """Resolve relative database paths against the project root."""
        if self.database_path.is_absolute():
            return self.database_path
        return self.project_root / self.database_path

    @property
    def is_gemini_configured(self) -> bool:
        """Return True only when a non-placeholder Gemini API key is set."""
        return bool(
            self.gemini_api_key
            and self.gemini_api_key != "your_gemini_api_key_here"
        )


def get_settings() -> Settings:
    """Return a fresh Settings snapshot reflecting current environment."""
    db_raw = os.getenv("DATABASE_PATH", "data/nexora_support.db").strip()
    return Settings(
        database_path=Path(db_raw),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        admin_passcode=os.getenv("ADMIN_PASSCODE", "admin123").strip(),
        standard_refund_window_days=int(
            os.getenv("STANDARD_REFUND_WINDOW_DAYS", "30")
        ),
        electronics_refund_window_days=int(
            os.getenv("ELECTRONICS_REFUND_WINDOW_DAYS", "15")
        ),
        max_refund_amount=float(
            os.getenv("MAX_AUTO_DRAFT_REFUND_AMOUNT", "2000.00")
        ),
    )
