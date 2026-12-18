"""Tasks, human reviews, approvals, reports, activity history, and demo control routes."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.config import is_demo_mode
from app.database import db
from app.documents.extractor import extract_document_data
from app.services.reporting import (
    build_report_payload,
    generate_and_store_report,
    render_report_pdf,
)

router = APIRouter()
BASE_DIR = Path(__file__).resolve().parents[2]

VALID_TASK_STATUS_SET = {
    "Open",
    "In Progress",
    "Awaiting Approval",
    "Completed",
    "TO_DO",
    "IN_PROGRESS",
    "AWAITING_CLIENT",
    "CA_REVIEW",
    "COMPLETED",
}


def _strip_non_empty(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


class TaskCreateRequest(BaseModel):
    client_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    assignee: Optional[str] = None
    assigned_person: Optional[str] = None
    due_date: str = "2026-12-20"
    priority: Literal["Low", "Medium", "High", "Critical", "LOW", "MEDIUM", "HIGH", "CRITICAL"] = "High"
    related_finding_id: Optional[str] = None
    related_document_id: Optional[str] = None

    @field_validator("title", "client_id")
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
    title: Optional[str] = None
    description: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[str] = None
    priority: Optional[Literal["Low", "Medium", "High", "Critical", "LOW", "MEDIUM", "HIGH", "CRITICAL"]] = None
    status: Optional[
        Literal[
            "Open",
            "In Progress",
            "Awaiting Approval",
            "Completed",
            "TO_DO",
            "IN_PROGRESS",
            "AWAITING_CLIENT",
            "CA_REVIEW",
            "COMPLETED",
        ]
    ] = None


class ReviewCreateRequest(BaseModel):
    client_id: str = Field(min_length=1)
    finding_id: Optional[str] = None
    period: str = "2026-11"
    category: str = "GST Reconciliation"
    evidence: str = ""
    proposed_action: str = Field(min_length=1)
    draft_content: str = Field(min_length=1)


class ReviewDecisionRequest(BaseModel):
    action: Literal["APPROVE_DRAFT", "REJECT", "REQUEST_MORE_EVIDENCE", "RETURN_FOR_CORRECTION"]
    reviewer: str = "Partner CA"
    comment: str = ""
    edited_draft: Optional[str] = None

    @field_validator("reviewer")
    @classmethod
    def _validate_reviewer(cls, v: str) -> str:
        return _strip_non_empty(v, "reviewer")


class ApprovalDecision(BaseModel):
    reviewer_comment: str = Field(default="", max_length=2000)
    decision: str
    edited_content: Optional[str] = None
    reviewer: str = "Partner CA"

    @field_validator("reviewer")
    @classmethod
    def _validate_reviewer(cls, v: str) -> str:
        return _strip_non_empty(v, "reviewer")


class ReportGenerateRequest(BaseModel):
    client_id: str = Field(min_length=1)
    report_type: str = "GST_RECONCILIATION"
    format: Literal["JSON", "CSV", "PDF", "json", "csv", "pdf"] = "JSON"
    period: Optional[str] = None


class DemoResetRequest(BaseModel):
    confirm: bool = False


def _ensure_demo_enabled() -> None:
    if not is_demo_mode():
        raise HTTPException(status_code=403, detail="Demonstration endpoints are restricted when DEMO_MODE is disabled.")


def _seed_canonical_businesses(conn) -> None:
    canonical = [
        ("C001", "Kovai Precision Components Pvt Ltd", "Precision engineering", "Tamil Nadu", "DEMO-29KCAA0001", "Priya Raghavan", "2026-11", "GST + Audit"),
        ("C002", "Sri Venkateswara Textiles", "Textile trading", "Tamil Nadu", "DEMO-33SVT0002", "Arun Mehta", "2026-11", "GST filing"),
        ("C003", "GreenLeaf Foods", "Packaged foods (FMCG)", "Tamil Nadu", "DEMO-33GLF0003", "Divya Krishnan", "2026-11", "GST + TDS"),
        ("C004", "Chennai Digital Solutions", "IT services & consulting", "Tamil Nadu", "DEMO-33CDS0004", "Rahul Iyer", "2026-11", "GST filing"),
        ("C005", "Nilgiri Engineering Works", "Heavy engineering", "Tamil Nadu", "DEMO-33NEW0005", "Priya Raghavan", "2026-11", "Audit"),
    ]
    for cid, name, btype, state, gstin, staff, period, eng in canonical:
        if not db.get_client(cid, conn=conn):
            db.create_client(
                {
                    "id": cid,
                    "business_name": name,
                    "business_type": btype,
                    "state": state,
                    "synthetic_gst_identifier": gstin,
                    "assigned_staff": staff,
                    "financial_period": period,
                    "financial_year": "2026-27",
                    "engagement_type": eng,
                    "required_docs": ["Purchase Register", "Sales Register", "GSTR-2B", "Bank Statement", "Supporting Invoices"],
                    "pending_docs": ["Purchase Register", "Sales Register", "GSTR-2B", "Bank Statement", "Supporting Invoices"],
                },
                conn=conn,
            )


def _ingest_demo_file(client_id: str, period: str, path: Path, category: str, doc_type: str, inv_type: str, conn) -> Dict[str, Any]:
    content = path.read_bytes()
    extracted = extract_document_data(path.name, content)
    existing = db.find_document_by_hash(client_id, extracted["file_hash"], period=period, conn=conn)
    if existing:
        return existing
    doc_id = f"doc-{uuid.uuid4().hex[:8]}"
    doc = db.save_document(
        {
            "id": doc_id,
            "client_id": client_id,
            "filename": path.name,
            "doc_type": doc_type,
            "document_category": category,
            "financial_year": "2026-27",
            "period": period,
            "file_hash": extracted["file_hash"],
            "file_size_bytes": len(content),
            "extracted": extracted,
            "flags": [{"severity": "success", "code": "READY", "message": f"Loaded {path.name}."}],
            "status": "Verified",
        },
        conn=conn,
    )
    db.save_invoices(doc_id, client_id, "2026-27", period, path.name, extracted["rows"], invoice_type=inv_type, conn=conn)
    return doc


@router.get("/tasks")
@router.get("/api/tasks")
def get_tasks(
    client_id: Optional[str] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    q: Optional[str] = None,
):
    db.ensure_initialized()
    return {"tasks": db.list_tasks(client_id=client_id, status=status, priority=priority, q=q)}


@router.get("/api/tasks/{task_id}")
def get_task_detail(task_id: str):
    db.ensure_initialized()
    task = db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task": task}


@router.post("/tasks")
@router.post("/api/tasks")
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
                "description": body.description,
                "assignee": body.assigned_person or body.assignee or "Audit Staff",
                "due_date": body.due_date,
                "priority": body.priority,
                "status": "Open",
                "source_agent": "CA Workspace",
                "related_finding_id": body.related_finding_id,
                "related_document_id": body.related_document_id,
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
                related_record_id=task["id"],
                conn=conn,
            )
    return {"task": task, "created": created}


@router.patch("/tasks/{task_id}")
@router.patch("/api/tasks/{task_id}")
def patch_task(task_id: str, body: TaskUpdateRequest):
    db.ensure_initialized()
    patch_data = body.model_dump(exclude_none=True)
    if not patch_data:
        raise HTTPException(status_code=400, detail="No fields provided for task update.")
    with db.transaction() as conn:
        updated = db.update_task(task_id, patch_data, conn=conn)
        if not updated:
            raise HTTPException(status_code=404, detail="Task not found")
        db.add_audit_log(
            updated["client_id"],
            "Workflow & Report Agent",
            f"Updated task '{task_id}' ({updated['status']})",
            "PASSED (Client-Isolated)",
            updated["title"][:80],
            related_record_id=task_id,
            conn=conn,
        )
    return {"task": updated}


@router.delete("/api/tasks/{task_id}")
def delete_task_route(task_id: str, confirm: bool = Query(True)):
    db.ensure_initialized()
    if not confirm:
        raise HTTPException(status_code=400, detail="Task deletion requires confirm=true.")
    with db.transaction() as conn:
        task = db.get_task(task_id, conn=conn)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        db.delete_task(task_id, conn=conn)
        db.add_audit_log(
            task["client_id"],
            "Workflow & Report Agent",
            f"Deleted task '{task['title']}'",
            "PASSED (Client-Isolated)",
            related_record_id=task_id,
            conn=conn,
        )
    return {"deleted": True, "task_id": task_id}


@router.get("/api/reviews")
def get_reviews(client_id: Optional[str] = None, status: Optional[str] = None):
    db.ensure_initialized()
    return {"reviews": db.list_reviews(client_id=client_id, status=status)}


@router.post("/api/reviews")
def submit_for_review(body: ReviewCreateRequest):
    db.ensure_initialized()
    if not db.get_client(body.client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    with db.transaction() as conn:
        review = db.create_review(body.model_dump(), conn=conn)
        db.add_audit_log(
            body.client_id,
            "Human CA Reviewer",
            f"Submitted item '{review['id']}' for CA review",
            "QUEUED_FOR_CA_REVIEW",
            review["proposed_action"][:100],
            related_record_id=review["id"],
            conn=conn,
        )
    return {"review": review}


@router.post("/api/reviews/{review_id}/decision")
def decide_review(review_id: str, body: ReviewDecisionRequest):
    db.ensure_initialized()
    with db.transaction() as conn:
        updated, err = db.apply_review_decision(
            review_id=review_id,
            action=body.action,
            reviewer=body.reviewer,
            comment=body.comment,
            edited_draft=body.edited_draft,
            conn=conn,
        )
        if err == "NOT_FOUND":
            raise HTTPException(status_code=404, detail="Review item not found")
        if err:
            raise HTTPException(status_code=400, detail=err)
        assert updated is not None
        db.add_audit_log(
            updated["client_id"],
            "Human CA Reviewer",
            f"Review '{review_id}' decision: {body.action} -> {updated['status']}",
            "CA_AUTHORISED",
            f"Reviewer: {body.reviewer}",
            related_record_id=review_id,
            conn=conn,
        )
        decisions = db.list_review_decisions(review_id, conn=conn)
    return {"review": updated, "decisions": decisions}


@router.get("/approvals")
@router.get("/api/approvals")
def get_approvals(client_id: Optional[str] = None):
    db.ensure_initialized()
    return {"approvals": db.list_approvals(client_id)}


@router.post("/approvals/{approval_id}")
@router.post("/api/approvals/{approval_id}")
def decide_approval(approval_id: str, body: ApprovalDecision):
    db.ensure_initialized()
    if body.decision not in ("approved", "rejected", "request_evidence", "return_for_correction"):
        raise HTTPException(status_code=400, detail="decision must be 'approved', 'rejected', 'request_evidence' or 'return_for_correction'")
    with db.transaction() as conn:
        updated = db.update_approval_decision(
            approval_id=approval_id,
            decision=body.decision,
            edited_content=body.edited_content,
            reviewer_comment=body.reviewer_comment.strip(),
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
            related_record_id=approval_id,
            conn=conn,
        )
    return {"approval": updated}


@router.get("/api/reports")
def list_reports(client_id: Optional[str] = None):
    db.ensure_initialized()
    return {"reports": db.list_report_records(client_id=client_id)}


@router.post("/api/reports/generate")
def generate_report_route(body: ReportGenerateRequest):
    db.ensure_initialized()
    try:
        record = generate_and_store_report(
            client_id=body.client_id,
            report_type=body.report_type,
            fmt=body.format,
            period=body.period,
        )
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg)
    return {
        "report_id": record["id"],
        "client_id": record["client_id"],
        "report_type": record["report_type"],
        "period": record["period"],
        "format": record["format"],
        "download_url": f"/api/reports/{record['id']}/download",
        "report": record["payload"],
    }


@router.get("/api/reports/{report_id}/download")
def download_report_route(report_id: str):
    db.ensure_initialized()
    rec = db.get_report_record(report_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Report not found")
    fmt = rec["format"].upper()
    if fmt == "JSON":
        return Response(
            content=json.dumps(rec["payload"], indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{report_id}.json"'},
        )
    file_path = Path(rec["file_path"] or "")
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Generated report file missing.")
    media = "text/csv" if fmt == "CSV" else "application/pdf"
    ext = "csv" if fmt == "CSV" else "pdf"
    return Response(
        content=file_path.read_bytes(),
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{report_id}.{ext}"'},
    )


def _legacy_report_summary(client_id: str, period: Optional[str] = None) -> Dict[str, Any]:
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
            "open_tasks": [t for t in tasks if (t["status"] or "").upper() != "COMPLETED"],
            "approval_status": approvals,
            "recent_audit_logs": audit_logs,
        },
        "ca_signoff_required": True,
    }


@router.get("/reports/{client_id}")
@router.get("/api/reports/{client_id}")
def get_engagement_report(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    return _legacy_report_summary(client_id, period=period)


@router.get("/reports/{client_id}/pdf")
@router.get("/api/reports/{client_id}/pdf")
def get_engagement_report_pdf(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    try:
        payload = build_report_payload(client_id, report_type="GST_RECONCILIATION", period=period)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    pdf_bytes = render_report_pdf(payload)
    headers = {"Content-Disposition": f'attachment; filename="ca360_report_{client_id}.pdf"'}
    return StreamingResponse(iter([pdf_bytes]), media_type="application/pdf", headers=headers)


@router.get("/api/activity")
def get_activity(client_id: Optional[str] = None, limit: int = Query(50, ge=1, le=500)):
    db.ensure_initialized()
    return {"activity": db.list_activity_logs(client_id=client_id, limit=limit)}


@router.get("/audit-logs")
@router.get("/api/audit-logs")
def get_audit_logs(client_id: Optional[str] = None, limit: int = Query(30, ge=1, le=500)):
    db.ensure_initialized()
    return {"audit_logs": db.list_audit_logs(client_id=client_id, limit=limit)}


@router.post("/api/demo/load-quick")
def load_quick_demo():
    db.ensure_initialized()
    _ensure_demo_enabled()
    pr_path = BASE_DIR / "sample_data" / "quick_demo" / "purchase_register_quick.csv"
    g2b_path = BASE_DIR / "sample_data" / "quick_demo" / "gstr2b_quick.csv"
    with db.transaction() as conn:
        _seed_canonical_businesses(conn)
        pr_doc = _ingest_demo_file("C001", "2026-11", pr_path, "PURCHASE_REGISTER", "purchase_register", "PURCHASE", conn)
        g2b_doc = _ingest_demo_file("C001", "2026-11", g2b_path, "GSTR_2B", "gstr2b_export", "GSTR2B", conn)
        db.add_audit_log("C001", "Demo Loader", "Loaded Quick Demo dataset (C001, 2026-11)", related_record_id=pr_doc["id"], conn=conn)
    return {
        "client_id": "C001",
        "period": "2026-11",
        "purchase_document_id": pr_doc["id"],
        "gstr2b_document_id": g2b_doc["id"],
    }


@router.post("/api/demo/load-advanced")
def load_advanced_demo():
    db.ensure_initialized()
    _ensure_demo_enabled()
    pr_path = BASE_DIR / "sample_data" / "advanced_demo" / "purchase_register_advanced.csv"
    g2b_path = BASE_DIR / "sample_data" / "advanced_demo" / "gstr2b_advanced.csv"
    with db.transaction() as conn:
        _seed_canonical_businesses(conn)
        pr_doc = _ingest_demo_file("C001", "2026-11", pr_path, "PURCHASE_REGISTER", "purchase_register", "PURCHASE", conn)
        g2b_doc = _ingest_demo_file("C001", "2026-11", g2b_path, "GSTR_2B", "gstr2b_export", "GSTR2B", conn)
        db.add_audit_log("C001", "Demo Loader", "Loaded Advanced Demo dataset (105 PR rows, 92 GSTR-2B rows)", related_record_id=pr_doc["id"], conn=conn)
    return {
        "client_id": "C001",
        "period": "2026-11",
        "purchase_document_id": pr_doc["id"],
        "gstr2b_document_id": g2b_doc["id"],
    }


@router.post("/api/demo/reset")
def reset_demo(body: DemoResetRequest):
    db.ensure_initialized()
    _ensure_demo_enabled()
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation required: pass {'confirm': true}.")
    db.init_db(force_seed=True)
    db.add_audit_log("global", "Demo Loader", "Reset workspace to initial synthetic demonstration state", "PASSED (Demo Reset)")
    return {"reset": True, "status": "ok"}


class FindingNote(BaseModel):
    client_id: str
    period: str
    note: str = Field(min_length=1, max_length=2000)


@router.post("/api/findings/{finding_id}/notes")
def save_finding_note(finding_id: str, body: FindingNote):
    db.ensure_initialized()
    if not body.note.strip():
        raise HTTPException(422, "Enter a note.")
    with db.transaction() as conn:
        finding = db.get_finding(finding_id, conn=conn)
        if not finding or finding["client_id"] != body.client_id or finding["period"] != body.period:
            raise HTTPException(404, "Finding unavailable for this client and period.")
        action = f"Reviewer note on {finding['invoice_id']} ({body.period}, {finding_id}): {body.note.strip()}"
        if not conn.execute("SELECT 1 FROM audit_logs WHERE client_id=? AND action=?", (body.client_id, action)).fetchone():
            db.add_audit_log(body.client_id, "Demo reviewer", action, related_record_id=finding_id, conn=conn)
    return {"saved": True}
