"""AI Gateway & LLM wrapper with strict evidence grounding and deterministic fallback."""

from __future__ import annotations

import logging
import os
from urllib.parse import urlsplit
from typing import Any, Dict, Optional, Tuple

import httpx

from app.config import get_ai_service_url, get_ai_timeout_seconds

logger = logging.getLogger("ca360.ai")


def is_gemini_configured() -> bool:
    """Return True when a non-placeholder GEMINI_API_KEY is configured."""
    key = (os.getenv("GEMINI_API_KEY") or "").strip()
    return bool(key and key != "your_gemini_api_key_here")


def check_ai_service_health() -> Dict[str, Any]:
    """Check whether external AI microservice (default 127.0.0.1:8001) is reachable."""
    ai_url = get_ai_service_url()
    if not ai_url:
        return {"configured": False, "reachable": False, "url": None, "status": "unconfigured"}
    timeout = httpx.Timeout(min(get_ai_timeout_seconds(), 2.0), connect=0.25)
    try:
        local = urlsplit(ai_url).hostname in {"localhost", "127.0.0.1", "::1"}
        with httpx.Client(timeout=timeout, trust_env=not local) as client:
            resp = client.get(f"{ai_url}/health")
            return {
                "configured": True,
                "reachable": resp.status_code == 200,
                "url": ai_url,
                "status": "connected" if resp.status_code == 200 else f"http_{resp.status_code}",
            }
    except Exception as exc:
        return {
            "configured": True,
            "reachable": False,
            "url": ai_url,
            "status": f"unavailable ({type(exc).__name__})",
        }


def call_ai_gateway(endpoint: str, payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Call an endpoint on the external AI service with fast connect timeout and safe validation."""
    ai_url = get_ai_service_url()
    if not ai_url:
        return None, "ai_unconfigured"
    read_timeout = get_ai_timeout_seconds()
    timeout = httpx.Timeout(read_timeout, connect=0.25)
    path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    try:
        local = urlsplit(ai_url).hostname in {"localhost", "127.0.0.1", "::1"}
        with httpx.Client(timeout=timeout, trust_env=not local) as client:
            resp = client.post(f"{ai_url}{path}", json=payload)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, dict):
                return data, "live_ai"
    except Exception as exc:
        logger.warning("External AI service unavailable (%s); falling back safely.", type(exc).__name__)
        return None, "ai_unavailable"
    return None, "ai_invalid_response"


def _call_external_ai_service(prompt: str) -> str:
    data, status = call_ai_gateway("/qa", {"prompt": prompt})
    if status == "live_ai" and data:
        return str(data.get("text") or data.get("answer") or "").strip()
    return ""


def generate_grounded_summary(prompt: str, fallback_text: str) -> Dict[str, str]:
    """Call configured AI service or Gemini; fall back safely to deterministic grounded text."""
    if get_ai_service_url():
        text = _call_external_ai_service(prompt)
        if text:
            return {"text": text, "model": "ai-microservice"}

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
