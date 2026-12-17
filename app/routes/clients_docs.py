"""Client management and document upload/inspection routes."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator

from app.config import get_max_upload_bytes
from app.database import db
from app.documents.classifier import classify_document
from app.documents.extractor import ALLOWED_EXTENSIONS, extract_document_data
from app.documents.validator import validate_document

router = APIRouter()
BASE_DIR = Path(__file__).resolve().parents[2]
UPLOADS_DIR = BASE_DIR / "uploads"

_DOC_CATEGORY_MAP = {
    "purchase_register": "PURCHASE_REGISTER",
    "gstr2b_export": "GSTR_2B",
    "bank_statement": "BANK_STATEMENT",
    "gst_invoice": "PURCHASE_INVOICE",
    "tds_challan": "SUPPORTING_DOCUMENT",
    "tax_notice": "SUPPORTING_DOCUMENT",
    "financial_record": "SUPPORTING_DOCUMENT",
}


class ClientCreateRequest(BaseModel):
    id: Optional[str] = None
    client_id: Optional[str] = None
    name: Optional[str] = None
    business_name: Optional[str] = None
    business_type: str = ""
    state: str = "Tamil Nadu"
    gstin: Optional[str] = None
    synthetic_gst_identifier: Optional[str] = None
    pan: str = ""
    entity_type: str = "Private Limited"
    engagement_type: str = "GST Compliance"
    staff: Optional[str] = None
    assigned_staff: Optional[str] = None
    financial_year: str = "2026-27"
    financial_period: str = "2026-11"
    contact_email: str = ""
    required_docs: Optional[list[str]] = None

    @field_validator("business_name", "name")
    @classmethod
    def _strip_optional(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if isinstance(v, str) else v


class ClientUpdateRequest(BaseModel):
    business_name: Optional[str] = None
    name: Optional[str] = None
    business_type: Optional[str] = None
    state: Optional[str] = None
    synthetic_gst_identifier: Optional[str] = None
    gstin: Optional[str] = None
    engagement_type: Optional[str] = None
    assigned_staff: Optional[str] = None
    staff: Optional[str] = None
    financial_year: Optional[str] = None
    contact_email: Optional[str] = None
    status: Optional[str] = Field(default=None, max_length=64)


def validate_upload_basics(filename: Optional[str], content: bytes, allowed_exts: set[str]) -> str:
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


def _store_upload_safely(client_id: str, doc_id: str, safe_name: str, content: bytes) -> str:
    clean_cid = re.sub(r"[^A-Za-z0-9_\-]", "_", client_id)
    clean_name = re.sub(r"[^A-Za-z0-9._\-]", "_", safe_name)
    client_dir = UPLOADS_DIR / clean_cid
    client_dir.mkdir(parents=True, exist_ok=True)
    target = client_dir / f"{doc_id}_{clean_name}"
    target.write_bytes(content)
    return str(target)


def _canonical_doc_status(extracted: Dict[str, Any], validation: Dict[str, Any], is_dup: bool) -> str:
    if is_dup:
        return "DUPLICATE"
    if extracted.get("ocr_required"):
        return "PROCESSING_UNAVAILABLE"
    if extracted.get("parse_error") or extracted.get("missing_columns"):
        return "INVALID"
    if validation["status"] == "Error":
        return "INVALID"
    if validation["status"] == "Exceptions Flagged":
        return "NEEDS_REVIEW"
    return "PARSED"


@router.get("/clients")
@router.get("/api/clients")
def get_clients(q: Optional[str] = None, status: Optional[str] = None, include_archived: bool = False):
    db.ensure_initialized()
    return {
        "clients": db.list_clients(q=q, status=status, include_archived=include_archived),
        "active_client_id": db.get_active_client_id(),
    }


@router.post("/api/clients", status_code=201)
def create_client_route(body: ClientCreateRequest):
    db.ensure_initialized()
    name = body.business_name or body.name
    if not name:
        raise HTTPException(status_code=422, detail="business_name or name is required.")
    cid = body.id or body.client_id
    if cid and db.get_client(cid):
        raise HTTPException(status_code=409, detail=f"Client '{cid}' already exists.")
    with db.transaction() as conn:
        client = db.create_client(body.model_dump(exclude_none=True), conn=conn)
        db.add_audit_log(
            client["id"],
            "CA Workspace",
            f"Created client '{client['name']}'",
            "PASSED (Client-Isolated)",
            f"Period: {client['financial_period']}",
            related_record_id=client["id"],
            conn=conn,
        )
    return {"client": client}


@router.get("/clients/{client_id}")
@router.get("/api/clients/{client_id}")
def get_client_detail(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    client = db.get_client(client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    target_period = period or client["financial_period"]
    return {
        "client": client,
        "documents": db.list_documents(client_id, period=period),
        "reconciliations": db.list_reconciliation_runs(client_id, period=period),
        "approvals": db.list_approvals(client_id),
        "tasks": db.list_tasks(client_id),
        "audit_logs": db.list_audit_logs(client_id, limit=20),
        "missing_documents": db.get_missing_documents_summary(client_id, period=target_period),
    }


@router.patch("/api/clients/{client_id}")
def patch_client_route(client_id: str, body: ClientUpdateRequest):
    db.ensure_initialized()
    with db.transaction() as conn:
        updated = db.update_client(client_id, body.model_dump(exclude_none=True), conn=conn)
        if not updated:
            raise HTTPException(status_code=404, detail="Client not found")
        db.add_audit_log(client_id, "CA Workspace", f"Updated client '{updated['name']}'", related_record_id=client_id, conn=conn)
    return {"client": updated}


@router.post("/api/clients/{client_id}/archive")
def archive_client_route(client_id: str):
    db.ensure_initialized()
    with db.transaction() as conn:
        archived = db.archive_client(client_id, conn=conn)
        if not archived:
            raise HTTPException(status_code=404, detail="Client not found")
        db.add_audit_log(client_id, "CA Workspace", f"Archived client '{archived['name']}'", related_record_id=client_id, conn=conn)
    return {"client": archived}


@router.post("/api/clients/{client_id}/restore")
def restore_client_route(client_id: str):
    db.ensure_initialized()
    with db.transaction() as conn:
        restored = db.restore_client(client_id, conn=conn)
        if not restored:
            raise HTTPException(status_code=404, detail="Client not found")
        db.add_audit_log(client_id, "CA Workspace", f"Restored client '{restored['name']}'", related_record_id=client_id, conn=conn)
    return {"client": restored}


@router.post("/clients/{client_id}/select")
@router.post("/api/clients/{client_id}/select")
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
            related_record_id=client_id,
            conn=conn,
        )
    return {"active_client": client}


@router.get("/documents")
@router.get("/api/documents")
def get_documents(client_id: Optional[str] = None, period: Optional[str] = None):
    db.ensure_initialized()
    return {"documents": db.list_documents(client_id=client_id, period=period)}


@router.get("/api/documents/{doc_id}")
def get_document_detail(doc_id: str):
    db.ensure_initialized()
    doc = db.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return {"document": doc, "invoices": db.list_invoices_for_document(doc_id)}


@router.delete("/api/documents/{doc_id}")
def delete_document_route(doc_id: str):
    db.ensure_initialized()
    with db.transaction() as conn:
        doc = db.get_document(doc_id, conn=conn)
        if not doc:
            raise HTTPException(status_code=404, detail="Document not found")
        db.delete_document(doc_id, conn=conn)
        db.recompute_client_status(doc["client_id"], period=doc["period"], conn=conn)
        db.add_audit_log(
            doc["client_id"],
            "Document Intelligence Agent",
            f"Deleted document '{doc['filename']}'",
            "PASSED (Client-Isolated)",
            related_record_id=doc_id,
            conn=conn,
        )
    if doc.get("storage_path"):
        Path(doc["storage_path"]).unlink(missing_ok=True)
    return {"deleted": True, "document_id": doc_id}


@router.get("/api/clients/{client_id}/missing-documents")
def get_client_missing_documents(client_id: str, period: Optional[str] = None):
    db.ensure_initialized()
    if not db.get_client(client_id):
        raise HTTPException(status_code=404, detail="Client not found")
    return db.get_missing_documents_summary(client_id, period=period)


@router.post("/documents/check")
@router.post("/documents/upload")
@router.post("/api/documents/check")
@router.post("/api/documents/upload")
async def upload_and_check_document(
    client_id: str = Form("c1"),
    expected_period: Optional[str] = Form(None),
    period: Optional[str] = Form(None),
    financial_year: str = Form("2026-27"),
    document_category: Optional[str] = Form(None),
    file: UploadFile = File(...),
):
    db.ensure_initialized()
    resolved_period = (period or expected_period or "Nov 2026").strip()
    content = await file.read()
    filename = validate_upload_basics(file.filename, content, ALLOWED_EXTENSIONS)

    extracted = extract_document_data(filename, content)
    doc_type = classify_document(filename, extracted)
    resolved_category = (document_category or _DOC_CATEGORY_MAP.get(doc_type, "SUPPORTING_DOCUMENT")).upper()

    with db.transaction() as conn:
        client = db.get_client(client_id, conn=conn)
        if not client:
            raise HTTPException(status_code=404, detail="Client not found")

        dup_doc = db.find_document_by_hash(client_id, extracted["file_hash"], period=resolved_period, conn=conn)
        validation = validate_document(
            extracted=extracted,
            doc_type=doc_type,
            expected_period=resolved_period,
            existing_duplicate_doc=dup_doc,
        )
        canonical_status = _canonical_doc_status(extracted, validation, is_dup=dup_doc is not None)

        if dup_doc:
            doc_record = {
                **dup_doc,
                "flags": validation["flags"],
                "status": validation["status"],
                "canonical_status": canonical_status,
            }
        else:
            doc_id = f"doc-{uuid.uuid4().hex[:8]}"
            storage_path = _store_upload_safely(client_id, doc_id, filename, content)
            doc_record = db.save_document(
                {
                    "id": doc_id,
                    "client_id": client_id,
                    "filename": filename,
                    "storage_path": storage_path,
                    "doc_type": doc_type,
                    "document_category": resolved_category,
                    "financial_year": financial_year,
                    "period": resolved_period,
                    "file_hash": extracted["file_hash"],
                    "file_size_bytes": extracted["file_size_bytes"],
                    "page_count": extracted.get("page_count", 0),
                    "extracted_text": extracted.get("extracted_text", ""),
                    "parse_error": extracted.get("parse_error"),
                    "extracted": extracted,
                    "flags": validation["flags"],
                    "status": validation["status"],
                },
                conn=conn,
            )
            doc_record["canonical_status"] = canonical_status
            if extracted["rows"]:
                inv_type = "GSTR2B" if resolved_category == "GSTR_2B" else "PURCHASE"
                db.save_invoices(
                    document_id=doc_id,
                    client_id=client_id,
                    financial_year=financial_year,
                    period=resolved_period,
                    source_filename=filename,
                    rows=extracted["rows"],
                    invoice_type=inv_type,
                    conn=conn,
                )

        db.recompute_client_status(client_id, period=resolved_period, conn=conn)
        db.add_audit_log(
            client_id,
            "Document Intelligence Agent",
            f"Processed '{filename}' ({doc_type})",
            "PASSED (Client-Isolated)",
            f"Period: {resolved_period} • Status: {validation['status']} • Rows: {extracted['row_count']}",
            related_record_id=doc_record["id"],
            conn=conn,
        )

        auto_approval = None
        if validation["status"] != "Verified":
            flag_summary = "; ".join(f["message"] for f in validation["flags"])
            draft_content = (
                f"Dear {client['name']} Team, our check on '{filename}' ({resolved_period}) flagged: "
                f"{flag_summary} Please share a corrected copy for CA verification."
            )
            dedup_sig = f"doc:{client_id}:{resolved_period.lower()}:{extracted['file_hash']}:{validation['status']}"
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
        "document_category": resolved_category,
        "expected_period": resolved_period,
        "extracted_fields": {
            "gstin": extracted["gstins"][0] if extracted["gstins"] else client["gstin"],
            "document_type": doc_type,
            "period_checked": resolved_period,
            "row_count": extracted["row_count"],
            "invoices": extracted["invoices"],
            "total_taxable_value": extracted["total_taxable_value"],
            "preview_snippet": extracted["raw_preview"],
            "pages": extracted.get("pages", []),
            "ocr_required": extracted.get("ocr_required", False),
        },
        "flags": validation["flags"],
        "status": validation["status"],
        "canonical_status": canonical_status,
        "queued_approval": auto_approval,
    }
