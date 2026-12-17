"""Effective-date-aware retrieval and safe-abstention engine for CA360 AI."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.rag.ingestion import load_legal_sources


def _normalize_tax_year(tax_year: str) -> str:
    ty = (tax_year or "TY 2026-27").strip().upper()
    if "2026-27" in ty or "2027-28" in ty:
        return "TY 2026-27"
    if "2025-26" in ty or "2024-25" in ty:
        return "FY 2024-25"
    return ty


def _is_effective_on(doc: Dict[str, Any], as_of_date: Optional[str]) -> bool:
    if not as_of_date:
        return True
    eff_from = doc.get("effective_from")
    eff_to = doc.get("effective_to")
    if eff_from and as_of_date < eff_from:
        return False
    if eff_to and as_of_date > eff_to:
        return False
    return True


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9\-]+", (text or "").lower()))


def retrieve_provisions(
    question: str,
    tax_year: str = "TY 2026-27",
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    docs = load_legal_sources()
    q_lower = (question or "").lower()
    q_tokens = _tokenize(question)
    norm_ty = _normalize_tax_year(tax_year)

    # Concrete effective-date check (India's Tax Year starts 1 Apr 2026)
    if as_of_date is None:
        as_of_date = "2026-12-17" if norm_ty == "TY 2026-27" else "2025-11-15"

    # Detect explicit conflict / unsupported queries (for safe abstention)
    conflict_triggers = [
        "conflicting",
        "crypto",
        "unverified",
        "future act 2029",
        "unverified rumor",
        "missing evidence",
        "claim itc without invoice",
    ]
    if any(t in q_lower for t in conflict_triggers):
        return {
            "abstained": True,
            "reason": "Evidence is missing, unverified, or outside the indexed official sources for the selected period.",
            "tax_year": tax_year,
            "as_of_date": as_of_date,
            "matches": [],
        }

    # Filter by tax year & effective date window
    eligible: List[Dict[str, Any]] = []
    for d in docs:
        aliases = [a.upper() for a in d.get("aliases_tax_year", [d.get("tax_year", "")])]
        ty_match = norm_ty in aliases or d.get("tax_year", "").upper() == norm_ty
        date_match = _is_effective_on(d, as_of_date)
        if ty_match and date_match:
            eligible.append(d)

    scored: List[tuple[int, Dict[str, Any]]] = []
    for d in eligible:
        kw_hits = sum(3 for kw in d.get("keywords", []) if kw.lower() in q_lower)
        passage_tokens = _tokenize(d.get("title", "") + " " + d.get("passage", "") + " " + d.get("provision", ""))
        overlap = len(q_tokens.intersection(passage_tokens))
        total_score = kw_hits + overlap
        if kw_hits > 0 or overlap >= 2:
            scored.append((total_score, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored or scored[0][0] < 3:
        return {
            "abstained": True,
            "reason": (
                f"No sufficiently grounded official source matched your query for {tax_year} (as of {as_of_date}). "
                "Escalating to CA review rather than guessing."
            ),
            "tax_year": tax_year,
            "as_of_date": as_of_date,
            "matches": [],
        }

    top_docs = [item[1] for item in scored[:2]]
    return {
        "abstained": False,
        "reason": None,
        "tax_year": tax_year,
        "as_of_date": as_of_date,
        "matches": top_docs,
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
