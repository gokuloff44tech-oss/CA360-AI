"""Versioned official regulatory knowledge base ingestion backed by SQLite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.database import db

BASE_DIR = Path(__file__).resolve().parents[2]
LEGAL_SOURCES_PATH = BASE_DIR / "sample_data" / "legal_sources.json"


def load_legal_sources(reload: bool = False) -> List[Dict[str, Any]]:
    """Load verified regulatory sources from SQLite, falling back to JSON seed file."""
    db.ensure_initialized()
    sources = db.list_regulatory_sources()
    if sources and not reload:
        return sources
    if LEGAL_SOURCES_PATH.exists():
        with open(LEGAL_SOURCES_PATH, "r", encoding="utf-8") as f:
            items = json.load(f)
        for item in items:
            db.upsert_regulatory_source(item)
        return db.list_regulatory_sources()
    return []


def ingest_regulatory_update(update: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a verified regulatory update into SQLite regulatory_sources."""
    db.ensure_initialized()
    return db.upsert_regulatory_source(update)


def list_regulatory_updates(source_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    db.ensure_initialized()
    return db.list_regulatory_sources(source_filter=source_filter)
