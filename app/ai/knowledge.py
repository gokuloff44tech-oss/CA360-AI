"""Project, trained Q&A, workspace, and regulatory knowledge grounding for Ask CA360."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

from app.database import db
from app.rag.retrieval import retrieve_provisions

try:
    from zoneinfo import ZoneInfo

    IST_TZ = ZoneInfo("Asia/Kolkata")
except Exception:
    IST_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def format_ist_timestamp(raw: Optional[str]) -> str:
    text = (raw or "").strip()
    if not text:
        return "—"
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST_TZ).strftime("%d %b %Y, %I:%M %p IST")
    except Exception:
        return text


def format_indian_period(period: Optional[str], financial_year: Optional[str] = None) -> str:
    p = (period or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})$", p)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        month_name = datetime(year, max(1, min(12, month)), 1).strftime("%B")
        fy = financial_year or (f"{year}-{str(year + 1)[-2:]}" if month >= 4 else f"{year - 1}-{str(year)[-2:]}")
        return f"{month_name} {year} (FY {fy})"
    if financial_year and p and f"FY {financial_year}" not in p:
        return f"{p} (FY {financial_year})"
    return p or (f"FY {financial_year}" if financial_year else "—")


def period_matches(candidate: Optional[str], target: Optional[str], _fy: Optional[str] = None) -> bool:
    a = re.sub(r"\s+", " ", (candidate or "").strip().lower())
    b = re.sub(r"\s+", " ", (target or "").strip().lower())
    return bool(a and b and (a == b or a in b or b in a))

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


def match_custom_knowledge(question: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Score real-time SQLite jarvis_knowledge entries (firm-wide + client-scoped) against question."""
    ql = (question or "").strip().lower()
    if not ql:
        return []
    q_tokens = {w for w in re.findall(r"[a-z0-9\-\u0B80-\u0BFF]+", ql) if len(w) >= 3}
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for entry in db.list_jarvis_knowledge(client_id=client_id, include_firm=True):
        score = 0
        title_l = (entry.get("title") or "").lower()
        content_l = (entry.get("content") or "").lower()
        for kw in entry.get("keywords") or []:
            kw_l = str(kw).lower().strip()
            if kw_l and kw_l in ql:
                score += 6
        title_tokens = {w for w in re.findall(r"[a-z0-9\-\u0B80-\u0BFF]+", title_l) if len(w) >= 3}
        score += len(q_tokens.intersection(title_tokens)) * 3
        content_tokens = {w for w in re.findall(r"[a-z0-9\-\u0B80-\u0BFF]+", content_l) if len(w) >= 3}
        overlap = len(q_tokens.intersection(content_tokens))
        if overlap >= 2:
            score += overlap
        if score >= 3:
            scored.append((score, entry))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in scored[:3]]


def build_firm_live_pulse() -> Dict[str, Any]:
    """Return real-time cross-client firm snapshot clearly isolated from active client records."""
    stats = db.get_jarvis_live_stats()
    clients = db.list_clients(include_archived=False)
    client_summaries: List[Dict[str, Any]] = []
    for cl in clients:
        recs = db.list_reconciliation_runs(client_id=cl["id"])
        latest = recs[0] if recs else None
        exc = latest.get("exception_count", 0) if latest else 0
        client_summaries.append(
            {
                "id": cl["id"],
                "name": cl["name"],
                "status": cl["status"],
                "readiness_score": cl.get("readiness_score", 0),
                "open_exceptions": exc,
                "pending_docs": len(cl.get("pending_docs") or []),
                "next_deadline": cl.get("next_deadline", ""),
                "period": format_indian_period(cl.get("financial_period"), cl.get("financial_year")),
            }
        )
    client_summaries.sort(key=lambda c: (-c["open_exceptions"], c["readiness_score"]))
    recent_logs = db.list_activity_logs(limit=6)
    return {
        **stats,
        "clients_overview": client_summaries,
        "recent_firm_activity": [
            {
                "action": lg.get("action"),
                "client_id": lg.get("client_id"),
                "outcome": lg.get("outcome"),
                "detail": lg.get("detail") or "",
                "at_ist": format_ist_timestamp(lg.get("timestamp")),
            }
            for lg in recent_logs
        ],
    }


