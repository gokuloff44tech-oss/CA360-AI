"""Rule-based audit and financial verification engine (prioritization only, non-statutory)."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

from app.database import db

VERIFICATION_DISCLAIMER = (
    "Rule-based verification findings assist CA workflow prioritization only "
    "and do not constitute a certified statutory audit conclusion."
)


def run_verification_for_client(client_id: str, period: str) -> List[Dict[str, Any]]:
    """Run rule-based checks across parsed invoices, documents, and checklists for client/period."""
    docs = db.list_documents(client_id=client_id, period=period)
    findings: List[Dict[str, Any]] = []

    seen_exact: Dict[tuple[str, str, str], Dict[str, Any]] = {}
    seen_potential: Dict[tuple[str, str, str, int], str] = {}

    for doc in docs:
        doc_id = doc["id"]
        duplicate_scope = doc.get("document_category") or doc.get("doc_type") or doc_id
        if doc.get("parse_error"):
            findings.append(
                {
                    "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                    "client_id": client_id,
                    "document_id": doc_id,
                    "period": period,
                    "category": "CORRUPT_OR_UNREADABLE_FILE",
                    "severity": "HIGH",
                    "invoice_id": "",
                    "explanation": doc["parse_error"],
                    "source_document_id": doc_id,
                    "source_row_number": None,
                    "original_value": doc["filename"],
                    "compared_value": None,
                    "recommended_action": "Request a clean, uncorrupted export from client.",
                    "review_status": "OPEN",
                }
            )

        invoices = db.list_invoices_for_document(doc_id)
        for inv in invoices:
            row_num = inv["source_row_number"]
            orig_inv = inv["original_invoice_id"]
            sup_id = inv["supplier_id"]
            paise = inv["taxable_value_paise"]

            if not orig_inv:
                findings.append(
                    {
                        "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                        "client_id": client_id,
                        "document_id": doc_id,
                        "period": period,
                        "category": "MISSING_INVOICE_NUMBER",
                        "severity": "HIGH",
                        "invoice_id": "",
                        "explanation": f"Row {row_num} in {doc['filename']} is missing an invoice number.",
                        "source_document_id": doc_id,
                        "source_row_number": row_num,
                        "original_value": None,
                        "compared_value": None,
                        "recommended_action": "Obtain tax invoice copy and populate invoice ID.",
                        "review_status": "OPEN",
                    }
                )
            if not sup_id:
                findings.append(
                    {
                        "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                        "client_id": client_id,
                        "document_id": doc_id,
                        "period": period,
                        "category": "MISSING_SUPPLIER_IDENTIFIER",
                        "severity": "HIGH",
                        "invoice_id": orig_inv,
                        "explanation": f"Row {row_num} ({orig_inv or 'unknown'}) is missing supplier ID/GSTIN.",
                        "source_document_id": doc_id,
                        "source_row_number": row_num,
                        "original_value": None,
                        "compared_value": None,
                        "recommended_action": "Verify supplier master GSTIN/ID on source tax invoice.",
                        "review_status": "OPEN",
                    }
                )
            if paise <= 0 or any("taxable_value" in e for e in inv.get("validation_errors", [])):
                findings.append(
                    {
                        "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                        "client_id": client_id,
                        "document_id": doc_id,
                        "period": period,
                        "category": "INVALID_MONETARY_VALUE",
                        "severity": "HIGH",
                        "invoice_id": orig_inv,
                        "explanation": f"Invalid or non-positive taxable value on row {row_num} ({orig_inv or 'unknown'}).",
                        "source_document_id": doc_id,
                        "source_row_number": row_num,
                        "original_value": inv["taxable_value_str"],
                        "compared_value": None,
                        "recommended_action": "Verify taxable value against original invoice.",
                        "review_status": "OPEN",
                    }
                )
            if any("invoice_date" in e for e in inv.get("validation_errors", [])) or not inv["invoice_date"]:
                findings.append(
                    {
                        "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                        "client_id": client_id,
                        "document_id": doc_id,
                        "period": period,
                        "category": "INVALID_OR_MISSING_DATE",
                        "severity": "MEDIUM",
                        "invoice_id": orig_inv,
                        "explanation": f"Missing or invalid invoice date on row {row_num} ({orig_inv or 'unknown'}).",
                        "source_document_id": doc_id,
                        "source_row_number": row_num,
                        "original_value": inv["invoice_date"] or None,
                        "compared_value": None,
                        "recommended_action": "Populate YYYY-MM-DD invoice date from source document.",
                        "review_status": "OPEN",
                    }
                )

            tax_sum = inv["taxable_value_paise"] + inv["cgst_paise"] + inv["sgst_paise"] + inv["igst_paise"]
            if inv["total_amount_paise"] != tax_sum:
                findings.append(
                    {
                        "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                        "client_id": client_id,
                        "document_id": doc_id,
                        "period": period,
                        "category": "ARITHMETIC_INCONSISTENCY",
                        "severity": "MEDIUM",
                        "invoice_id": orig_inv,
                        "explanation": f"Taxable + taxes ({tax_sum / 100:.2f}) differs from total ({inv['total_amount_paise'] / 100:.2f}).",
                        "source_document_id": doc_id,
                        "source_row_number": row_num,
                        "original_value": f"{inv['total_amount_paise'] / 100:.2f}",
                        "compared_value": f"{tax_sum / 100:.2f}",
                        "recommended_action": "Recalculate invoice line items and GST components.",
                        "review_status": "OPEN",
                    }
                )

            if orig_inv and sup_id:
                dup_key = (duplicate_scope, sup_id, inv["normalized_invoice_id"])
                if dup_key in seen_exact:
                    prev = seen_exact[dup_key]
                    conflict = prev["taxable_value_paise"] != paise or prev["invoice_date"] != inv["invoice_date"]
                    findings.append(
                        {
                            "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                            "client_id": client_id,
                            "document_id": doc_id,
                            "period": period,
                            "category": "CONFLICTING_DUPLICATE_INVOICE" if conflict else "DUPLICATE_INVOICE",
                            "severity": "HIGH",
                            "invoice_id": orig_inv,
                            "explanation": f"{'Conflicting' if conflict else 'Identical'} duplicate invoice {orig_inv} for supplier {sup_id} (row {row_num}).",
                            "source_document_id": doc_id,
                            "source_row_number": row_num,
                            "original_value": inv["taxable_value_str"],
                            "compared_value": prev["taxable_value_str"],
                            "recommended_action": "Do not auto-resolve conflicting duplicates; verify original voucher.",
                            "review_status": "OPEN",
                        }
                    )
                else:
                    seen_exact[dup_key] = inv

                if inv["invoice_date"]:
                    pot_key = (duplicate_scope, sup_id, inv["invoice_date"], paise)
                    if pot_key in seen_potential and seen_potential[pot_key] != inv["normalized_invoice_id"]:
                        findings.append(
                            {
                                "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                                "client_id": client_id,
                                "document_id": doc_id,
                                "period": period,
                                "category": "POTENTIAL_DUPLICATE",
                                "severity": "MEDIUM",
                                "invoice_id": orig_inv,
                                "explanation": f"Potential duplicate with {seen_potential[pot_key]} (same supplier, date, and amount).",
                                "source_document_id": doc_id,
                                "source_row_number": row_num,
                                "original_value": orig_inv,
                                "compared_value": seen_potential[pot_key],
                                "recommended_action": "Check if two invoice numbers correspond to the same transaction.",
                                "review_status": "OPEN",
                            }
                        )
                    else:
                        seen_potential[pot_key] = inv["normalized_invoice_id"]

    missing_summary = db.get_missing_documents_summary(client_id, period=period)
    for item in missing_summary.get("missing_documents", []):
        findings.append(
            {
                "id": f"F-{uuid.uuid4().hex[:8].upper()}",
                "client_id": client_id,
                "document_id": None,
                "period": period,
                "category": "MISSING_SUPPORTING_DOCUMENT",
                "severity": "MEDIUM",
                "invoice_id": "",
                "explanation": f"Required supporting record missing for {period}: {item}.",
                "source_document_id": None,
                "source_row_number": None,
                "original_value": item,
                "compared_value": None,
                "recommended_action": "Request missing document from client before final CA sign-off.",
                "review_status": "OPEN",
            }
        )

    if findings:
        db.save_findings(findings)
    return findings
