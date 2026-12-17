"""Structured logging with redaction of API keys and confidential client records."""

from __future__ import annotations

import logging
import os
import re

_SECRET_PATTERNS = (
    (re.compile(r"AIza[0-9A-Za-z\-_]{10,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAQ\.[0-9A-Za-z\-_]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bsk_[0-9A-Za-z\-_]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-_.=]+"), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"(?i)(api[_-]?key\s*[=:]\s*)[^\s,;]+"), r"\1[REDACTED_KEY]"),
    (re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"), "[REDACTED_GSTIN]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[REDACTED_PAN]"),
    (re.compile(r"(?:₹|INR|Rs\.?)\s*[\d,]+(?:\.\d{1,2})?", re.IGNORECASE), "[REDACTED_AMOUNT]"),
)


def redact_sensitive_text(text: str) -> str:
    """Redact API keys, tokens, GSTIN/PAN identifiers, and currency values from log strings."""
    cleaned = text
    for env_name in ("GEMINI_API_KEY", "ELEVENLABS_API_KEY"):
        val = (os.getenv(env_name) or "").strip()
        if val and val not in ("your_gemini_api_key_here", "your_elevenlabs_api_key_here"):
            cleaned = cleaned.replace(val, "[REDACTED_API_KEY]")
    for pattern, repl in _SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned


class SensitiveDataFilter(logging.Filter):
    """Logging filter that strips secrets and confidential financial values."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            record.msg = redact_sensitive_text(str(msg))
            record.args = ()
        except Exception:
            record.msg = "[REDACTION_ERROR]"
            record.args = ()
        return True


def setup_logging() -> logging.Logger:
    """Configure application logger with sensitive-data redaction."""
    logger = logging.getLogger("ca360")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        handler.addFilter(SensitiveDataFilter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger
