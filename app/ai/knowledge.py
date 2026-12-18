"""Project, trained Q&A, workspace, and regulatory knowledge grounding for Ask CA360."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.database import db
from app.rag.retrieval import retrieve_provisions

BASE_DIR = Path(__file__).resolve().parents[2]
TRAINED_QA_PATH = BASE_DIR / "sample_data" / "ca360_trained_qa.json"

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


@lru_cache(maxsize=1)
def load_trained_qa() -> List[Dict[str, Any]]:
    """Load curated CA360 project training Q&A benchmark items."""
    if not TRAINED_QA_PATH.exists():
        return []
    try:
        data = json.loads(TRAINED_QA_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _is_tamil_query(text: str) -> bool:
    return bool(re.search(r"[\u0B80-\u0BFF]", text or ""))


def match_trained_qa(question: str) -> Optional[Dict[str, Any]]:
    """Score trained Q&A items against user question using keyword and sample overlap."""
    ql = (question or "").strip().lower()
    if not ql:
        return None
    q_tokens = set(re.findall(r"[a-z0-9\-\u0B80-\u0BFF]+", ql))
    best_score = 0
    best_item: Optional[Dict[str, Any]] = None

    for item in load_trained_qa():
        score = 0
        for kw in item.get("keywords", []):
            kw_l = kw.lower().strip()
            if not kw_l:
                continue
            if " " in kw_l and kw_l in ql:
                score += 6
            elif kw_l in q_tokens or (len(kw_l) >= 4 and kw_l in ql):
                score += 4
        for s_list_key in ("sample_questions_en", "sample_questions_ta", "sample_questions_tanglish"):
            for sample in item.get(s_list_key, []):
                sl = sample.lower().strip()
                if sl == ql:
                    score += 20
                elif sl in ql or (len(ql) >= 6 and ql in sl):
                    score += 8
                else:
                    s_tokens = {w for w in re.findall(r"[a-z0-9\-\u0B80-\u0BFF]+", sl) if len(w) >= 3}
                    overlap = len(q_tokens.intersection(s_tokens))
                    if overlap >= 2:
                        score += overlap * 2
        if score > best_score:
            best_score = score
            best_item = item

    return best_item if best_score >= 4 else None


def build_workspace_context(
    client_id: str,
    period: str,
    evidence: List[Dict[str, Any]],
    attached_document_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble strictly client-scoped database facts for grounded AI responses."""
    client = db.get_client(client_id)
    docs = db.list_documents(client_id=client_id, period=period)
    missing = db.get_missing_documents_summary(client_id, period=period)
    tasks = db.list_tasks(client_id=client_id)
    reviews = db.list_reviews(client_id=client_id)
    approvals = db.list_approvals(client_id=client_id)
    recs = db.list_reconciliation_runs(client_id=client_id, period=period)
    latest_rec = recs[0] if recs else None

    attached_doc_info: Optional[Dict[str, Any]] = None
    if attached_document_id:
        adoc = db.get_document(attached_document_id)
        if adoc and adoc["client_id"] == client_id:
            invs = db.list_invoices_for_document(attached_document_id)
            attached_doc_info = {
                "id": adoc["id"],
                "filename": adoc["filename"],
                "category": adoc.get("document_category"),
                "status": adoc["status"],
                "row_count": len(invs),
                "sample_invoices": [
                    {
                        "invoice_id": r["original_invoice_id"],
                        "supplier_id": r["supplier_id"],
                        "date": r["invoice_date"],
                        "taxable_value": r["taxable_value_str"],
                    }
                    for r in invs[:25]
                ],
                "extracted_text_preview": (adoc.get("extracted_text") or "")[:1500],
                "flags": adoc.get("flags", []),
            }

    return {
        "project": CA360_PROJECT_KNOWLEDGE,
        "attached_document": attached_doc_info,
        "client": {
            "id": client_id,
            "name": client["name"] if client else client_id,
            "business_type": client.get("business_type", "") if client else "",
            "engagement_type": client.get("engagement_type", "") if client else "",
            "readiness_score": missing.get("readiness_pct"),
            "checklist_completion": (f"{missing['readiness_pct']}%" if "readiness_pct" in missing else "Not configured"),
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
        "effective date",
        "crypto",
        "unverified",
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
        f"- **Monthly checklist completion**: {c['checklist_completion']} • **Uploaded files**: {ctx['documents']['uploaded_count']} • "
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
        parts.append(f"**Missing Monthly Checklist Documents ({len(missing)})**: {', '.join(missing)}")

    parts.append("_Note: AI-assisted workspace summary generated strictly from recorded evidence. Subject to Partner CA review._")
    return "\n\n".join(parts)


def compose_grounded_reply(
    question: str,
    ctx: Dict[str, Any],
    evidence: List[Dict[str, Any]],
) -> Tuple[str, List[Dict[str, Any]]]:
    """Produce conversational, project-trained & workspace-grounded answers safely."""
    q = (question or "").strip()
    ql = q.lower()
    is_ta = _is_tamil_query(q)
    c = ctx["client"]
    missing = ctx["documents"]["missing_documents"]
    open_tasks = [t for t in ctx["tasks"] if (t["status"] or "").upper() != "COMPLETED"]
    citations: List[Dict[str, Any]] = []

    # 1. If an uploaded chat document is attached, summarize it accurately
    attached = ctx.get("attached_document")
    if attached:
        invs = attached.get("sample_invoices") or []
        inv_preview = "\n".join(
            f"- **{r['invoice_id'] or 'Row'}** ({r['supplier_id'] or 'Supplier'}): Date `{r['date'] or '—'}`, Taxable INR {r['taxable_value']}"
            for r in invs[:6]
        )
        txt_snippet = (attached.get("extracted_text_preview") or "").strip()
        if invs:
            return (
                f"**Uploaded File Analysis — {attached['filename']} (`{attached['status']}`)**\n\n"
                f"- **Parsed Rows**: {attached['row_count']} invoice record(s)\n\n"
                f"{inv_preview}\n\n"
                "_Ask me to reconcile or verify specific rows from this document._",
                citations,
            )
        if txt_snippet:
            return (
                f"**Uploaded File Analysis — {attached['filename']} (`{attached['status']}`)**\n\n"
                f"{txt_snippet[:500]}",
                citations,
            )

    # 2. Specific live client invoice lookup (e.g. INV-002 / 500 discrepancy)
    inv_match = re.search(r"(inv[-_]?\d+)", ql)
    if (inv_match or "500" in ql) and evidence:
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

    # 2. Tax / Regulatory statutory question -> effective-date-filtered RAG with safe abstention
    if _should_check_regulations(ql):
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
            f"- **Client Context**: {c['name']} ({c['period']}) • Monthly checklist completion {c['checklist_completion']}"
        )
        return answer, citations

    # 3. Draft client follow-up message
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
            "_Status: Draft queued for Partner CA approval (not sent automatically)._"
        )
        return answer, citations

    # 4. Missing documents / checklist readiness
    if any(k in ql for k in ("missing doc", "checklist", "readiness", "pending doc")):
        uploaded = ", ".join(d["filename"] for d in ctx["documents"]["uploaded_files"]) or "None uploaded yet"
        miss_text = "\n".join(f"- {m}" for m in missing) if missing else "- All required checklist documents received."
        answer = (
            f"**Document Readiness — {c['name']} ({c['period']})**\n\n"
            f"- **Monthly checklist completion**: {c['checklist_completion']}\n"
            f"- **Uploaded Files ({ctx['documents']['uploaded_count']})**: {uploaded}\n\n"
            f"**Missing Documents ({len(missing)})**\n{miss_text}"
        )
        return answer, citations

    # 5. Tasks & pending CA reviews
    if any(k in ql for k in ("task", "todo", "pending work", "my review", "deadline")):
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

    # 6. Exact invoice discrepancy questions ("which invoices require attention")
    if any(k in ql for k in ("attention", "discrepanc", "mismatch", "exception", "which invoice", "reconcile result")):
        return format_markdown_summary(ctx, evidence), citations

    # 7. Curated CA360 Project Training Benchmark Match (SAMAM-style trained Q&A!)
    trained = match_trained_qa(q)
    if trained:
        text = trained["expected_answer_ta"] if is_ta else trained["expected_answer_en"]
        if trained["category"] != "greeting":
            text += f"\n\n_Active Client Context: **{c['name']} ({c['period']})** — Monthly checklist completion {c['checklist_completion']}, {len(evidence)} open finding(s)._"
        return text, citations

    # 8. General summary + helpful suggestions for unrecognized queries
    if evidence:
        return format_markdown_summary(ctx, evidence), citations

    return (
        f"**Ask CA360 — {c['name']} ({c['period']})**\n\n"
        f"I didn't find an exact discrepancy record for \"{q}\", and no open mismatches are currently saved for **{c['name']}**.\n\n"
        "**You can ask me about:**\n"
        "- **This Project**: _\"What is CA360 AI?\"_, _\"Explain the tech stack\"_, _\"Explain Scenario A/B/C\"_\n"
        "- **GST & Docs**: _\"Which invoices require attention?\"_, _\"Which documents are missing?\"_, _\"How does 4-layer duplicate detection work?\"_\n"
        "- **Regulations & Voice**: _\"How does IMS affect GSTR-3B ITC claims?\"_, _\"Draft a client follow-up\"_",
        citations,
    )


