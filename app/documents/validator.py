"""Deterministic document validator for missing fields, period mismatch, OCR gaps, and duplicates."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_MONTH_ALIASES = {
    "jan": "january",
    "01": "january",
    "feb": "february",
    "02": "february",
    "mar": "march",
    "03": "march",
    "apr": "april",
    "04": "april",
    "may": "may",
    "05": "may",
    "jun": "june",
    "06": "june",
    "jul": "july",
    "07": "july",
    "aug": "august",
    "08": "august",
    "sep": "september",
    "sept": "september",
    "09": "september",
    "oct": "october",
    "10": "october",
    "nov": "november",
    "11": "november",
    "dec": "december",
    "12": "december",
}


def _norm_invoice(inv: str) -> str:
    return re.sub(r"\s+", " ", (inv or "").strip().upper())


def _normalize_period_tokens(period: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", (period or "").lower())
    mapped = [_MONTH_ALIASES.get(t, t) for t in tokens]
    return " ".join(sorted(mapped))


def _periods_match(row_period: str, expected_period: str) -> bool:
    if not expected_period or not row_period:
        return True
    norm_row = _normalize_period_tokens(row_period)
    norm_exp = _normalize_period_tokens(expected_period)
    return norm_exp == norm_row or norm_exp in norm_row or norm_row in norm_exp


def validate_document(
    extracted: Dict[str, Any],
    doc_type: str,
    expected_period: str,
    existing_duplicate_doc: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate extracted document fields, duplicate invoices, missing metadata, and periods."""
    flags: List[Dict[str, Any]] = []
    fname = (extracted.get("filename") or "").lower()
    raw_preview = extracted.get("raw_preview") or ""
    rows = extracted.get("rows") or []
    size_bytes = extracted.get("file_size_bytes", 0)
    parse_error = extracted.get("parse_error")
    missing_columns = extracted.get("missing_columns") or []
    dup_headers = extracted.get("duplicate_headers") or []

    if size_bytes < 25:
        flags.append(
            {
                "severity": "error",
                "code": "EMPTY_OR_CORRUPT",
                "message": "Uploaded file is empty or too small to contain valid accounting records.",
            }
        )

    if parse_error:
        flags.append(
            {
                "severity": "error",
                "code": "CORRUPT_OR_UNREADABLE_FILE",
                "message": parse_error,
            }
        )

    if extracted.get("ocr_required"):
        flags.append(
            {
                "severity": "warning",
                "code": "OCR_REQUIRED",
                "message": "OCR required. Reliable text extraction is unavailable.",
            }
        )

    if dup_headers:
        flags.append(
            {
                "severity": "error",
                "code": "DUPLICATE_HEADERS",
                "message": f"Duplicate column header(s) detected: {', '.join(dup_headers)}.",
            }
        )

    if missing_columns:
        flags.append(
            {
                "severity": "error",
                "code": "MISSING_REQUIRED_COLUMNS",
                "message": f"Missing required tabular column(s): {', '.join(missing_columns)}.",
            }
        )

    if extracted.get("is_tabular") and not rows and not parse_error and size_bytes >= 25:
        flags.append(
            {
                "severity": "error",
                "code": "NO_DATA_ROWS",
                "message": "Tabular file contains headers or text but zero accounting data rows.",
            }
        )

    if existing_duplicate_doc:
        flags.append(
            {
                "severity": "error",
                "code": "DUPLICATE_FILE_HASH",
                "message": f"Identical file already uploaded as '{existing_duplicate_doc['filename']}' on {existing_duplicate_doc['uploaded_at']}.",
            }
        )

    seen_invoices: Dict[tuple[str, str], Dict[str, Any]] = {}
    dup_invoices: List[str] = []
    conflicting_duplicates: List[str] = []
    missing_field_rows: List[str] = []
    period_mismatches: List[str] = []

    for idx, r in enumerate(rows, start=1):
        inv = (r.get("invoice_no") or "").strip()
        norm_inv = _norm_invoice(inv)
        sup_key = (r.get("supplier_id") or r.get("supplier_gstin") or r.get("supplier_name") or "").strip().upper()
        if not inv:
            missing_field_rows.append(f"Row {idx}: missing invoice_no")
        else:
            key = (norm_inv, sup_key)
            if key in seen_invoices:
                prev = seen_invoices[key]
                dup_invoices.append(inv)
                if prev.get("taxable_value_paise") != r.get("taxable_value_paise") or prev.get("invoice_date") != r.get("invoice_date"):
                    conflicting_duplicates.append(inv)
            else:
                seen_invoices[key] = r

        if not r.get("invoice_date"):
            missing_field_rows.append(f"Row {idx} ({inv or 'unknown'}): missing invoice_date")
        elif r.get("date_error"):
            missing_field_rows.append(f"Row {idx} ({inv or 'unknown'}): {r['date_error']}")
        if not sup_key:
            missing_field_rows.append(f"Row {idx} ({inv or 'unknown'}): missing supplier_id/gstin")
        if r.get("value_error") or float(r.get("taxable_value") or 0) <= 0:
            missing_field_rows.append(
                f"Row {idx} ({inv or 'unknown'}): {r.get('value_error') or 'invalid taxable_value'}"
            )

        row_period = (r.get("period") or "").strip()
        if row_period and not _periods_match(row_period, expected_period):
            period_mismatches.append(f"{inv or f'Row {idx}'} has period '{row_period}' (expected '{expected_period}')")

    if dup_invoices:
        flags.append(
            {
                "severity": "error",
                "code": "DUPLICATE_INVOICE",
                "message": f"Duplicate invoice entries detected: {', '.join(sorted(set(dup_invoices)))}.",
            }
        )

    if conflicting_duplicates:
        flags.append(
            {
                "severity": "error",
                "code": "CONFLICTING_DUPLICATE_INVOICE",
                "message": f"Conflicting duplicate values/dates detected on: {', '.join(sorted(set(conflicting_duplicates)))}.",
            }
        )

    if missing_field_rows:
        flags.append(
            {
                "severity": "warning",
                "code": "MISSING_REQUIRED_FIELDS",
                "message": f"Incomplete metadata detected: {'; '.join(missing_field_rows[:3])}.",
            }
        )

    if period_mismatches:
        flags.append(
            {
                "severity": "warning",
                "code": "PERIOD_MISMATCH",
                "message": f"Wrong period detected: {'; '.join(period_mismatches[:2])}.",
            }
        )
    elif not rows and expected_period and not parse_error and not extracted.get("ocr_required"):
        norm_search = _normalize_period_tokens(fname + " " + raw_preview)
        norm_exp = _normalize_period_tokens(expected_period)
        if norm_exp not in norm_search:
            flags.append(
                {
                    "severity": "warning",
                    "code": "PERIOD_MISMATCH",
                    "message": f"Expected period '{expected_period}' not verified inside '{extracted.get('filename')}'.",
                }
            )

    if not flags:
        flags.append(
            {
                "severity": "success",
                "code": "READY",
                "message": f"Document classified as '{doc_type}' and verified for {expected_period}.",
            }
        )

    has_error = any(f["severity"] == "error" for f in flags)
    has_warning = any(f["severity"] == "warning" for f in flags)
    status = "Error" if has_error else ("Exceptions Flagged" if has_warning else "Verified")

    return {
        "status": status,
        "flags": flags,
        "duplicate_invoices": sorted(set(dup_invoices)),
        "conflicting_duplicates": sorted(set(conflicting_duplicates)),
        "missing_fields": missing_field_rows,
        "period_mismatches": period_mismatches,
    }
