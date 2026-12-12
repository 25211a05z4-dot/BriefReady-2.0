"""Configuration management for BriefReady 2.0.

Loads environment variables safely without ever exposing secrets to the frontend or logs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    gemini_api_key: str
    gemini_model: str
    app_host: str
    app_port: int
    max_request_chars: int
    min_request_chars: int = 15

    @property
    def has_gemini_key(self) -> bool:
        key = self.gemini_api_key.strip()
        return bool(key) and key != "your_api_key_here"


def get_settings() -> Settings:
    """Return current settings from environment variables."""
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        app_host=os.getenv("APP_HOST", "127.0.0.1").strip() or "127.0.0.1",
        app_port=int(os.getenv("APP_PORT", "8000")),
        max_request_chars=int(os.getenv("MAX_REQUEST_CHARS", "25000")),
    )
