"""Document classifier for CA360 AI uploads."""

from __future__ import annotations

from typing import Any, Dict


def classify_document(filename: str, extracted: Dict[str, Any]) -> str:
    fname = (filename or "").lower()
    preview = (extracted.get("raw_preview") or "").lower()
    rows = extracted.get("rows") or []

    if "2b" in fname or "gstr2b" in fname or "gstr-2b" in preview or any(r.get("ims_status") for r in rows):
        return "gstr2b_export"
    if "purchase" in fname or "register" in fname or (rows and "invoice_no" in rows[0]):
        return "purchase_register"
    if "bank" in fname or "statement" in fname or "ifsc" in preview:
        return "bank_statement"
    if "challan" in fname or "281" in fname or "tds" in fname:
        return "tds_challan"
    if "notice" in fname or "show cause" in preview or "section" in preview:
        return "tax_notice"
    if "invoice" in fname or "tax invoice" in preview:
        return "gst_invoice"
    return "financial_record"
