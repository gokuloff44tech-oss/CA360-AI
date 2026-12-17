"""Versioned official regulatory knowledge base ingestion for CA360 AI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parents[2]
LEGAL_SOURCES_PATH = BASE_DIR / "sample_data" / "legal_sources.json"

_IN_MEMORY_DOCS: List[Dict[str, Any]] = []


def load_legal_sources(reload: bool = False) -> List[Dict[str, Any]]:
    global _IN_MEMORY_DOCS
    if _IN_MEMORY_DOCS and not reload:
        return _IN_MEMORY_DOCS
    if LEGAL_SOURCES_PATH.exists():
        with open(LEGAL_SOURCES_PATH, "r", encoding="utf-8") as f:
            _IN_MEMORY_DOCS = json.load(f)
    else:
        _IN_MEMORY_DOCS = []
    return _IN_MEMORY_DOCS


def ingest_regulatory_update(update: Dict[str, Any]) -> Dict[str, Any]:
    docs = load_legal_sources()
    existing_ids = {d["id"] for d in docs}
    if update["id"] in existing_ids:
        docs[:] = [update if d["id"] == update["id"] else d for d in docs]
    else:
        docs.insert(0, update)
    return update


def list_regulatory_updates(source_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    docs = load_legal_sources()
    if source_filter:
        sf = source_filter.lower()
        docs = [d for d in docs if sf in d.get("source", "").lower()]
    return docs
