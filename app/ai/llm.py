"""AI Gateway & LLM wrapper with strict evidence grounding and deterministic fallback."""

from __future__ import annotations

import logging
import os
from urllib.parse import urlsplit
from typing import Any, Dict, Optional, Tuple

import httpx

from app.config import get_ai_service_url, get_ai_timeout_seconds, get_settings

logger = logging.getLogger("ca360.ai")


def is_gemini_configured() -> bool:
    """Return True when a non-placeholder GEMINI_API_KEY is configured."""
    key = (os.getenv("GEMINI_API_KEY") or get_settings().gemini_api_key or "").strip()
    return bool(key and key != "your_gemini_api_key_here")


def is_elevenlabs_configured() -> bool:
    """Return True when a non-placeholder ELEVENLABS_API_KEY is configured."""
    key = (os.getenv("ELEVENLABS_API_KEY") or get_settings().elevenlabs_api_key or "").strip()
    return bool(key and key != "your_elevenlabs_api_key_here")


def check_ai_service_health() -> Dict[str, Any]:
    """Check whether external AI microservice (default 127.0.0.1:8001) is reachable."""
    if demo_reviewer is not None:
        return {"configured": True, "reachable": None, "url": None, "status": "in_process"}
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


demo_reviewer = None  # Enabled only for an explicitly configured synthetic demo.


def call_ai_gateway(endpoint: str, payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Call an endpoint on the external AI service with fast connect timeout and safe validation."""
    if demo_reviewer is not None and endpoint in {"/chat", "/followup", "/summarize"}:
        try:
            case = demo_reviewer.Case.model_validate(payload)
            if endpoint == "/chat" and not demo_reviewer.invoice_question(case.question):
                return None, "local_only"
            result = demo_reviewer.render(case, endpoint[1:], demo_reviewer.ask)
            refs = set(result["evidence_ids"])
            allowed = {row.finding_id for row in case.evidence}
            if not refs.issubset(allowed) or (endpoint != "/chat" and refs != allowed):
                raise ValueError("Invalid review")
            logger.info("Adaption validated %s via %s (%d references)", endpoint, demo_reviewer.MODEL, len(refs))
            return result, "live_ai"
        except Exception as exc:
            logger.warning("Adaption unavailable, using local rules (%s)", type(exc).__name__)
            return None, "unavailable"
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


GEMINI_MODELS = ("gemini-3.1-flash-lite", "gemini-3-flash-preview", "gemini-flash-latest", "gemini-3.5-flash")


def _extract_gemini_text(payload: Dict[str, Any]) -> str:
    """Extract non-thought text parts from a Gemini generateContent JSON payload."""
    for cand in payload.get("candidates") or []:
        content = cand.get("content") or {}
        parts = [
            str(p.get("text") or "")
            for p in (content.get("parts") or [])
            if isinstance(p, dict) and not p.get("thought") and p.get("text")
        ]
        joined = "\n".join(parts).strip()
        if joined:
            return joined
    return ""


def generate_gemini_response(prompt: str, system_instruction: Optional[str] = None) -> Optional[str]:
    """Call Google AI Studio (Gemini) when GEMINI_API_KEY is configured; return None on unavailability."""
    if not is_gemini_configured():
        return None
    key = (os.getenv("GEMINI_API_KEY") or get_settings().gemini_api_key or "").strip()
    timeout = httpx.Timeout(15.0, connect=3.0)
    payload: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": 1200, "temperature": 0.2},
    }
    if system_instruction and system_instruction.strip():
        payload["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}
    try:
        with httpx.Client(timeout=timeout) as client:
            for model in GEMINI_MODELS:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                try:
                    resp = client.post(
                        url,
                        params={"key": key},
                        json=payload,
                    )
                    if resp.status_code == 200:
                        text = _extract_gemini_text(resp.json() if resp.content else {})
                        if text:
                            return text
                    if resp.status_code in (400, 401, 403):
                        logger.warning("Gemini rejected API request (HTTP %s); falling back.", resp.status_code)
                        return None
                    if resp.status_code in (404, 429, 500, 502, 503, 504):
                        continue
                except httpx.TimeoutException:
                    continue
    except Exception as exc:
        logger.warning("Gemini call failed (%s); using deterministic fallback.", type(exc).__name__)
    return None


def test_gemini_key(api_key: str) -> Tuple[bool, str]:
    """Validate a Google AI Studio key cleanly without logging secrets."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        return False, "Please enter a Google AI Studio API key."
    for model in GEMINI_MODELS:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
                resp = client.post(
                    url,
                    params={"key": cleaned},
                    json={
                        "contents": [{"role": "user", "parts": [{"text": "Reply with OK"}]}],
                        "generationConfig": {"maxOutputTokens": 16},
                    },
                )
            if resp.status_code == 200:
                return True, f"Connected to Google {model} successfully."
            if resp.status_code in (404, 429, 503):
                continue
            if resp.status_code in (400, 401, 403):
                return False, f"Google rejected the key (HTTP {resp.status_code}). Check your Google AI Studio API key."
        except Exception as exc:
            return False, f"Unable to reach Google AI Studio ({type(exc).__name__})."
    return False, "Could not connect to any supported Gemini model with that key."


def test_elevenlabs_key(api_key: str) -> Tuple[bool, str]:
    """Validate an ElevenLabs key and return remaining character quota cleanly."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        return False, "Please enter an ElevenLabs API key (starts with sk_...)."
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            resp = client.get("https://api.elevenlabs.io/v1/user", headers={"xi-api-key": cleaned})
        if resp.status_code != 200:
            return False, f"ElevenLabs verification failed (HTTP {resp.status_code})."
        data = resp.json() if resp.content else {}
        sub = data.get("subscription") or {}
        used = int(sub.get("character_count") or 0)
        limit = int(sub.get("character_limit") or 10000)
        remaining = max(0, limit - used)
        return True, f"Connected to ElevenLabs Voice API (Remaining quota: {remaining:,} chars)."
    except Exception as exc:
        return False, f"Unable to reach ElevenLabs ({type(exc).__name__})."


def synthesize_elevenlabs_speech(text: str, voice_id: Optional[str] = None) -> Tuple[Optional[bytes], str]:
    """Synthesize spoken audio via ElevenLabs REST API without exposing credentials."""
    if not is_elevenlabs_configured():
        return None, "elevenlabs_unconfigured"
    key = (os.getenv("ELEVENLABS_API_KEY") or get_settings().elevenlabs_api_key or "").strip()
    resolved_voice = (voice_id or os.getenv("ELEVENLABS_VOICE_ID") or get_settings().elevenlabs_voice_id or "EXAVITQu4vr4xnSDxMaL").strip()
    snippet = (text or "").strip()[:1200]
    if not snippet:
        return None, "empty_text"
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{resolved_voice}"
    try:
        with httpx.Client(timeout=httpx.Timeout(12.0, connect=3.0)) as client:
            resp = client.post(
                url,
                headers={
                    "xi-api-key": key,
                    "Content-Type": "application/json",
                    "Accept": "audio/mpeg",
                },
                json={
                    "text": snippet,
                    "model_id": "eleven_multilingual_v2",
                },
            )
            if resp.status_code == 200 and resp.content:
                return resp.content, "live_elevenlabs"
            logger.warning("ElevenLabs TTS returned status %s; browser speech fallback ready.", resp.status_code)
            return None, f"elevenlabs_http_{resp.status_code}"
    except Exception as exc:
        logger.warning("ElevenLabs TTS unavailable (%s); browser speech fallback ready.", type(exc).__name__)
        return None, "elevenlabs_unavailable"


def generate_grounded_summary(prompt: str, fallback_text: str) -> Dict[str, str]:
    """Call configured AI service or Gemini; fall back safely to deterministic grounded text."""
    if get_ai_service_url():
        text = _call_external_ai_service(prompt)
        if text:
            return {"text": text, "model": "ai-microservice"}

    gemini_text = generate_gemini_response(prompt)
    if gemini_text:
        return {"text": gemini_text, "model": "gemini-3.1-flash-lite"}

    return {"text": fallback_text, "model": "deterministic-grounded-fallback"}
