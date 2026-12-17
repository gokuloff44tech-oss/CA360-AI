"""Project, workspace, and regulatory knowledge grounding for Ask CA360."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from app.database import db
from app.rag.retrieval import retrieve_provisions

CA360_PROJECT_KNOWLEDGE = {
    "product": "CA360 AI",
    "tagline": "One Workspace. Smarter CA Practice.",
    "event": "HackNorth 2026",
    "architecture": {
        "frontend": "React 18 + TypeScript + Vite + Tailwind CSS + Zustand (with offline demo fallback)",
        "backend": "Python 3.12 + FastAPI + SQLAlchemy 2.x + SQLite / Alembic (PostgreSQL-compatible)",
        "voice": "ElevenLabs TTS (/api/assistant/tts) + Web Speech API voice input",
        "ai_gateway": "Evidence-grounded HTTPX gateway supporting external AI microservice (port 8001) and Google Gemini with strict deterministic fallback",
    },
    "capabilities": [
        "Client-isolated workspace management & missing document readiness tracking",
        "Multi-format document ingestion (CSV, Excel XLSX/XLSM, selectable PDF text extraction, SHA-256 duplicate detection)",
        "Integer-paise & Decimal GST reconciliation (Purchase Register vs GSTR-2B) with multi-supplier composite keys",
        "4-layer duplicate invoice detection separating same-supplier identical/conflicting rows from cross-supplier invoice numbers",
        "Rule-based audit/verification checks & Human-in-the-Loop CA Review Queue requiring explicit approval and rejection comments",
        "Indian-formatted JSON, CSV, and ReportLab PDF working paper exports",
        "Safe regulatory abstention guarding against fabricated Indian tax laws, notifications, or deadlines",
    ],
    "demo_benchmarks": {
        "quick_demo": "C001 (Kovai Precision Components Pvt Ltd, 2026-11): Books INR 23,000.00 vs GSTR-2B INR 17,500.00 -> 1 matched (INV-001), 1 mismatch (INV-002 INR 500.00), 1 missing in 2B (INV-003 INR 5,000.00), total gap INR 5,500.00.",
        "advanced_demo": "105 Purchase Register rows (100 unique invoices + 5 identical duplicates) vs 92 GSTR-2B rows -> 86 matched, 6 mismatches, 8 missing in 2B (14 unique exceptions + 5 duplicate rows).",
    },
}


def build_workspace_context(
    client_id: str,
    period: str,
    evidence: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Assemble strictly client-scoped database facts for grounded AI responses."""
    client = db.get_client(client_id)
    docs = db.list_documents(client_id=client_id, period=period)
    if not docs:
        docs = db.list_documents(client_id=client_id)
    missing = db.get_missing_documents_summary(client_id, period=period)
    tasks = db.list_tasks(client_id=client_id)
    reviews = db.list_reviews(client_id=client_id)
    approvals = db.list_approvals(client_id=client_id)
    recs = db.list_reconciliation_runs(client_id=client_id, period=period)
    if not recs:
        recs = db.list_reconciliation_runs(client_id=client_id)
    latest_rec = recs[0] if recs else None

    return {
        "project": CA360_PROJECT_KNOWLEDGE,
        "client": {
            "id": client_id,
            "name": client["name"] if client else client_id,
            "business_type": client.get("business_type", "") if client else "",
            "engagement_type": client.get("engagement_type", "") if client else "",
            "readiness_score": client.get("readiness_score", 0) if client else 0,
            "period": period,
            "next_deadline": client.get("next_deadline", "") if client else "",
        },
        "reconciliation": {
            "available": latest_rec is not None,
            "books_total": latest_rec.get("books_total") if latest_rec else None,
            "gstr2b_total": latest_rec.get("gstr2b_total") if latest_rec else None,
            "variance": latest_rec.get("variance") if latest_rec else None,
            "matched_count": latest_rec.get("matched_count") if latest_rec else 0,
            "exception_count": latest_rec.get("exception_count") if latest_rec else len(evidence),
            "findings": evidence,
        },
        "documents": {
            "uploaded_count": len(docs),
            "uploaded_files": [{"filename": d["filename"], "category": d.get("document_category"), "status": d["status"]} for d in docs[:10]],
            "missing_documents": missing.get("missing_documents", []),
        },
        "tasks": [
            {"id": t["id"], "title": t["title"], "priority": t["priority"], "status": t["status"], "due_date": t["due_date"]}
            for t in tasks[:10]
        ],
        "pending_reviews": len([r for r in reviews if r["status"] == "PENDING_REVIEW"])
        + len([a for a in approvals if a["status"] == "Pending CA Approval"]),
    }


def _should_check_regulations(question: str) -> bool:
    ql = (question or "").lower()
    reg_keywords = (
        "ims",
        "gstr-3b",
        "gstr 3b",
        "itc",
        "section",
        "44ad",
        "cbic",
        "icai",
        "notification",
        "income-tax",
        "income tax",
        "tax year",
        "rule",
        "act",
        "regulation",
        "compliance law",
        "effective date",
    )
    return any(k in ql for k in reg_keywords)