def build_workspace_context(
    client_id: str,
    period: str,
    evidence: List[Dict[str, Any]],
    attached_document_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble strictly client-scoped database facts plus firm-wide live pulse for CA360 Jarvis."""
    client = db.get_client(client_id)
    docs = db.list_documents(client_id=client_id, period=period)
    missing = db.get_missing_documents_summary(client_id, period=period)
    tasks = db.list_tasks(client_id=client_id)
    reviews = db.list_reviews(client_id=client_id)
    approvals = db.list_approvals(client_id=client_id)
    recs = db.list_reconciliation_runs(client_id=client_id, period=period)
    latest_rec = recs[0] if recs else None
    notes_fn = getattr(db, "list_reviewer_notes", None)
    notes = notes_fn(client_id=client_id)[:6] if callable(notes_fn) else []
    client_activity = db.list_activity_logs(client_id=client_id, limit=6)
    custom_entries = db.list_jarvis_knowledge(client_id=client_id, include_firm=True)[:10]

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

    now_iso = utc_now_iso()
    return {
        "server_time_ist": format_ist_timestamp(now_iso),
        "server_date": datetime.now(IST_TZ).strftime("%Y-%m-%d"),
        "project": CA360_PROJECT_KNOWLEDGE,
        "attached_document": attached_doc_info,
        "client": {
            "id": client_id,
            "name": client["name"] if client else client_id,
            "business_type": client.get("business_type", "") if client else "",
            "state": client.get("state", "") if client else "",
            "gstin": client.get("gstin", "") if client else "",
            "engagement_type": client.get("engagement_type", "") if client else "",
            "staff": client.get("staff", "") if client else "",
            "filing_type": client.get("filing_type", "") if client else "",
            "readiness_score": missing.get("readiness_pct"),
            "checklist_completion": (f"{missing['readiness_pct']}%" if "readiness_pct" in missing else "Not configured"),
            "period": format_indian_period(period, client.get("financial_year") if client else None),
            "raw_period": period,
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
        "reviewer_notes": [
            {"invoice_id": n.get("invoice_id") or "", "author": n.get("author"), "note": n.get("note_text"), "at_ist": format_ist_timestamp(n.get("created_at"))}
            for n in notes
        ],
        "recent_activity": [
            {"action": lg.get("action"), "outcome": lg.get("outcome"), "detail": lg.get("detail") or "", "at_ist": format_ist_timestamp(lg.get("timestamp"))}
            for lg in client_activity
        ],
        "custom_knowledge": [
            {"id": k["id"], "scope": k["scope"], "category": k["category"], "title": k["title"], "content": k["content"]}
            for k in custom_entries
        ],
        "firm_live_pulse": build_firm_live_pulse(),
        "pending_reviews": len([r for r in reviews if r["status"] == "PENDING_REVIEW"])
        + len([a for a in approvals if a["status"] == "Pending CA Approval"]),
    }


def _ist_greeting() -> str:
    hour = datetime.now(IST_TZ).hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def format_jarvis_briefing(ctx: Dict[str, Any], evidence: List[Dict[str, Any]]) -> str:
    """Build real-time executive CA360 Jarvis briefing strictly from live SQLite records."""
    pulse = ctx.get("firm_live_pulse") or {}
    c = ctx["client"]
    rec = ctx["reconciliation"]
    missing = ctx["documents"]["missing_documents"]
    clients_ov = pulse.get("clients_overview") or []

    attention_lines = "\n".join(
        f"  - **{cl['name']}** ({cl['period']}): Readiness **{cl['readiness_score']}%**, "
        f"**{cl['open_exceptions']}** exception(s), **{cl['pending_docs']}** pending doc(s), Due `{cl['next_deadline']}`"
        for cl in clients_ov[:5]
    ) or "  - No active clients recorded."

    active_exc = (
        f"Books INR {rec['books_total']} vs GSTR-2B INR {rec['gstr2b_total']} "
        f"({rec['matched_count']} matched, {len(evidence)} exception(s))"
        if rec.get("available")
        else f"{len(evidence)} open finding(s)"
    )

    recent_act = "\n".join(
        f"  - `{lg['at_ist']}` — **{lg['action']}** ({lg['outcome']}): {lg['detail']}"
        for lg in (pulse.get("recent_firm_activity") or [])[:4]
    ) or "  - No recent activity logged yet."

    return (
        f"**{_ist_greeting()}. Here is your live CA360 Jarvis briefing** (`{ctx.get('server_time_ist', '')}`)\n\n"
        f"**Firm-Wide Live Pulse**\n"
        f"- **Active Clients**: {pulse.get('active_clients', 0)} • **Open Findings**: {pulse.get('open_findings', 0)} • "
        f"**Pending CA Reviews**: {pulse.get('pending_reviews', 0)}\n"
        f"- **Open Tasks**: {pulse.get('open_tasks', 0)} (**{pulse.get('overdue_tasks', 0)}** overdue) • "
        f"**Trained Jarvis Rules**: {pulse.get('trained_rules', 0)}\n\n"
        f"**Clients Ranked by Attention**\n{attention_lines}\n\n"
        f"**Active Client Focus — {c['name']} ({c['period']})**\n"
        f"- **Reconciliation**: {active_exc}\n"
        f"- **Missing Docs**: {', '.join(missing) if missing else 'None missing'}\n\n"
        f"**Latest Activity Log**\n{recent_act}\n\n"
        "_Tip: Say \"Create a follow-up task for INV-002\" or \"Queue a review draft for INV-003\" — all actions stay safe & require CA approval._"
    )


def detect_and_execute_jarvis_action(
    question: str,
    client_id: str,
    period: str,
    evidence: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Execute safe, idempotent Human-in-the-Loop actions requested via natural language/voice."""
    ql = (question or "").strip().lower()
    if not ql:
        return None
    inv_match = re.search(r"(inv[-_]?\d+)", ql)
    inv_token = inv_match.group(1).upper().replace("_", "-") if inv_match else None
    matched_ev = next(
        (ev for ev in evidence if inv_token and (ev.get("invoice_id") or "").upper() == inv_token),
        None,
    )

    # Action 1: Create idempotent follow-up task
    wants_task = any(
        phrase in ql
        for phrase in ("create task", "create a task", "create follow-up", "create a follow-up", "add task", "add a task", "make a task", "remind supplier")
    )
    if wants_task and inv_token:
        client = db.get_client(client_id)
        client_name = client["name"] if client else client_id
        status_label = matched_ev["status"] if matched_ev else "FOLLOW_UP"
        finding_id = matched_ev["finding_id"] if matched_ev else None
        due_date = (client.get("next_deadline") if client else None) or datetime.now(IST_TZ).strftime("%Y-%m-%d")
        task_payload = {
            "id": f"t-{uuid.uuid4().hex[:8]}",
            "client_id": client_id,
            "title": f"Follow up: {inv_token} — {status_label}",
            "description": (
                f"Created via CA360 Jarvis for {client_name} ({period}). "
                + (f"Evidence: Books INR {matched_ev['books_value']} vs GSTR-2B INR {matched_ev['gstr2b_value'] or 'Missing'}." if matched_ev else "Supplier verification requested.")
            ),
            "assignee": (client.get("staff") if client else None) or "Priya Raghavan",
            "due_date": due_date,
            "priority": "HIGH",
            "related_finding_id": finding_id,
            "status": "TO_DO",
        }
        saved, created = db.create_task_idempotent(task_payload)
        db.add_audit_log(
            client_id=client_id,
            agent_name="CA360 Jarvis",
            action="JARVIS_TASK_CREATED" if created else "JARVIS_TASK_DEDUPED",
            permission_check="CREATED" if created else "ALREADY_EXISTS",
            detail=f"{saved['title']} ({inv_token})",
            related_record_id=saved["id"],
        )
        return {
            "type": "task_created" if created else "task_exists",
            "id": saved["id"],
            "title": saved["title"],
            "status": saved["status"],
            "route": "/app/tasks",
            "label": "Open Task" if not created else "View Task",
            "message": (
                f"Follow-up task created successfully: **{saved['title']}** (ID: `{saved['id']}`)."
                if created
                else f"A follow-up task already exists for this finding: **{saved['title']}** (ID: `{saved['id']}`)."
            ),
        }

    # Action 2: Queue CA review draft (always PENDING_REVIEW — never auto-approved or filed)
    wants_review = any(
        phrase in ql
        for phrase in ("queue review", "queue a review", "submit for review", "ca review draft", "draft review", "send to review", "add to review")
    )
    if wants_review and inv_token:
        client = db.get_client(client_id)
        finding_id = matched_ev["finding_id"] if matched_ev else None
        status_label = matched_ev["status"] if matched_ev else "VERIFICATION_REQUIRED"
        review = db.create_review(
            {
                "client_id": client_id,
                "finding_id": finding_id,
                "period": period,
                "category": status_label,
                "evidence": (
                    f"{inv_token}: Books INR {matched_ev['books_value']} vs GSTR-2B INR {matched_ev['gstr2b_value'] or 'Missing'}"
                    if matched_ev
                    else f"{inv_token} flagged for review"
                ),
                "proposed_action": f"Request supplier invoice & GSTR-1 verification for {inv_token}",
                "draft_content": (
                    f"Dear {client['name'] if client else client_id} Team, please verify invoice {inv_token} "
                    f"({period}) and share the supporting tax invoice copy. [Queued by CA360 Jarvis — Pending Partner CA Approval]"
                ),
                "reviewer_comment": "",
                "updated_by": "CA360 Jarvis (Draft)",
            }
        )
        db.add_audit_log(
            client_id=client_id,
            agent_name="CA360 Jarvis",
            action="JARVIS_REVIEW_QUEUED",
            permission_check="PENDING_REVIEW",
            detail=f"Queued review draft for {inv_token}",
            related_record_id=review["id"],
        )
        return {
            "type": "review_queued",
            "id": review["id"],
            "title": f"Review draft: {inv_token}",
            "status": "PENDING_REVIEW",
            "route": "/app/approvals",
            "label": "Open Review Queue",
            "message": (
                f"Queued CA review draft for **{inv_token}** (ID: `{review['id']}`, Status: `PENDING_REVIEW`). "
                "Nothing was approved or sent automatically."
            ),
        }
    return None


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

    # 2b. Custom SQLite Jarvis Knowledge Base entries (taught by the CA in real time!)
    custom_matches = match_custom_knowledge(q, client_id=c["id"])
    if custom_matches:
        top = custom_matches[0]
        scope_tag = "Firm SOP" if top["scope"] == "firm" else f"Client Rule ({c['name']})"
        return (
            f"**{top['title']}** _({scope_tag} • {top['category'].upper()})_\n\n"
            f"{top['content']}\n\n"
            f"_Trained in CA360 Jarvis memory by {top['created_by']}. Active client: {c['name']} ({c['period']})._",
            citations,
        )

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

    # 7. Real-time Jarvis morning/evening firm briefing & activity pulse
    if any(
        k in ql
        for k in (
            "morning briefing",
            "evening briefing",
            "daily briefing",
            "jarvis briefing",
            "live briefing",
            "firm status",
            "live status",
            "which clients need attention",
            "all clients",
            "activity log",
            "recent activity",
            "what happened today",
        )
    ):
        return format_jarvis_briefing(ctx, evidence), citations

    # 8. Reviewer notes lookup
    if any(k in ql for k in ("reviewer note", "notes on", "my notes", "saved note")):
        notes = ctx.get("reviewer_notes") or []
        if notes:
            note_lines = "\n".join(
                f"- `{n['at_ist']}` **{n['invoice_id'] or 'General'}** ({n['author']}): {n['note']}"
                for n in notes
            )
            return f"**Saved Reviewer Notes — {c['name']}**\n\n{note_lines}", citations
        return f"No saved reviewer notes found yet for **{c['name']}**.", citations

    # 9. Curated CA360 Project Training Benchmark Match (SAMAM-style trained Q&A!)
    trained = match_trained_qa(q)
    if trained:
        text = trained["expected_answer_ta"] if is_ta else trained["expected_answer_en"]
        if trained["category"] != "greeting":
            text += f"\n\n_Active Client Context: **{c['name']} ({c['period']})** — Monthly checklist completion {c['checklist_completion']}, {len(evidence)} open finding(s)._"
        return text, citations

    # 11. General summary + helpful suggestions for unrecognized queries
    if evidence:
        return format_markdown_summary(ctx, evidence), citations

    return (
        f"**CA360 Jarvis — {c['name']} ({c['period']})**\n\n"
        f"I didn't find an exact discrepancy record for \"{q}\", and no open mismatches are currently saved for **{c['name']}**.\n\n"
        "**You can ask or command me:**\n"
        "- **Real-Time Briefing**: _\"Give me my CA morning briefing\"_, _\"Which clients need attention?\"_\n"
        "- **Actions (CA-controlled)**: _\"Create a follow-up task for INV-002\"_, _\"Queue a review draft for INV-003\"_\n"
        "- **GST & Docs**: _\"Which invoices require attention?\"_, _\"Which documents are missing?\"_, _\"Show reviewer notes\"_\n"
        "- **Regulations**: _\"How does IMS affect GSTR-3B ITC claims?\"_",
        citations,
    )


def build_gemini_prompt(
    question: str,
    ctx: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
    executed_action: Optional[Dict[str, Any]] = None,
) -> str:
    """Build rich system + real-time DB + firm pulse + custom Jarvis knowledge prompt for Gemini."""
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

    custom_matches = match_custom_knowledge(question, client_id=(ctx.get("client") or {}).get("id"))
    custom_block = ""
    if custom_matches:
        custom_block = "\n[CUSTOM CA FIRM RULES / JARVIS MEMORY MATCHING THIS QUERY]\n" + json.dumps(custom_matches)

    action_block = ""
    if executed_action:
        action_block = f"\n[ACTION JUST EXECUTED SAFELY IN DATABASE]\n{json.dumps(executed_action)}\n"

    reg_block = ""
    if _should_check_regulations(question):
        reg = retrieve_provisions(question=question, tax_year="TY 2026-27")
        reg_block = f"\n[VERIFIED REGULATORY SEARCH RESULT]\n{json.dumps(reg)}\n"

    hist_lines = ""
    if history:
        trimmed = history[-8:]
        hist_lines = "\nRecent Conversation:\n" + "\n".join(
            f"- {h.get('role', 'user').upper()}: {str(h.get('text', ''))[:320]}" for h in trimmed
        )

    return (
        f"{ASK_CA360_SYSTEM_PROMPT}\n\n"
        f"Current IST Timestamp: {ctx.get('server_time_ist', '')} (Date: {ctx.get('server_date', '')})\n"
        f"Support English, Tamil, and Tanglish naturally, matching the user's language.\n"
        f"Project Knowledge JSON: {json.dumps(CA360_PROJECT_KNOWLEDGE)}\n"
        f"{trained_block}"
        f"{custom_block}"
        f"{action_block}"
        f"{reg_block}"
        f"[ACTIVE CLIENT & REAL-TIME WORKSPACE EVIDENCE JSON]\n{json.dumps(ctx)}"
        f"{hist_lines}\n\n"
        f"User Question: {question}"
    )
