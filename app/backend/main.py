"""FastAPI backend for CA360 AI — Regulatory Intelligence + Agentic CA Workspace."""

from __future__ import annotations

import io
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.accounting.reconciliation import reconcile_gst_records, run_demo_reconciliation
from app.ai.llm import is_gemini_configured
from app.ai.orchestrator import answer_ca_question, run_orchestrator_workflow
from app.backend.logging_config import setup_logging
from app.config import get_cors_origins, get_max_upload_bytes
from app.database import db
from app.documents.classifier import classify_document
from app.documents.extractor import ALLOWED_EXTENSIONS, TABULAR_EXTENSIONS, extract_document_data
from app.documents.validator import validate_document
from app.evaluation.benchmark import run_benchmark
from app.rag.ingestion import ingest_regulatory_update, list_regulatory_updates

logger = setup_logging()

VALID_TASK_PRIORITIES = {"Low", "Medium", "High", "Critical"}
VALID_TASK_STATUSES = {"Open", "In Progress", "Awaiting Approval", "Completed"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    db.init_db()
    logger.info("CA360 AI backend started cleanly.")
    yield


app = FastAPI(
    title="CA360 AI Backend",
    description="Regulatory Intelligence + Agentic CA Workspace API (HackNorth 2026)",
    version="1.0.0",
    lifespan=lifespan,
)

_cors_origins = get_cors_origins()
_allow_credentials = _cors_origins != ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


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


class OrchestratorRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    client_id: Optional[str] = None
    tax_year: Optional[str] = None

    @field_validator("instruction")
    @classmethod
    def _validate_instruction(cls, v: str) -> str:
        return _strip_non_empty(v, "instruction")


class ApprovalDecision(BaseModel):
    decision: str
    edited_content: Optional[str] = None
    reviewer: str = "Partner CA"

    @field_validator("reviewer")
    @classmethod
    def _validate_reviewer(cls, v: str) -> str:
        return _strip_non_empty(v, "reviewer")


class TaskCreateRequest(BaseModel):
    client_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=300)
    assignee: str = "Audit Staff"
    due_date: str = "2026-12-20"
    priority: Literal["Low", "Medium", "High", "Critical"] = "High"

    @field_validator("title", "client_id", "assignee")
    @classmethod
    def _validate_non_blank(cls, v: str, info) -> str:
        return _strip_non_empty(v, info.field_name)

    @field_validator("due_date")
    @classmethod
    def _validate_due_date(cls, v: str) -> str:
        cleaned = _strip_non_empty(v, "due_date")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
            raise ValueError("due_date must be formatted as YYYY-MM-DD.")
        return cleaned


class TaskUpdateRequest(BaseModel):
    status: Literal["Open", "In Progress", "Awaiting Approval", "Completed"]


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


def _validate_upload_basics(filename: Optional[str], content: bytes, allowed_exts: set[str]) -> str:
    safe_name = Path(filename or "").name or "uploaded_document"
    ext = Path(safe_name).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext or 'none'}'. Allowed: {', '.join(sorted(allowed_exts))}.",
        )
    if not content:
        raise HTTPException(status_code=400, detail=f"Uploaded file '{safe_name}' is empty.")
    max_bytes = get_max_upload_bytes()
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Uploaded file '{safe_name}' exceeds maximum size of {max_bytes // (1024 * 1024)} MB.",
        )
    return safe_name


def _validate_recon_file(filename: str, content: bytes, label: str) -> Dict[str, Any]:
    safe_name = _validate_upload_basics(filename, content, TABULAR_EXTENSIONS)
    extracted = extract_document_data(safe_name, content)
    if extracted.get("parse_error"):
        raise HTTPException(status_code=400, detail=f"Invalid {label}: {extracted['parse_error']}")
    if extracted.get("missing_columns"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {label} '{safe_name}': missing required column(s): {', '.join(extracted['missing_columns'])}.",
        )
    if not extracted.get("rows"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {label} '{safe_name}': contains zero accounting data rows.",
        )
    return extracted