def format_markdown_summary(ctx: Dict[str, Any], evidence: List[Dict[str, Any]]) -> str:
    """Format clear client-grounded overview without fabricating unrecorded values."""
    c = ctx["client"]
    rec = ctx["reconciliation"]
    missing = ctx["documents"]["missing_documents"]
    open_tasks = [t for t in ctx["tasks"] if (t["status"] or "").upper() != "COMPLETED"]

    parts: List[str] = [
        f"**Workspace Summary — {c['name']} ({c['period']})**\n"
        f"- **Readiness**: {c['readiness_score']}% • **Uploaded files**: {ctx['documents']['uploaded_count']} • "
        f"**Open tasks**: {len(open_tasks)} • **Pending CA reviews**: {ctx['pending_reviews']}"
    ]

    if rec["available"] or evidence:
        if evidence:
            lines = "\n".join(
                f"  - **{ev['invoice_id'] or ev['finding_id']}** (`{ev['status']}`): "
                f"Books INR {ev['books_value'] or 'N/A'} vs GSTR-2B INR {ev['gstr2b_value'] or 'Missing'}"
                + (f" (Diff: INR {ev['difference']})" if ev.get("difference") is not None else "")
                for ev in evidence[:6]
            )
            parts.append(f"**Exceptions Requiring Attention ({len(evidence)})**\n{lines}")
        else:
            parts.append(
                f"**GST Reconciliation**: Books INR {rec['books_total']} vs GSTR-2B INR {rec['gstr2b_total']} "
                f"({rec['matched_count']} matched, 0 exceptions)."
            )

    if missing:
        parts.append(f"**Missing Checklist Documents ({len(missing)})**: {', '.join(missing)}")

    parts.append("_Note: AI-assisted workspace summary generated strictly from recorded evidence. Subject to Partner CA review._")
    return "\n\n".join(parts)


