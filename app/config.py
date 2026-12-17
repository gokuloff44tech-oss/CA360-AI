"""Centralized Pydantic Settings configuration for CA360 AI backend."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]
load_dotenv(BASE_DIR / ".env")


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), extra="ignore")

    app_name: str = "CA360 AI"
    app_env: str = "development"
    demo_mode: bool = True
    database_url: str = "sqlite:///./ca360.db"
    ai_service_url: str = "http://127.0.0.1:8001"
    frontend_url: str = "http://localhost:5173"
    max_upload_mb: int = 10
    ai_timeout_seconds: float = 60.0
    log_level: str = "INFO"
    cors_origins: str = ""
    gemini_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL"


def get_settings() -> Settings:
    """Instantiate fresh Settings so runtime and test env overrides take effect immediately."""
    demo_raw = os.getenv("DEMO_MODE")
    if demo_raw is None:
        demo_raw = os.getenv("CA360_DEMO_MODE", "true")
    ai_timeout_raw = os.getenv("AI_TIMEOUT_SECONDS") or os.getenv("AI_SERVICE_TIMEOUT_S") or "60"
    return Settings(
        app_name=os.getenv("APP_NAME", "CA360 AI"),
        app_env=os.getenv("APP_ENV", "development"),
        demo_mode=str(demo_raw).strip().lower() not in ("0", "false", "no"),
        database_url=(os.getenv("DATABASE_URL") or "sqlite:///./ca360.db").strip(),
        ai_service_url=(os.getenv("AI_SERVICE_URL") or "").strip().rstrip("/"),
        frontend_url=(os.getenv("FRONTEND_URL") or "http://localhost:5173").strip(),
        max_upload_mb=int(os.getenv("MAX_UPLOAD_MB") or "10"),
        ai_timeout_seconds=float(ai_timeout_raw),
        log_level=(os.getenv("LOG_LEVEL") or "INFO").strip().upper(),
        cors_origins=(os.getenv("CORS_ORIGINS") or "").strip(),
        gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip(),
        elevenlabs_api_key=(os.getenv("ELEVENLABS_API_KEY") or "").strip(),
        elevenlabs_voice_id=(os.getenv("ELEVENLABS_VOICE_ID") or "EXAVITQu4vr4xnSDxMaL").strip(),
    )


def get_database_url() -> str:
    return (os.getenv("DATABASE_URL") or "").strip()


def _normalize_origin(origin: str) -> str:
    cleaned = origin.strip().rstrip("/")
    if not cleaned:
        return ""
    if cleaned == "*" or cleaned.startswith("http://") or cleaned.startswith("https://"):
        return cleaned
    return f"https://{cleaned}"


def get_cors_origins() -> List[str]:
    """Return explicit CORS origin list combining FRONTEND_URL and CORS_ORIGINS."""
    s = get_settings()
    if s.cors_origins:
        return [_normalize_origin(o) for o in s.cors_origins.split(",") if o.strip()]
    defaults = [
        _normalize_origin(s.frontend_url),
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    return list(dict.fromkeys(o for o in defaults if o))


def get_ai_service_url() -> str:
    return get_settings().ai_service_url


def get_ai_timeout_seconds() -> float:
    val = get_settings().ai_timeout_seconds
    return val if val > 0 else 60.0


def get_max_upload_bytes() -> int:
    raw = os.getenv("MAX_UPLOAD_BYTES")
    if raw:
        try:
            val = int(raw.strip())
            return val if val > 0 else 10 * 1024 * 1024
        except ValueError:
            pass
    mb = get_settings().max_upload_mb
    return max(mb, 1) * 1024 * 1024


def is_demo_mode() -> bool:
    return get_settings().demo_mode
