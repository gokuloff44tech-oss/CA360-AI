"""Environment configuration helpers for CA360 AI backend."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")


def get_database_url() -> str:
    """Return configured DATABASE_URL dynamically so tests can override env vars."""
    return (os.getenv("DATABASE_URL") or "").strip()


def get_cors_origins() -> List[str]:
    """Return configured CORS origins; default to local Vite dev/preview origins."""
    raw = (os.getenv("CORS_ORIGINS") or "").strip()
    if not raw:
        return [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ]
    return [o.strip() for o in raw.split(",") if o.strip()]


def get_ai_service_url() -> str:
    """Optional external AI microservice URL (default unset/disabled unless configured)."""
    return (os.getenv("AI_SERVICE_URL") or "").strip().rstrip("/")


def get_ai_timeout_seconds() -> float:
    """Return HTTP timeout for external AI service calls."""
    raw = (os.getenv("AI_SERVICE_TIMEOUT_S") or "2.0").strip()
    try:
        val = float(raw)
        return val if val > 0 else 2.0
    except ValueError:
        return 2.0


def get_max_upload_bytes() -> int:
    """Maximum upload size in bytes (default 10 MB)."""
    raw = (os.getenv("MAX_UPLOAD_BYTES") or str(10 * 1024 * 1024)).strip()
    try:
        val = int(raw)
        return val if val > 0 else 10 * 1024 * 1024
    except ValueError:
        return 10 * 1024 * 1024