def compose_grounded_reply(
    question: str,
    ctx: Dict[str, Any],
    evidence: List[Dict[str, Any]],
) -> Tuple[str, List[Dict[str, Any]]]:
    """Produce conversational, project-aware & evidence-grounded answers safely without fabricating data."""
    q = (question or "").strip()
    ql = q.lower()
    c = ctx["client"]
    missing = ctx["documents"]["missing_documents"]
    open_tasks = [t for t in ctx["tasks"] if (t["status"] or "").upper() != "COMPLETED"]
    citations: List[Dict[str, Any]] = []

    # 1. Explicit greeting / capabilities / HackNorth project overview
    if re.search(r"\b(what is ca360|how does ca360|architecture|hacknorth|features|who are you|help me|capabilities|about this project)\b", ql) or ql in ("hi", "hello", "hey"):
        caps = "\n".join(f"- {item}" for item in CA360_PROJECT_KNOWLEDGE["capabilities"])
        answer = (
            f"**CA360 AI** — _{CA360_PROJECT_KNOWLEDGE['tagline']}_ ({CA360_PROJECT_KNOWLEDGE['event']})\n\n"
            f"I am **Ask CA360**, your evidence-grounded Chartered Accountancy workspace assistant currently inspecting "
            f"**{c['name']} ({c['period']})**.\n\n"
            f"**Core Platform Capabilities**\n{caps}\n\n"
            f"**Tech Stack**: FastAPI + SQLAlchemy 2.x + SQLite, React + TypeScript + Vite, ElevenLabs voice synthesis, and exact paise reconciliation.\n\n"
            f"Ask me about **GST discrepancies**, **missing documents**, **open CA tasks**, **verified Indian GST/IT rules**, or say **\"draft a client follow-up\"**."
        )
        return answer, citations

    # 2. Tax / Regulatory statutory question -> delegate strictly to effective-date-filtered RAG
    if _should_check_regulations(ql) and not any(w in ql for w in ("invoice", "discrepancy", "500", "missing document", "task", "follow-up", "followup")):
        reg = retrieve_provisions(question=q, tax_year="TY 2026-27")
        if reg["abstained"]:
            return (
                f"**Insufficient Verified Regulatory Evidence**\n\n{reg['reason']}\n\n"
                "_Professional CA verification on official CBIC / Income Tax / MCA / ICAI portals is required._",
                citations,
            )
        citations = [
            {
                "source": m["source"],
                "document_type": m["document_type"],
                "provision": m["provision"],
                "effective_from": m["effective_from"],
                "url": m["url"],
            }
            for m in reg["matches"]
        ]
        top = reg["matches"][0]
        answer = (
            f"**{top['document_type']} — {top['source']}**\n\n"
            f"{top['passage']}\n\n"
            f"- **Provision**: {top['provision']}\n"
            f"- **Effective Window**: {top['effective_from']} to {top['effective_to'] or 'Present'}\n"
            f"- **Caveat**: {top['caveat'] or 'Verify applicability to client turnover and period.'}\n"
            f"- **Client Context**: {c['name']} ({c['period']}) • Readiness {c['readiness_score']}%"
        )
        return answer, citations

    # 3. Draft client follow-up
    if any(k in ql for k in ("follow-up", "follow up", "followup", "draft", "whatsapp", "email client", "remind client")):
        ev_items = ", ".join(ev["invoice_id"] or ev["finding_id"] for ev in evidence[:5])
        req_parts = []
        if ev_items:
            req_parts.append(f"supporting tax invoice / GSTR-1 reconciliation records for: {ev_items}")
        if missing:
            req_parts.append(f"pending checklist document(s): {', '.join(missing)}")
        body_items = " and ".join(req_parts) or "current period compliance records"
        answer = (
            f"**Client Follow-up Draft — {c['name']} ({c['period']})**\n\n"
            f"Subject: Pending GST & Compliance Records for {c['period']}\n\n"
            f"Dear {c['name']} Team,\n\n"
            f"During review of your {c['period']} workspace records, kindly share {body_items} so our CA team can complete verification.\n\n"
            f"Regards,\nEngagement Team — CA360 AI\n\n"
            f"_Status: Draft queued for Partner CA approval (not sent automatically)._"
        )
        return answer, citations

    # 4. Missing documents / checklist readiness
    if any(k in ql for k in ("missing doc", "checklist", "readiness", "pending doc", "upload")):
        uploaded = ", ".join(d["filename"] for d in ctx["documents"]["uploaded_files"]) or "None uploaded yet"
        miss_text = "\n".join(f"- {m}" for m in missing) if missing else "- All required checklist documents received."
        answer = (
            f"**Document Readiness — {c['name']} ({c['period']})**\n\n"
            f"- **Readiness Score**: {c['readiness_score']}%\n"
            f"- **Uploaded Files ({ctx['documents']['uploaded_count']})**: {uploaded}\n\n"
            f"**Missing Documents ({len(missing)})**\n{miss_text}"
        )
        return answer, citations

    # 5. Tasks & CA Reviews
    if any(k in ql for k in ("task", "todo", "review", "approval", "deadline", "pending work")):
        task_lines = "\n".join(
            f"- [{t['priority']}] **{t['title']}** — _{t['status']}_ (Due `{t['due_date']}`)"
            for t in open_tasks[:6]
        ) or "- No open tasks recorded for this client."
        answer = (
            f"**Tasks & CA Reviews — {c['name']}**\n\n"
            f"- **Open Tasks ({len(open_tasks)})** | **Pending CA Reviews**: {ctx['pending_reviews']}\n\n"
            f"{task_lines}"
        )
        return answer, citations

    # 6. Specific invoice lookup (e.g. INV-002 / 500 discrepancy)
    inv_match = re.search(r"(inv[-_]?\d+)", ql)
    if inv_match or "500" in ql:
        token = inv_match.group(1).upper() if inv_match else ""
        matched_ev = [
            ev
            for ev in evidence
            if (token and (ev.get("invoice_id") or "").upper() == token)
            or ("500" in ql and str(ev.get("difference") or "").startswith("500"))
        ]
        if matched_ev:
            ev = matched_ev[0]
            g2b_disp = f"INR {ev['gstr2b_value']}" if ev.get("gstr2b_value") is not None else "Missing in GSTR-2B"
            diff_line = f"- **Taxable Gap**: INR {ev['difference']}\n" if ev.get("difference") is not None else ""
            answer = (
                f"**Discrepancy Analysis — {ev['invoice_id']} (`{ev['status']}`)**\n\n"
                f"- **Purchase Register Value**: INR {ev['books_value']}\n"
                f"- **GSTR-2B Value**: {g2b_disp}\n"
                f"{diff_line}"
                f"- **Recommended CA Action**: Request original tax invoice / credit-note verification from the supplier before ITC claim.\n\n"
                "_Note: Value differences require human CA review and do not automatically confirm tax loss._"
            )
            return answer, citations

    # 7. Default grounded summary across reconciliation findings + workspace
    if not evidence:
        if missing:
            return format_markdown_summary(ctx, evidence), citations
        return (
            f"No open discrepancies or missing records were found in workspace evidence for **{c['name']} ({c['period']})**.",
            citations,
        )
    return format_markdown_summary(ctx, evidence), citations


def build_gemini_prompt(
    question: str,
    ctx: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
) -> str:
    """Build rich system + RAG prompt for live Google AI Studio / external AI microservice."""
    from app.ai.prompts import ASK_CA360_SYSTEM_PROMPT

    hist_lines = ""
    if history:
        trimmed = history[-6:]
        hist_lines = "\nRecent Conversation:\n" + "\n".join(
            f"- {h.get('role', 'user').upper()}: {str(h.get('text', ''))[:300]}" for h in trimmed
        )

    return (
        f"{ASK_CA360_SYSTEM_PROMPT}\n\n"
        f"Project Knowledge JSON: {json.dumps(CA360_PROJECT_KNOWLEDGE)}\n"
        f"Active Client & Workspace Evidence JSON: {json.dumps(ctx)}"
        f"{hist_lines}\n\n"
        f"User Question: {question}"
    )
