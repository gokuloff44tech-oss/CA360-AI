"""GST Reconciliation and Verification Findings routes."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.accounting.reconciliation import reconcile_gst_records, run_demo_reconciliation
from app.database import db
from app.documents.extractor import TABULAR_EXTENSIONS, extract_document_data
from app.documents.verification import VERIFICATION_DISCLAIMER, run_verification_for_client
from app.routes.clients_docs import validate_upload_basics

router = APIRouter()


class ReconcileGstRequest(BaseModel):
    client_id: str = Field(min_length=1)
    period: str = Field(min_length=1)
    purchase_document_id: str = Field(min_length=1)
    gstr2b_document_id: str = Field(min_length=1)


class VerifyRequest(BaseModel):
    client_id: str = Field(min_length=1)
    period: Optional[str] = None


def _validate_recon_file(filename: str, content: bytes, label: str) -> Dict[str, Any]:
    safe_name = validate_upload_basics(filename, content, TABULAR_EXTENSIONS)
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


def _persist_reconciliation_findings(rec: Dict[str, Any], client_id: str, period: str, conn) -> List[Dict[str, Any]]:
    raw_findings = rec.get("findings", [])
    if not raw_findings:
        return []
    to_save = []
    for f in raw_findings:
        to_save.append(
            {
                "id": f["finding_id"],
                "client_id": client_id,
                "reconciliation_run_id": rec["id"],
                "period": period,
                "category": f["status"],
                "severity": f.get("severity", "MEDIUM"),
                "invoice_id": f.get("invoice_id", ""),
                "explanation": f["explanation"],
                "source_document_id": rec.get("purchase_document_id"),
                "source_row_number": f.get("source_row_number"),
                "original_value": f.get("books_value"),
                "compared_value": f.get("gstr2b_value"),
                "recommended_action": f.get("recommended_action", "Review source invoice."),
                "review_status": "OPEN",
            }
        )
    return db.save_findings(to_save, conn=conn)


@router.post("/api/reconcile/gst")
def reconcile_by_document_ids(body: ReconcileGstRequest):
    db.ensure_initialized()
    client = db.get_client(body.client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    pr_doc = db.get_document(body.purchase_document_id)
    g2b_doc = db.get_document(body.gstr2b_document_id)
    if not pr_doc or not g2b_doc:
        raise HTTPException(status_code=404, detail="One or both source documents were not found.")
    if pr_doc["client_id"] != body.client_id or g2b_doc["client_id"] != body.client_id:
        raise HTTPException(status_code=403, detail="Documents do not belong to the requested client.")
    if pr_doc["period"].strip().lower() != body.period.strip().lower() or g2b_doc["period"].strip().lower() != body.period.strip().lower():
        raise HTTPException(status_code=400, detail="Document period does not match requested reconciliation period.")

    pr_rows = db.list_invoices_for_document(pr_doc["id"]) or pr_doc.get("extracted", {}).get("rows", [])
    g2b_rows = db.list_invoices_for_document(g2b_doc["id"]) or g2b_doc.get("extracted", {}).get("rows", [])
    if not pr_rows or not g2b_rows:
        raise HTTPException(status_code=400, detail="Source documents contain no parsed invoice rows.")

    rec = reconcile_gst_records(pr_rows, g2b_rows, client_id=body.client_id, period=body.period)
    rec["purchase_document_id"] = pr_doc["id"]
    rec["gstr2b_document_id"] = g2b_doc["id"]
    rec["financial_year"] = client["financial_year"]

    with db.transaction() as conn:
        db.save_reconciliation_run(rec, conn=conn)
        _persist_reconciliation_findings(rec, body.client_id, body.period, conn=conn)
        if rec["exception_count"] == 0:
            db.resolve_stale_reconciliation_approvals(body.client_id, body.period, conn=conn)
        db.recompute_client_status(body.client_id, period=body.period, conn=conn)
        db.add_audit_log(
            body.client_id,
            "Finance & Readiness Agent",
            f"Reconciled GST documents for {body.period}",
            "PASSED (Deterministic)",
            f"Run ID: {rec['id']} • Exceptions: {rec['summary']['total_exceptions']}",
            related_record_id=rec["id"],
            conn=conn,
        )

    return {
        "run_id": rec["id"],
        "client_id": body.client_id,
        "period": body.period,
        "summary": rec["summary"],
        "findings": rec["findings"],
        "rows": rec["rows"],
        "draft_action": rec["draft_action"],
    }


@router.get("/api/reconcile/{run_id}")
def get_reconcile_run(run_id: str):
    db.ensure_initialized()
    run = db.get_reconciliation_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Reconciliation run not found")
    return run


@router.get("/api/reconcile/{run_id}/findings")
def get_reconcile_run_findings(run_id: str):
    db.ensure_initialized()
    run = db.get_reconciliation_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Reconciliation run not found")
    return {"run_id": run_id, "findings": db.list_findings(run_id=run_id)}


@router.get("/reconciliation/demo")
@router.get("/api/reconciliation/demo")
def get_demo_reconciliation(client_id: str = "c1", period: str = "Nov 2026"):
    db.ensure_initialized()
    if not db.get_client(client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    return run_demo_reconciliation(client_id=client_id, period=period)


@router.post("/reconciliation/run")
@router.post("/api/reconciliation/run")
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

    if not use_demo_data and purchase_register and gstr_2b:
        for row in rec["rows"]:
            row["books_file"] = (purchase_register.filename or "pr.csv").replace(chr(92), "/").split("/")[-1]
            row["gstr2b_file"] = (gstr_2b.filename or "2b.csv").replace(chr(92), "/").split("/")[-1]

    with db.transaction() as conn:
        client = db.get_client(client_id, conn=conn)
        rec["financial_year"] = client["financial_year"]
        db.save_reconciliation_run(rec, conn=conn)
        _persist_reconciliation_findings(rec, client_id, period, conn=conn)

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
            f"Total records: {rec['total_records']} • Exceptions: {rec['exception_count']}",
            related_record_id=rec["id"],
            conn=conn,
        )

    return {
        "reconciliation": rec,
        "queued_approval": created_approval,
    }


@router.post("/api/verify")
def verify_client_records(body: VerifyRequest):
    db.ensure_initialized()
    client = db.get_client(body.client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    target_period = body.period or client["financial_period"]
    findings = run_verification_for_client(body.client_id, target_period)
    db.add_audit_log(
        body.client_id,
        "Verification Engine",
        f"Ran rule-based verification checks for {target_period}",
        "PASSED (Workflow Prioritization)",
        f"Findings flagged: {len(findings)}",
    )
    return {
        "client_id": body.client_id,
        "period": target_period,
        "findings": findings,
        "disclaimer": VERIFICATION_DISCLAIMER,
    }


@router.get("/api/findings")
def get_findings(client_id: Optional[str] = None, period: Optional[str] = None, run_id: Optional[str] = None):
    db.ensure_initialized()
    return {"findings": db.list_findings(client_id=client_id, period=period, run_id=run_id)}


@router.get("/api/findings/{finding_id}")
def get_finding_detail(finding_id: str):
    db.ensure_initialized()
    finding = db.get_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")
    return {"finding": finding}
