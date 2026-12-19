"""AI Assistant gateway, regulatory intelligence, and orchestrator routes."""

from __future__ import annotations

import json
from pathlib import Path
from decimal import Decimal
from typing import Any, Dict, List, Optional
import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from app.ai.knowledge import (
    build_gemini_prompt,
    build_workspace_context,
    compose_grounded_reply,
    detect_and_execute_jarvis_action,
    format_jarvis_briefing,
)
from app.ai.llm import (
    call_ai_gateway,
    generate_gemini_response,
    is_elevenlabs_configured,
    is_gemini_configured,
    synthesize_elevenlabs_speech,
    test_elevenlabs_key,
    test_gemini_key,
)
from app.ai.orchestrator import answer_ca_question, run_orchestrator_workflow
from app.ai.prompts import ASK_CA360_SYSTEM_PROMPT
from app.database import db
from app.rag.ingestion import ingest_regulatory_update, list_regulatory_updates
from app.rag.retrieval import retrieve_provisions

router = APIRouter()


def _strip_non_empty(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


class QARequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    tax_year: str = "TY 2026-27"
    client_id: Optional[str] = None
    as_of_date: Optional[str] = None

    @field_validator("question")
    @classmethod
    def _validate_question(cls, v: str) -> str:
        return _strip_non_empty(v, "question")


class AssistantChatRequest(BaseModel):
    client_id: str = Field(min_length=1)
    period: Optional[str] = None
    question: str = Field(min_length=1, max_length=2000)
    history: List[Dict[str, str]] = []
    attached_document_id: Optional[str] = None

    @field_validator("question", "client_id")
    @classmethod
    def _validate_non_empty(cls, v: str, info) -> str:
        return _strip_non_empty(v, info.field_name)


class AssistantSummarizeRequest(BaseModel):
    client_id: str = Field(min_length=1)
    period: Optional[str] = None


class AssistantFollowupRequest(BaseModel):
    client_id: str = Field(min_length=1)
    period: Optional[str] = None
    finding_ids: List[str] = []


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    tax_year: str = "TY 2026-27"


class AssistantTTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    voice_id: Optional[str] = None


class AssistantKeyTestRequest(BaseModel):
    api_key: str = Field(min_length=1, max_length=300)


class AssistantConfigureRequest(BaseModel):
    gemini_api_key: Optional[str] = None
    elevenlabs_api_key: Optional[str] = None
    elevenlabs_voice_id: Optional[str] = None


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def _upsert_local_env(updates: Dict[str, str]) -> None:
    """Safely update local gitignored .env without touching versioned files."""
    env_path = ENV_FILE
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    seen = set()
    out: List[str] = []
    for line in lines:
        if "=" in line and not line.strip().startswith("#"):
            key = line.split("=", 1)[0].strip()
            if key in updates:
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)
    for k, v in updates.items():
        if k not in seen:
            out.append(f"{k}={v}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


class OrchestratorRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    client_id: Optional[str] = None
    tax_year: Optional[str] = None

    @field_validator("instruction")
    @classmethod
    def _validate_instruction(cls, v: str) -> str:
        return _strip_non_empty(v, "instruction")


class RegulatoryIngestRequest(BaseModel):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    document_type: str = Field(min_length=1)
    title: str = Field(min_length=1)
    tax_year: str = "TY 2026-27"
    issue_date: str = Field(min_length=1)
    effective_from: str = Field(min_length=1)
    effective_to: Optional[str] = None
    provision: str = Field(min_length=1)
    passage: str = Field(min_length=1)
    caveat: str = ""
    keywords: list[str] = []
    affected_workflow: str = "General Compliance"
    impacted_clients: int = 1
    url: str = "https://taxinformation.cbic.gov.in/"


def _collect_client_evidence(client_id: str, period: str) -> List[Dict[str, Any]]:
    recs = db.list_reconciliation_runs(client_id=client_id, period=period)
    if not recs:
        raise HTTPException(409, "Run reconciliation for this client and period first.")
    latest = recs[0]
    findings = db.list_findings(client_id=client_id, period=period, run_id=latest["id"])
    if len(findings) > 25:
        raise HTTPException(422, "More than 25 findings. Inspect the full reconciliation report.")
    if findings:
        return [
            {
                "finding_id": f["finding_id"],
                "invoice_id": f["invoice_id"],
                "status": f["category"],
                "books_value": f["original_value"],
                "gstr2b_value": f["compared_value"],
                "difference": None
                if f["original_value"] is None or f["compared_value"] is None
                else f"{abs(Decimal(str(f['original_value'])) - Decimal(str(f['compared_value']))):.2f}",
                "explanation": f["explanation"],
            }
            for f in findings[:25]
        ]

    if not latest["exception_count"]:
        return []
    evidence: List[Dict[str, Any]] = []
    if recs:
        for idx, row in enumerate(recs[0].get("rows", []), start=1):
            if row.get("status") != "Matched":
                evidence.append(
                    {
                        "finding_id": f"F-{idx:03d}",
                        "invoice_id": row.get("invoice_no"),
                        "status": row.get("status"),
                        "books_value": f"{row['books']:.2f}" if row.get("books") is not None else None,
                        "gstr2b_value": f"{row['gstr_2b']:.2f}" if row.get("gstr_2b") is not None else None,
                        "difference": f"{row['difference']:.2f}" if row.get("gstr_2b") is not None else None,
                    }
                )
    if not evidence or len(evidence) > 25:
        raise HTTPException(409, "Use the reconciliation report for these exceptions.")
    return evidence


@router.post("/api/assistant/chat")
def assistant_chat(body: AssistantChatRequest):
    db.ensure_initialized()
    client = db.get_client(body.client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    target_period = body.period or client["financial_period"]
    if body.attached_document_id:
        doc = db.get_document(body.attached_document_id)
        if not doc or doc["client_id"] != body.client_id or doc["period"] != target_period:
            raise HTTPException(404, "Attachment unavailable in this workspace.")
        evidence = []
    else:
        evidence = _collect_client_evidence(body.client_id, target_period)
    allowed_ids = [e["finding_id"] for e in evidence]
    executed_action = detect_and_execute_jarvis_action(body.question, body.client_id, target_period, evidence)
    ctx = build_workspace_context(
        body.client_id,
        target_period,
        evidence,
        attached_document_id=body.attached_document_id,
    )

    gateway_payload = {
        "client_id": body.client_id,
        "period": target_period,
        "question": body.question,
        "evidence": evidence,
        "context": ctx,
        "executed_action": executed_action,
        "history": body.history[-8:],
    }
    ai_resp, status = call_ai_gateway("/chat", gateway_payload) if evidence else (None, "no_findings")
    if status == "live_ai" and ai_resp and str(ai_resp.get("answer") or "").strip():
        returned_ids = ai_resp.get("evidence_ids")
        if not isinstance(returned_ids, list) or any(eid not in allowed_ids for eid in returned_ids) or len(set(returned_ids)) != len(returned_ids):
            raise HTTPException(502, "Unverified evidence references.")
        if not returned_ids:
            return {"answer": "Insufficient verified evidence. Request CA review.",
                    "citations": [], "evidence_ids": [], "review_required": True, "mode": "abstained", "ai_service_used": True}
        return {
            "answer": str(ai_resp["answer"]).strip(),
            "citations": ai_resp.get("citations") or [],
            "evidence_ids": returned_ids,
            "executed_action": executed_action,
            "review_required": True,
            "mode": "live_ai",
            "ai_service_used": True,
        }

    gemini_prompt = build_gemini_prompt(
        body.question,
        ctx,
        history=body.history,
        executed_action=executed_action,
    )
    gemini_answer = generate_gemini_response(gemini_prompt, ASK_CA360_SYSTEM_PROMPT)
    if gemini_answer:
        return {
            "answer": gemini_answer,
            "citations": [],
            "evidence_ids": allowed_ids,
            "executed_action": executed_action,
            "review_required": True,
            "mode": "live_gemini",
        }

    # Rich deterministic workspace & project RAG answer (never pretends to be live AI)
    if executed_action:
        answer = (
            f"**CA360 Jarvis Action Executed**\n\n"
            f"{executed_action['message']}\n\n"
            "_All actions remain subject to Chartered Accountant oversight. No filings or emails were sent automatically._"
        )
        citations: List[Dict[str, Any]] = []
    else:
        answer, citations = compose_grounded_reply(body.question, ctx, evidence)

    return {
        "answer": answer,
        "citations": citations,
        "evidence_ids": allowed_ids,
        "executed_action": executed_action,
        "review_required": True,
        "mode": "deterministic_fallback",
        "ai_service_used": False,
        "ai_service_status": status,
    }


class JarvisKnowledgeCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=5, max_length=4000)
    category: str = Field(default="sop", max_length=64)
    keywords: List[str] = []
    scope: str = "firm"
    client_id: Optional[str] = None
    created_by: str = Field(default="Partner CA", max_length=128)

    @field_validator("title", "content")
    @classmethod
    def _strip_req(cls, v: str, info) -> str:
        return _strip_non_empty(v, info.field_name)


@router.get("/api/assistant/briefing")
def assistant_briefing(client_id: Optional[str] = None, period: Optional[str] = None):
    """Return real-time firm-wide + active client CA Jarvis briefing from live SQLite records."""
    db.ensure_initialized()
    clients = db.list_clients(include_archived=False)
    active = db.get_client(client_id) if client_id else (clients[0] if clients else None)
    if not active:
        raise HTTPException(status_code=404, detail="No active client found")
    target_period = period or active["financial_period"]
    evidence = _collect_client_evidence(active["id"], target_period)
    ctx = build_workspace_context(active["id"], target_period, evidence)
    return {
        "briefing": format_jarvis_briefing(ctx, evidence),
        "server_time_ist": ctx["server_time_ist"],
        "pulse": ctx["firm_live_pulse"],
        "client": ctx["client"],
        "evidence_ids": [e["finding_id"] for e in evidence],
    }


@router.get("/api/assistant/knowledge")
def list_assistant_knowledge(client_id: Optional[str] = None):
    """List custom trained Jarvis knowledge entries plus live database training stats."""
    db.ensure_initialized()
    entries = db.list_jarvis_knowledge(client_id=client_id, include_firm=True)
    return {
        "entries": entries,
        "stats": db.get_jarvis_live_stats(),
    }


@router.post("/api/assistant/knowledge")
def create_assistant_knowledge(body: JarvisKnowledgeCreateRequest):
    """Teach CA360 Jarvis a new real-time firm SOP, GST rule, or client note."""
    db.ensure_initialized()
    if body.scope == "client" and body.client_id and not db.get_client(body.client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    entry = db.add_jarvis_knowledge(
        title=body.title,
        content=body.content,
        category=body.category,
        keywords=body.keywords,
        scope=body.scope,
        client_id=body.client_id,
        created_by=body.created_by,
    )
    return {"entry": entry, "stats": db.get_jarvis_live_stats()}


@router.delete("/api/assistant/knowledge/{knowledge_id}")
def delete_assistant_knowledge(knowledge_id: str):
    """Remove a custom trained Jarvis knowledge entry."""
    db.ensure_initialized()
    deleted = db.delete_jarvis_knowledge(knowledge_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Knowledge entry not found")
    return {"deleted": True, "id": knowledge_id, "stats": db.get_jarvis_live_stats()}


@router.post("/api/assistant/summarize")
def assistant_summarize(body: AssistantSummarizeRequest):
    db.ensure_initialized()
    client = db.get_client(body.client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    target_period = body.period or client["financial_period"]
    evidence = _collect_client_evidence(body.client_id, target_period)
    ai_resp, status = call_ai_gateway(
        "/summarize",
        {"client_id": body.client_id, "period": target_period, "evidence": evidence},
    )
    if status == "live_ai" and ai_resp and str(ai_resp.get("summary") or ai_resp.get("answer") or "").strip():
        refs = ai_resp.get("evidence_ids")
        expected = [e["finding_id"] for e in evidence]
        if not expected or not isinstance(refs, list) or len(refs) != len(expected) or any(ref not in refs for ref in expected):
            raise HTTPException(502, "Incomplete or invalid evidence references.")
        return {
            "summary": str(ai_resp.get("summary") or ai_resp.get("answer")).strip(),
            "evidence_ids": [e["finding_id"] for e in evidence],
            "review_required": True,
            "mode": "live_ai",
            "ai_service_used": True,
        }
    gemini_summ = generate_gemini_response(
        f"{ASK_CA360_SYSTEM_PROMPT}\n\nSummarize client {client['name']} ({target_period}, readiness {client['readiness_score']}%) using ONLY this evidence JSON: {json.dumps(evidence)}"
    )
    if gemini_summ:
        return {
            "summary": gemini_summ,
            "evidence_ids": [e["finding_id"] for e in evidence],
            "review_required": True,
            "mode": "live_gemini",
        }
    return {
        "summary": (
            f"{client['name']} ({target_period}): Readiness {client['readiness_score']}%, "
            f"Status: {client['status']}, Evidence findings: {len(evidence)}."
        ),
        "evidence_ids": [e["finding_id"] for e in evidence],
        "review_required": True,
        "mode": "deterministic_fallback",
        "ai_service_used": False,
        "ai_service_status": status,
    }


@router.post("/api/assistant/followup")
def assistant_followup(body: AssistantFollowupRequest):
    db.ensure_initialized()
    client = db.get_client(body.client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    target_period = body.period or client["financial_period"]
    evidence = _collect_client_evidence(body.client_id, target_period)
    if body.finding_ids:
        requested = set(body.finding_ids)
        if not requested.issubset({e["finding_id"] for e in evidence}):
            raise HTTPException(422, "Unknown or stale finding selection.")
        evidence = [e for e in evidence if e["finding_id"] in requested]
    if not evidence:
        raise HTTPException(409, "No current findings to follow up.")
    ai_resp, status = call_ai_gateway(
        "/followup",
        {"client_id": body.client_id, "period": target_period, "evidence": evidence},
    )
    if status == "live_ai" and ai_resp and str(ai_resp.get("draft") or ai_resp.get("answer") or "").strip():
        refs = ai_resp.get("evidence_ids")
        expected = [e["finding_id"] for e in evidence]
        if not expected or not isinstance(refs, list) or len(refs) != len(expected) or any(ref not in refs for ref in expected):
            raise HTTPException(502, "Incomplete or invalid evidence references.")
        return {
            "draft": str(ai_resp.get("draft") or ai_resp.get("answer")).strip(),
            "evidence_ids": [e["finding_id"] for e in evidence],
            "review_required": True,
            "mode": "live_ai",
            "ai_service_used": True,
        }
    gemini_draft = generate_gemini_response(
        f"{ASK_CA360_SYSTEM_PROMPT}\n\nDraft a polite CA follow-up message for {client['name']} ({target_period}) requesting clarification strictly on: {json.dumps(evidence)}. Mark clearly as draft pending CA review."
    )
    if gemini_draft:
        return {
            "draft": gemini_draft,
            "evidence_ids": [e["finding_id"] for e in evidence],
            "review_required": True,
            "mode": "live_gemini",
        }
    items_desc = ", ".join(e["invoice_id"] or e["finding_id"] for e in evidence[:5]) or "pending checklist documents"
    return {
        "draft": (
            f"Dear {client['name']} Team, please share supporting invoice/GSTR-1 details for {target_period} "
            f"regarding: {items_desc}. [Draft pending CA review — not sent automatically.]"
        ),
        "evidence_ids": [e["finding_id"] for e in evidence],
        "review_required": True,
        "mode": "deterministic_fallback",
        "ai_service_used": False,
        "ai_service_status": status,
    }


@router.post("/api/assistant/tts")
def assistant_tts(body: AssistantTTSRequest):
    audio_bytes, status = synthesize_elevenlabs_speech(body.text, voice_id=body.voice_id)
    if audio_bytes:
        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={"X-CA360-TTS-Mode": status},
        )
    raise HTTPException(
        status_code=503,
        detail=f"ElevenLabs TTS unavailable ({status}); use browser speech fallback.",
    )


@router.post("/api/assistant/test-gemini")
def assistant_test_gemini(body: AssistantKeyTestRequest):
    ok, message = test_gemini_key(body.api_key)
    return {"success": ok, "message": message}


@router.post("/api/assistant/test-elevenlabs")
def assistant_test_elevenlabs(body: AssistantKeyTestRequest):
    ok, message = test_elevenlabs_key(body.api_key)
    return {"success": ok, "message": message}


@router.post("/api/assistant/configure")
def assistant_configure(body: AssistantConfigureRequest):
    updates: Dict[str, str] = {}
    if body.gemini_api_key is not None and body.gemini_api_key.strip():
        cleaned = body.gemini_api_key.strip()
        os.environ["GEMINI_API_KEY"] = cleaned
        updates["GEMINI_API_KEY"] = cleaned
    if body.elevenlabs_api_key is not None and body.elevenlabs_api_key.strip():
        cleaned_el = body.elevenlabs_api_key.strip()
        os.environ["ELEVENLABS_API_KEY"] = cleaned_el
        updates["ELEVENLABS_API_KEY"] = cleaned_el
    if body.elevenlabs_voice_id is not None and body.elevenlabs_voice_id.strip():
        cleaned_vid = body.elevenlabs_voice_id.strip()
        os.environ["ELEVENLABS_VOICE_ID"] = cleaned_vid
        updates["ELEVENLABS_VOICE_ID"] = cleaned_vid
    if updates:
        _upsert_local_env(updates)
    return {
        "gemini_configured": is_gemini_configured(),
        "elevenlabs_configured": is_elevenlabs_configured(),
        "elevenlabs_voice_id": os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL"),
    }


@router.post("/api/knowledge/search")
def knowledge_search(body: KnowledgeSearchRequest):
    db.ensure_initialized()
    res = retrieve_provisions(question=body.query, tax_year=body.tax_year)
    if res["abstained"]:
        return {
            "abstained": True,
            "message": "Insufficient verified regulatory evidence. Professional review is required.",
            "matches": [],
        }
    return {"abstained": False, "matches": res["matches"]}


@router.get("/api/regulations")
@router.get("/regulatory/updates")
@router.get("/api/regulatory/updates")
def get_regulatory_updates(source: Optional[str] = None):
    updates = list_regulatory_updates(source_filter=source)
    return {"updates": updates, "regulations": updates}


@router.post("/regulatory/ingest")
@router.post("/api/regulatory/ingest")
def ingest_update(req: RegulatoryIngestRequest):
    db.ensure_initialized()
    item = ingest_regulatory_update(req.model_dump())
    db.add_audit_log(
        "global",
        "Regulatory Research Agent",
        f"Ingested {req.document_type} ({req.source})",
        "PASSED (Official Source)",
        f"Effective from {req.effective_from}",
    )
    return {"ingested": item}


@router.post("/qa")
@router.post("/api/qa")
def ask_qa(req: QARequest):
    db.ensure_initialized()
    if req.client_id and not db.get_client(req.client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    return answer_ca_question(
        question=req.question,
        tax_year=req.tax_year,
        client_id=req.client_id,
        as_of_date=req.as_of_date,
    )


@router.post("/orchestrator/run")
@router.post("/api/orchestrator/run")
def orchestrate(req: OrchestratorRequest):
    db.ensure_initialized()
    res = run_orchestrator_workflow(
        instruction=req.instruction,
        client_id=req.client_id,
        tax_year=req.tax_year,
    )
    if "error" in res:
        raise HTTPException(status_code=404, detail=res["error"])
    return res
