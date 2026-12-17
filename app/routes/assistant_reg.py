"""AI Assistant gateway, regulatory intelligence, and orchestrator routes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.ai.llm import call_ai_gateway
from app.ai.orchestrator import answer_ca_question, run_orchestrator_workflow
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
    evidence = _collect_client_evidence(body.client_id, target_period)
    allowed_ids = [e["finding_id"] for e in evidence]

    gateway_payload = {
        "client_id": body.client_id,
        "period": target_period,
        "question": body.question,
        "evidence": evidence,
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
            "review_required": True,
            "mode": "live_ai",
            "ai_service_used": True,
        }

    # Honest deterministic fallback strictly from client evidence (never pretends to be live AI)
    if not evidence:
        missing = db.get_missing_documents_summary(body.client_id, period=target_period)
        if missing.get("missing_documents"):
            answer = (
                f"No reconciliation discrepancies are recorded for {client['name']} ({target_period}), "
                f"but {len(missing['missing_documents'])} required document(s) remain missing: "
                f"{', '.join(missing['missing_documents'])}."
            )
        else:
            answer = (
                f"No open discrepancies or missing records were found in workspace evidence for "
                f"{client['name']} ({target_period})."
            )
    else:
        lines = []
        for ev in evidence[:5]:
            lines.append(
                f"{ev['invoice_id'] or ev['finding_id']} ({ev['status']}): "
                f"Books={ev['books_value']}, GSTR-2B={ev['gstr2b_value']}"
            )
        answer = (
            f"Deterministic evidence summary for {client['name']} ({target_period}) "
            f"[{len(evidence)} item(s) requiring CA attention]: " + "; ".join(lines)
        )

    return {
        "answer": answer,
        "citations": [],
        "evidence_ids": allowed_ids,
        "review_required": True,
        "mode": "deterministic_fallback",
        "ai_service_used": False,
        "ai_service_status": status,
    }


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
