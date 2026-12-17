"""LLM & external AI microservice wrapper with deterministic grounded offline fallback."""

from __future__ import annotations

import logging
import os
from typing import Dict

import httpx

from app.config import get_ai_service_url, get_ai_timeout_seconds

logger = logging.getLogger("ca360.ai")


def is_gemini_configured() -> bool:
    """Return True when a non-placeholder GEMINI_API_KEY is configured."""
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    return bool(key and key != "your_gemini_api_key_here")


def _call_external_ai_service(prompt: str) -> str:
    ai_url = get_ai_service_url()
    if not ai_url:
        return ""
    timeout = get_ai_timeout_seconds()
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(f"{ai_url}/qa", json={"prompt": prompt})
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, dict):
            return str(payload.get("text") or payload.get("answer") or "").strip()
    return ""


def generate_grounded_summary(prompt: str, fallback_text: str) -> Dict[str, str]:
    """Call configured AI service or Gemini; fall back safely to deterministic grounded text."""
    if get_ai_service_url():
        try:
            text = _call_external_ai_service(prompt)
            if text:
                return {"text": text, "model": "ai-microservice"}
        except Exception as exc:
            logger.warning("External AI service unavailable (%s); using deterministic fallback.", type(exc).__name__)

    if not is_gemini_configured():
        return {"text": fallback_text, "model": "deterministic-grounded-fallback"}

    try:
        from google import genai

        client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        text = (getattr(resp, "text", None) or "").strip()
        if text:
            return {"text": text, "model": "gemini-2.5-flash"}
    except Exception as exc:
        logger.warning("Gemini call failed (%s); using deterministic fallback.", type(exc).__name__)

    return {"text": fallback_text, "model": "deterministic-grounded-fallback"}