@app.get("/")
def root():
    return {
        "service": "CA360 AI Backend",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/health")
@app.get("/api/health")
def health():
    db.ensure_initialized()
    return {
        "status": "ok",
        "service": "CA360 AI",
        "as_of": datetime.now().strftime("%Y-%m-%d"),
        "gemini_configured": is_gemini_configured(),
        "agents": [
            "CA360 Orchestrator",
            "Regulatory Research Agent",
            "CA Q&A Agent",
            "Document Intelligence Agent",
            "Finance & Readiness Agent",
            "Workflow & Report Agent",
        ],
    }


@app.get("/dashboard")
@app.get("/api/dashboard")
def get_dashboard(client_id: Optional[str] = None, period: Optional[str] = None):
    db.ensure_initialized()
    clients = db.list_clients()

    if client_id is not None:
        active_client = db.get_client(client_id)
        if not active_client:
            raise HTTPException(status_code=404, detail="Client not found")
        scope_cid: Optional[str] = client_id
        active_id = client_id
    else:
        active_id = db.get_active_client_id()
        active_client = db.get_client(active_id) or (clients[0] if clients else None)
        scope_cid = None

    target_period = period or (active_client["financial_period"] if active_client else None)
    updates = list_regulatory_updates()
    approvals = db.list_approvals(client_id=scope_cid)
    tasks = db.list_tasks(client_id=scope_cid)
    audit_logs = db.list_audit_logs(client_id=scope_cid, limit=15)
    reconciliations = db.list_reconciliation_runs(active_id, period=target_period)
    latest_rec = reconciliations[0] if reconciliations else None

    metric_clients = [active_client] if (scope_cid and active_client) else clients
    avg_readiness = round(sum(c["readiness_score"] for c in metric_clients) / len(metric_clients)) if metric_clients else 0
    pending_approvals = sum(1 for a in approvals if a["status"] == "Pending CA Approval")

    return {
        "active_client": active_client,
        "clients": clients,
        "regulatory_updates": updates,
        "approvals": approvals,
        "tasks": tasks,
        "audit_logs": audit_logs,
        "latest_reconciliation": latest_rec,
        "workflow_steps": [
            {"step": 1, "title": "Select Client", "status": "completed"},
            {"step": 2, "title": "Upload Documents", "status": "completed"},
            {"step": 3, "title": "Extract & Verify", "status": "completed"},
            {"step": 4, "title": "AI-Powered Investigation", "status": "active"},
            {"step": 5, "title": "Workflow Automation", "status": "pending"},
            {"step": 6, "title": "Review & Reporting", "status": "pending"},
        ],
        "metrics": {
            "total_clients": len(clients),
            "avg_readiness": avg_readiness,
            "pending_approvals": pending_approvals,
            "active_updates": len(updates),
            "open_tasks": sum(1 for t in tasks if t["status"] != "Completed"),
            "latest_books_total": latest_rec["books_total"] if latest_rec else 0.0,
            "latest_gstr2b_total": latest_rec["gstr2b_total"] if latest_rec else 0.0,
            "latest_variance": latest_rec["variance"] if latest_rec else 0.0,
            "latest_exceptions": latest_rec["exception_count"] if latest_rec else 0,
        },
    }


@app.get("/clients")
@app.get("/api/clients")
def get_clients():
    db.ensure_initialized()
    return {"clients": db.list_clients(), "active_client_id": db.get_active_client_id()}


@app.get("/clients/{client_id}")
@app.get("/api/clients/{client_id}")
def get_client_detail(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    client = db.get_client(client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return {
        "client": client,
        "documents": db.list_documents(client_id, period=period),
        "reconciliations": db.list_reconciliation_runs(client_id, period=period),
        "approvals": db.list_approvals(client_id),
        "tasks": db.list_tasks(client_id),
        "audit_logs": db.list_audit_logs(client_id, limit=20),
    }


@app.post("/clients/{client_id}/select")
@app.post("/api/clients/{client_id}/select")
def select_active_client(client_id: str):
    db.ensure_initialized()
    with db.transaction() as conn:
        ok = db.set_active_client_id(client_id, conn=conn)
        if not ok:
            raise HTTPException(status_code=404, detail="Client not found")
        client = db.get_client(client_id, conn=conn)
        db.add_audit_log(
            client_id,
            "CA360 Orchestrator",
            f"Switched active shared context to {client['name']}",
            "PASSED (Client-Isolated)",
            f"Period: {client['financial_period']} • Tax Year: {client['tax_year']}",
            conn=conn,
        )
    return {"active_client": client}


@app.get("/regulatory/updates")
@app.get("/api/regulatory/updates")
def get_regulatory_updates(source: Optional[str] = None):
    return {"updates": list_regulatory_updates(source_filter=source)}


@app.post("/regulatory/ingest")
@app.post("/api/regulatory/ingest")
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


@app.post("/qa")
@app.post("/api/qa")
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


@app.post("/orchestrator/run")
@app.post("/api/orchestrator/run")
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


@app.get("/documents")
@app.get("/api/documents")
def get_documents(client_id: Optional[str] = None, period: Optional[str] = None):
    db.ensure_initialized()
    return {"documents": db.list_documents(client_id=client_id, period=period)}


@app.post("/documents/check")
@app.post("/documents/upload")
@app.post("/api/documents/check")
@app.post("/api/documents/upload")
async def upload_and_check_document(
    client_id: str = Form("c1"),
    expected_period: str = Form("Nov 2026"),
    file: UploadFile = File(...),
):
    db.ensure_initialized()
    content = await file.read()
    filename = _validate_upload_basics(file.filename, content, ALLOWED_EXTENSIONS)

    extracted = extract_document_data(filename, content)
    doc_type = classify_document(filename, extracted)

    with db.transaction() as conn:
        client = db.get_client(client_id, conn=conn)
        if not client:
            raise HTTPException(status_code=404, detail="Client not found")

        dup_doc = db.find_document_by_hash(client_id, extracted["file_hash"], period=expected_period, conn=conn)
        validation = validate_document(
            extracted=extracted,
            doc_type=doc_type,
            expected_period=expected_period,
            existing_duplicate_doc=dup_doc,
        )

        if dup_doc:
            doc_record = {
                **dup_doc,
                "flags": validation["flags"],
                "status": validation["status"],
            }
        else:
            doc_record = db.save_document(
                {
                    "id": f"doc-{uuid.uuid4().hex[:8]}",
                    "client_id": client_id,
                    "filename": filename,
                    "doc_type": doc_type,
                    "period": expected_period,
                    "file_hash": extracted["file_hash"],
                    "file_size_bytes": extracted["file_size_bytes"],
                    "extracted": extracted,
                    "flags": validation["flags"],
                    "status": validation["status"],
                },
                conn=conn,
            )

        db.recompute_client_status(client_id, period=expected_period, conn=conn)
        db.add_audit_log(
            client_id,
            "Document Intelligence Agent",
            f"Processed '{filename}' ({doc_type})",
            "PASSED (Client-Isolated)",
            f"Period: {expected_period} • Status: {validation['status']} • Rows: {extracted['row_count']}",
            conn=conn,
        )

        auto_approval = None
        if validation["status"] != "Verified":
            flag_summary = "; ".join(f["message"] for f in validation["flags"])
            draft_content = (
                f"Dear {client['name']} Team, our check on '{filename}' ({expected_period}) flagged: "
                f"{flag_summary} Please share a corrected copy for CA verification."
            )
            dedup_sig = f"doc:{client_id}:{expected_period.lower()}:{extracted['file_hash']}:{validation['status']}"
            auto_approval, _ = db.create_or_reuse_pending_approval(
                {
                    "id": f"ap-{uuid.uuid4().hex[:6]}",
                    "client_id": client_id,
                    "client_name": client["name"],
                    "action_type": "Document Exception Clarification",
                    "priority": "High",
                    "channel": "WhatsApp / Email",
                    "source_agent": "Document Intelligence Agent",
                    "draft_content": draft_content,
                    "evidence_ref": f"{doc_record['id']} • {filename}",
                    "status": "Pending CA Approval",
                },
                dedup_signature=dedup_sig,
                conn=conn,
            )

    return {
        "document": doc_record,
        "filename": filename,
        "file_size_kb": round(len(content) / 1024, 2),
        "client_name": client["name"],
        "doc_type": doc_type,
        "expected_period": expected_period,
        "extracted_fields": {
            "gstin": extracted["gstins"][0] if extracted["gstins"] else client["gstin"],
            "document_type": doc_type,
            "period_checked": expected_period,
            "row_count": extracted["row_count"],
            "invoices": extracted["invoices"],
            "total_taxable_value": extracted["total_taxable_value"],
            "preview_snippet": extracted["raw_preview"],
        },
        "flags": validation["flags"],
        "status": validation["status"],
        "queued_approval": auto_approval,
    }


@app.get("/reconciliation/demo")
@app.get("/api/reconciliation/demo")
def get_demo_reconciliation(client_id: str = "c1", period: str = "Nov 2026"):
    db.ensure_initialized()
    if not db.get_client(client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    return run_demo_reconciliation(client_id=client_id, period=period)


@app.post("/reconciliation/run")
@app.post("/api/reconciliation/run")
async def run_reconciliation(
    client_id: str = Form("c1"),
    period: str = Form("Nov 2026"),
    use_demo_data: bool = Form(False),
    purchase_register: Optional[UploadFile] = File(None),
    gstr_2b: Optional[UploadFile] = File(None),
):
    db.ensure_initialized()
    if not db.get_client(client_id):
        raise HTTPException(status_code=404, detail="Client not found")

    if use_demo_data or (purchase_register is None and gstr_2b is None):
        rec = run_demo_reconciliation(client_id=client_id, period=period)
    else:
        if not purchase_register or not gstr_2b:
            raise HTTPException(
                status_code=400,
                detail="Provide both purchase_register and gstr_2b files, or set use_demo_data=true.",
            )
        pr_bytes = await purchase_register.read()
        g2b_bytes = await gstr_2b.read()
        pr_data = _validate_recon_file(purchase_register.filename or "pr.csv", pr_bytes, "purchase_register")
        g2b_data = _validate_recon_file(gstr_2b.filename or "2b.csv", g2b_bytes, "gstr_2b")
        rec = reconcile_gst_records(pr_data["rows"], g2b_data["rows"], client_id=client_id, period=period)

    with db.transaction() as conn:
        client = db.get_client(client_id, conn=conn)
        db.save_reconciliation_run(rec, conn=conn)

        created_approval = None
        if rec["exception_count"] > 0:
            dedup_sig = (
                f"recon:{client_id}:{period.lower()}:{rec['books_total']}:"
                f"{rec['gstr2b_total']}:{rec['exception_count']}:{rec['draft_action']}"
            )
            created_approval, _ = db.create_or_reuse_pending_approval(
                {
                    "id": f"ap-{uuid.uuid4().hex[:6]}",
                    "client_id": client_id,
                    "client_name": client["name"],
                    "action_type": "GST Reconciliation Exception Action",
                    "priority": "High",
                    "channel": "WhatsApp / Email",
                    "source_agent": "Workflow & Report Agent",
                    "draft_content": rec["draft_action"],
                    "evidence_ref": f"{rec['id']} • {period}",
                    "status": "Pending CA Approval",
                },
                dedup_signature=dedup_sig,
                conn=conn,
            )
        else:
            db.resolve_stale_reconciliation_approvals(client_id, period, conn=conn)

        db.recompute_client_status(client_id, period=period, conn=conn)
        db.add_audit_log(
            client_id,
            "Finance & Readiness Agent",
            f"GST Reconciliation completed for {period} ({rec['matched_count']} matched, {rec['exception_count']} exceptions)",
            "PASSED (Deterministic)",
            f"Total records: {rec['total_records']} • Variance count: {rec['exception_count']}",
            conn=conn,
        )

    return {
        "reconciliation": rec,
        "queued_approval": created_approval,
    }


@app.get("/approvals")
@app.get("/api/approvals")
def get_approvals(client_id: Optional[str] = None):
    db.ensure_initialized()
    return {"approvals": db.list_approvals(client_id)}


@app.post("/approvals/{approval_id}")
@app.post("/api/approvals/{approval_id}")
def decide_approval(approval_id: str, body: ApprovalDecision):
    db.ensure_initialized()
    if body.decision not in ("approved", "rejected", "request_evidence"):
        raise HTTPException(status_code=400, detail="decision must be 'approved', 'rejected', or 'request_evidence'")
    with db.transaction() as conn:
        updated = db.update_approval_decision(
            approval_id=approval_id,
            decision=body.decision,
            edited_content=body.edited_content,
            reviewer=body.reviewer,
            conn=conn,
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Approval item not found")

        db.add_audit_log(
            updated["client_id"],
            "Human CA Reviewer",
            f"Marked approval '{approval_id}' as {updated['status']}",
            "CA_AUTHORISED",
            f"Reviewed by {body.reviewer}",
            conn=conn,
        )
    return {"approval": updated}


@app.get("/tasks")
@app.get("/api/tasks")
def get_tasks(client_id: Optional[str] = None):
    db.ensure_initialized()
    return {"tasks": db.list_tasks(client_id)}


@app.post("/tasks")
@app.post("/api/tasks")
def add_task(body: TaskCreateRequest):
    db.ensure_initialized()
    with db.transaction() as conn:
        if not db.get_client(body.client_id, conn=conn):
            raise HTTPException(status_code=404, detail="Client not found")
        task, created = db.create_task_idempotent(
            {
                "id": f"t-{uuid.uuid4().hex[:6]}",
                "client_id": body.client_id,
                "title": body.title,
                "assignee": body.assignee,
                "due_date": body.due_date,
                "priority": body.priority,
                "status": "Open",
                "source_agent": "CA Workspace",
            },
            conn=conn,
        )
        if created:
            db.add_audit_log(
                body.client_id,
                "Workflow & Report Agent",
                f"Created task '{task['title']}'",
                "PASSED (Client-Isolated)",
                f"Due {task['due_date']} • Priority {task['priority']}",
                conn=conn,
            )
    return {"task": task, "created": created}


@app.patch("/tasks/{task_id}")
@app.patch("/api/tasks/{task_id}")
def patch_task(task_id: str, body: TaskUpdateRequest):
    db.ensure_initialized()
    with db.transaction() as conn:
        updated = db.update_task_status(task_id, body.status, conn=conn)
        if not updated:
            raise HTTPException(status_code=404, detail="Task not found")
        db.add_audit_log(
            updated["client_id"],
            "Workflow & Report Agent",
            f"Updated task '{task_id}' status to {body.status}",
            "PASSED (Client-Isolated)",
            updated["title"][:80],
            conn=conn,
        )
    return {"task": updated}


@app.get("/audit-logs")
@app.get("/api/audit-logs")
def get_audit_logs(client_id: Optional[str] = None, limit: int = Query(30, ge=1, le=500)):
    db.ensure_initialized()
    return {"audit_logs": db.list_audit_logs(client_id=client_id, limit=limit)}


@app.get("/bench")
@app.post("/bench/run")
@app.get("/api/bench")
@app.post("/api/bench/run")
def get_benchmark():
    db.ensure_initialized()
    res = run_benchmark()
    db.add_audit_log(
        "global",
        "CA360-BENCH",
        f"Executed {res['metrics']['test_size']} ground-truth checks ({res['metrics']['exception_recall_pct']}% pass)",
        "PASSED (Verified)",
        f"Median check time: {res['metrics']['median_report_time_s']}s",
    )
    return res


def _build_report_payload(client_id: str, period: Optional[str] = None) -> Dict[str, Any]:
    client = db.get_client(client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    target_period = period or client["financial_period"]
    recs = db.list_reconciliation_runs(client_id, period=target_period)
    docs = db.list_documents(client_id, period=target_period)
    approvals = db.list_approvals(client_id)
    tasks = db.list_tasks(client_id)
    audit_logs = db.list_audit_logs(client_id, limit=15)
    latest_rec = recs[0] if recs else None

    return {
        "client": client,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": {
            "period": target_period,
            "documents_uploaded": len(docs),
            "pending_documents": client["pending_docs"],
            "missing_documents": client["pending_docs"],
            "latest_reconciliation": latest_rec,
            "books_total": latest_rec["books_total"] if latest_rec else 0.0,
            "gstr2b_total": latest_rec["gstr2b_total"] if latest_rec else 0.0,
            "variance": latest_rec["variance"] if latest_rec else 0.0,
            "exception_count": latest_rec["exception_count"] if latest_rec else 0,
            "open_tasks": [t for t in tasks if t["status"] != "Completed"],
            "approval_status": approvals,
            "recent_audit_logs": audit_logs,
        },
        "ca_signoff_required": True,
    }


@app.get("/reports/{client_id}")
@app.get("/api/reports/{client_id}")
def get_engagement_report(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    return _build_report_payload(client_id, period=period)


@app.get("/reports/{client_id}/pdf")
@app.get("/api/reports/{client_id}/pdf")
def get_engagement_report_pdf(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    report = _build_report_payload(client_id, period=period)
    client = report["client"]
    summary = report["summary"]
    rec = summary["latest_reconciliation"]

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    y = 800
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawString(48, y, f"CA360 AI Engagement Working Paper - {client['name']}")
    y -= 20
    pdf.setFont("Helvetica", 10)
    pdf.drawString(48, y, f"Period: {summary['period']} | Tax Year: {client['tax_year']} | Readiness: {client['readiness_score']}%")
    y -= 16
    pdf.drawString(48, y, f"Generated At: {report['generated_at']} | CA Sign-off Required: Yes")
    y -= 24

    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(48, y, "GST Reconciliation Summary")
    y -= 16
    pdf.setFont("Helvetica", 10)
    if rec:
        pdf.drawString(
            48,
            y,
            f"Books: INR {rec['books_total']:,.2f} | GSTR-2B: INR {rec['gstr2b_total']:,.2f} | Variance: INR {rec['variance']:,.2f} | Exceptions: {rec['exception_count']}",
        )
        y -= 16
        for row in rec["rows"][:20]:
            pdf.drawString(56, y, f"- {row['invoice_no']} ({row['supplier']}): {row['status']} | Diff: {row['difference']}")
            y -= 14
            if y < 80:
                pdf.showPage()
                y = 800
    else:
        pdf.drawString(48, y, "No reconciliation run recorded for this period.")
        y -= 16

    y -= 10
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(48, y, f"Pending Documents ({len(summary['pending_documents'])})")
    y -= 16
    pdf.setFont("Helvetica", 10)
    for item in summary["pending_documents"][:15]:
        pdf.drawString(56, y, f"- {item}")
        y -= 14

    pdf.save()
    buf.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="ca360_report_{client_id}.pdf"'}
    return StreamingResponse(buf, media_type="application/pdf", headers=headers)