def build_gemini_prompt(
    question: str,
    ctx: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
) -> str:
    """Build rich system + trained Q&A + live workspace RAG prompt for Gemini."""
    from app.ai.prompts import ASK_CA360_SYSTEM_PROMPT

    trained = match_trained_qa(question)
    trained_block = ""
    if trained:
        trained_block = (
            f"\n[EXACT TRAINED CA360 PROJECT KNOWLEDGE FOR THIS QUERY]\n"
            f"Topic: {trained['title']}\n"
            f"English Reference: {trained['expected_answer_en']}\n"
            f"Tamil Reference: {trained['expected_answer_ta']}\n"
        )

    hist_lines = ""
    if history:
        trimmed = history[-6:]
        hist_lines = "\nRecent Conversation:\n" + "\n".join(
            f"- {h.get('role', 'user').upper()}: {str(h.get('text', ''))[:300]}" for h in trimmed
        )

    return (
        f"{ASK_CA360_SYSTEM_PROMPT}\n\n"
        f"Support English, Tamil, and Tanglish naturally, matching the user's language.\n"
        f"Project Knowledge JSON: {json.dumps(CA360_PROJECT_KNOWLEDGE)}\n"
        f"{trained_block}"
        f"Active Client & Workspace Evidence JSON: {json.dumps(ctx)}"
        f"{hist_lines}\n\n"
        f"User Question: {question}"
    )
