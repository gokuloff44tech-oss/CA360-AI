"""Authoritative GST Reconciliation engine using exact integer paise and 4-layer duplicate checks."""

from __future__ import annotations

import re
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.documents.extractor import extract_document_data

BASE_DIR = Path(__file__).resolve().parents[2]
SAMPLE_PR = BASE_DIR / "sample_data" / "purchase_register_nov2026.csv"
SAMPLE_2B = BASE_DIR / "sample_data" / "gstr2b_export_nov2026.csv"

PAISE_FACTOR = Decimal("100")


def _to_paise(val: Any) -> Tuple[int, Optional[str]]:
    if val is None or val == "":
        return 0, "Missing taxable value"
    if isinstance(val, bool):
        return 0, f"Invalid taxable value '{val}'"
    try:
        cleaned = re.sub(r"(?i)(?:INR|Rs\.?|₹|,|\s)", "", str(val)).strip()
        dec = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return 0, f"Invalid taxable value '{val}'"
    if not dec.is_finite():
        return 0, f"Invalid taxable value '{val}'"
    paise = int((dec * PAISE_FACTOR).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if paise < 0:
        return paise, "Negative taxable value"
    return paise, None


def _paise_to_inr(paise: int) -> float:
    return float((Decimal(paise) / PAISE_FACTOR).quantize(Decimal("0.01")))


def _paise_to_str(paise: int) -> str:
    return f"{(Decimal(paise) / PAISE_FACTOR).quantize(Decimal('0.01')):.2f}"


def _fmt_inr(paise: int) -> str:
    dec = (Decimal(abs(paise)) / PAISE_FACTOR).quantize(Decimal("0.01"))
    if dec == dec.to_integral_value():
        return f"₹{int(dec):,}"
    return f"₹{dec:,.2f}"


def _norm_invoice(inv: str) -> str:
    """Normalize whitespace and case while preserving significant invoice punctuation (-, /)."""
    return re.sub(r"\s+", " ", (inv or "").strip().upper())


def _extract_supplier_id(row: Dict[str, Any]) -> str:
    return (row.get("supplier_id") or row.get("supplier_gstin") or "").strip().upper()


def _detect_multi_supplier_invoices(books_rows: List[Dict[str, Any]], gstr2b_rows: List[Dict[str, Any]]) -> set[str]:
    """Identify invoice IDs shared across distinct suppliers so they are never merged or flagged as duplicates."""
    suppliers_by_inv: Dict[str, set[str]] = {}
    for row in (*books_rows, *gstr2b_rows):
        inv = _norm_invoice(row.get("invoice_no") or row.get("original_invoice_id") or "")
        sup = _extract_supplier_id(row) or (row.get("supplier_name") or "").strip().upper()
        if inv and sup:
            suppliers_by_inv.setdefault(inv, set()).add(sup)
    return {inv for inv, sups in suppliers_by_inv.items() if len(sups) > 1}


def _row_group_key(row: Dict[str, Any], multi_supplier_invs: set[str]) -> Tuple[str, str]:
    inv = _norm_invoice(row.get("invoice_no") or row.get("original_invoice_id") or "")
    sup = _extract_supplier_id(row)
    if sup and (inv in multi_supplier_invs or True):
        # Always match on supplier_id/GSTIN when available unless one side omitted supplier_id completely.
        return (inv, sup)
    return (inv, "")


def reconcile_gst_records(
    books_rows: List[Dict[str, Any]],
    gstr2b_rows: List[Dict[str, Any]],
    client_id: str = "c1",
    period: str = "Nov 2026",
) -> Dict[str, Any]:
    """Authoritative Purchase Register vs GSTR-2B reconciliation engine."""
    multi_supplier_invs = _detect_multi_supplier_invoices(books_rows, gstr2b_rows)
    all_have_sup_id = all(bool(_extract_supplier_id(r)) for r in (*books_rows, *gstr2b_rows) if (r.get("invoice_no") or "").strip())

    def make_key(r: Dict[str, Any]) -> Tuple[str, str]:
        inv = _norm_invoice(r.get("invoice_no") or r.get("original_invoice_id") or "")
        if all_have_sup_id or inv in multi_supplier_invs:
            sup = _extract_supplier_id(r) or (r.get("supplier_name") or "").strip().upper()
            return (inv, sup)
        return (inv, "")

    books_groups: Dict[Tuple[str, str], List[Tuple[Dict[str, Any], int]]] = {}
    g2b_groups: Dict[Tuple[str, str], List[Tuple[Dict[str, Any], int]]] = {}
    invalid_rows: List[Dict[str, Any]] = []

    raw_books_total_paise = 0
    raw_gstr2b_total_paise = 0

    for idx, row in enumerate(books_rows, start=1):
        inv_raw = _norm_invoice(row.get("invoice_no") or row.get("original_invoice_id") or "")
        raw_val = row.get("taxable_value_str") if row.get("taxable_value_str") is not None else row.get("taxable_value")
        paise, val_err = _to_paise(raw_val)
        row_err = row.get("value_error") or val_err
        if not inv_raw or row_err:
            invalid_rows.append(
                {
                    "side": "books_rows",
                    "invoice_no": inv_raw or f"(ROW-{idx})",
                    "supplier": row.get("supplier_name", ""),
                    "supplier_id": _extract_supplier_id(row),
                    "source_row": row.get("source_row_number", idx + 1),
                    "books": _paise_to_inr(paise) if not row_err else None,
                    "gstr_2b": None,
                    "difference": 0.0,
                    "status": "Invalid Record",
                    "canonical_status": "INVALID_RECORD",
                    "severity": "error",
                    "reason": "Missing invoice_no" if not inv_raw else str(row_err),
                }
            )
            continue
        raw_books_total_paise += paise
        books_groups.setdefault(make_key(row), []).append((row, paise))

    for idx, row in enumerate(gstr2b_rows, start=1):
        inv_raw = _norm_invoice(row.get("invoice_no") or row.get("original_invoice_id") or "")
        raw_val = row.get("taxable_value_str") if row.get("taxable_value_str") is not None else row.get("taxable_value")
        paise, val_err = _to_paise(raw_val)
        row_err = row.get("value_error") or val_err
        if not inv_raw or row_err:
            invalid_rows.append(
                {
                    "side": "gstr2b_rows",
                    "invoice_no": inv_raw or f"(2B-ROW-{idx})",
                    "supplier": row.get("supplier_name", ""),
                    "supplier_id": _extract_supplier_id(row),
                    "source_row": row.get("source_row_number", idx + 1),
                    "books": None,
                    "gstr_2b": _paise_to_inr(paise) if not row_err else None,
                    "difference": 0.0,
                    "status": "Invalid Record",
                    "canonical_status": "INVALID_RECORD",
                    "severity": "error",
                    "reason": "Missing invoice_no in GSTR-2B" if not inv_raw else str(row_err),
                }
            )
            continue
        raw_gstr2b_total_paise += paise
        g2b_groups.setdefault(make_key(row), []).append((row, paise))

    all_keys = sorted(set(books_groups.keys()) | set(g2b_groups.keys()))
    result_rows: List[Dict[str, Any]] = []
    findings: List[Dict[str, Any]] = []

    matched_count = 0
    mismatched_count = 0
    missing_in_2b_count = 0
    missing_in_books_count = 0
    duplicate_rows_count = 0
    exception_count = len(invalid_rows)
    canonical_books_paise = 0
    canonical_g2b_paise = 0
    diff_notes: List[str] = []
    missing_notes: List[str] = []

    for inv_row in invalid_rows:
        result_rows.append(
            {
                "invoice_no": inv_row["invoice_no"],
                "supplier": inv_row["supplier"],
                "books": inv_row["books"],
                "gstr_2b": inv_row["gstr_2b"],
                "difference": inv_row["difference"],
                "status": inv_row["status"],
                "severity": inv_row["severity"],
            }
        )
        findings.append(
            {
                "finding_id": f"F-{uuid.uuid4().hex[:6].upper()}",
                "invoice_id": inv_row["invoice_no"],
                "supplier_id": inv_row["supplier_id"],
                "status": "INVALID_RECORD",
                "severity": "HIGH",
                "books_value": None,
                "gstr2b_value": None,
                "difference": None,
                "source_row_number": inv_row["source_row"],
                "explanation": inv_row["reason"],
                "recommended_action": "Correct invalid invoice field in source register before re-running.",
            }
        )
        result_rows[-1]["finding_id"] = findings[-1]["finding_id"]
        result_rows[-1][inv_row["side"]] = [inv_row["source_row"]]
        result_rows[-1]["supplier_id"] = inv_row["supplier_id"]
        diff_notes.append(f"invalid record on {inv_row['invoice_no']}")

    for key in all_keys:
        before = len(findings)
        b_entries = books_groups.get(key, [])
        g_entries = g2b_groups.get(key, [])

        ref_row = b_entries[0][0] if b_entries else g_entries[0][0]
        display_inv = _norm_invoice(ref_row.get("invoice_no") or ref_row.get("original_invoice_id") or "")
        supplier = ref_row.get("supplier_name") or _extract_supplier_id(ref_row)
        sup_id = _extract_supplier_id(ref_row)

        b_sum_paise: Optional[int] = sum(p for _, p in b_entries) if b_entries else None
        g_sum_paise: Optional[int] = sum(p for _, p in g_entries) if g_entries else None
        b_primary_paise: Optional[int] = b_entries[0][1] if b_entries else None
        g_primary_paise: Optional[int] = g_entries[0][1] if g_entries else None

        if b_entries:
            b_distinct = {(r.get("invoice_date", ""), p) for r, p in b_entries}
            if len(b_distinct) == 1:
                canonical_books_paise += b_entries[0][1]
            else:
                canonical_books_paise += b_sum_paise or 0

        if g_entries:
            g_distinct = {(r.get("invoice_date", ""), p) for r, p in g_entries}
            if len(g_distinct) == 1:
                canonical_g2b_paise += g_entries[0][1]
            else:
                canonical_g2b_paise += g_sum_paise or 0

        b_val = _paise_to_inr(b_sum_paise) if b_sum_paise is not None else None
        g_val = _paise_to_inr(g_sum_paise) if g_sum_paise is not None else None

        if len(b_entries) > 1:
            duplicate_rows_count += len(b_entries) - 1
            b_distinct = {(r.get("invoice_date", ""), p) for r, p in b_entries}
            is_conflicting = len(b_distinct) > 1
            status = "Duplicate in Books"
            canonical_status = "AMBIGUOUS_MATCH" if is_conflicting else "DUPLICATE_IN_BOOKS"
            severity = "error"
            diff_paise = (b_sum_paise or 0) - (g_sum_paise or 0)
            exception_count += 1
            diff_notes.append(f"duplicate entry on {display_inv}")
            findings.append(
                {
                    "finding_id": f"F-{uuid.uuid4().hex[:6].upper()}",
                    "invoice_id": display_inv,
                    "supplier_id": sup_id,
                    "status": canonical_status,
                    "severity": "HIGH",
                    "books_value": _paise_to_str(b_sum_paise or 0),
                    "gstr2b_value": _paise_to_str(g_sum_paise) if g_sum_paise is not None else None,
                    "difference": _paise_to_str(diff_paise),
                    "source_row_number": b_entries[0][0].get("source_row_number"),
                    "explanation": (
                        f"Conflicting duplicate rows ({len(b_entries)} occurrences) for {display_inv}."
                        if is_conflicting
                        else f"Identical duplicate entry ({len(b_entries)} occurrences) for {display_inv} in Purchase Register."
                    ),
                    "recommended_action": "Verify whether double posting occurred and retain a single valid entry.",
                }
            )
            # Compare canonical unique entry against GSTR-2B when duplicates are identical
            if not is_conflicting:
                if g_entries and b_primary_paise == g_primary_paise:
                    matched_count += 1
                elif g_entries and b_primary_paise != g_primary_paise:
                    mismatched_count += 1
                elif not g_entries:
                    missing_in_2b_count += 1
        elif len(g_entries) > 1:
            duplicate_rows_count += len(g_entries) - 1
            status = "Duplicate in 2B"
            severity = "error"
            diff_paise = (b_sum_paise or 0) - (g_sum_paise or 0)
            exception_count += 1
            diff_notes.append(f"duplicate 2B entry on {display_inv}")
            findings.append(
                {
                    "finding_id": f"F-{uuid.uuid4().hex[:6].upper()}",
                    "invoice_id": display_inv,
                    "supplier_id": sup_id,
                    "status": "DUPLICATE_IN_2B",
                    "severity": "HIGH",
                    "books_value": _paise_to_str(b_sum_paise) if b_sum_paise is not None else None,
                    "gstr2b_value": _paise_to_str(g_sum_paise or 0),
                    "difference": _paise_to_str(diff_paise),
                    "source_row_number": g_entries[0][0].get("source_row_number"),
                    "explanation": f"Invoice {display_inv} appears {len(g_entries)} times in GSTR-2B.",
                    "recommended_action": "Verify supplier GSTR-1 entries and confirm single valid credit record.",
                }
            )
        elif b_sum_paise is not None and g_sum_paise is None:
            status = "Missing in 2B"
            severity = "error"
            diff_paise = b_sum_paise
            exception_count += 1
            missing_in_2b_count += 1
            missing_notes.append(display_inv)
            findings.append(
                {
                    "finding_id": f"F-{uuid.uuid4().hex[:6].upper()}",
                    "invoice_id": display_inv,
                    "supplier_id": sup_id,
                    "status": "MISSING_IN_2B",
                    "severity": "HIGH",
                    "books_value": _paise_to_str(b_sum_paise),
                    "gstr2b_value": None,
                    "difference": None,
                    "source_row_number": b_entries[0][0].get("source_row_number"),
                    "explanation": f"Invoice {display_inv} (INR {_paise_to_str(b_sum_paise)}) is in Purchase Register but absent in GSTR-2B.",
                    "recommended_action": "Request supplier GSTR-1 filing confirmation; do not treat as confirmed tax loss.",
                }
            )
        elif b_sum_paise is None and g_sum_paise is not None:
            status = "Missing in Books"
            severity = "warning"
            diff_paise = -g_sum_paise
            exception_count += 1
            missing_in_books_count += 1
            diff_notes.append(f"{display_inv} missing in books")
            findings.append(
                {
                    "finding_id": f"F-{uuid.uuid4().hex[:6].upper()}",
                    "invoice_id": display_inv,
                    "supplier_id": sup_id,
                    "status": "MISSING_IN_BOOKS",
                    "severity": "MEDIUM",
                    "books_value": None,
                    "gstr2b_value": _paise_to_str(g_sum_paise),
                    "difference": _paise_to_str(diff_paise),
                    "source_row_number": g_entries[0][0].get("source_row_number"),
                    "explanation": f"Invoice {display_inv} (INR {_paise_to_str(g_sum_paise)}) is in GSTR-2B but missing in Purchase Register.",
                    "recommended_action": "Verify whether purchase voucher was omitted from books.",
                }
            )
        else:
            diff_paise = (b_sum_paise or 0) - (g_sum_paise or 0)
            if diff_paise == 0:
                status = "Matched"
                severity = "success"
                matched_count += 1
            else:
                status = f"{_fmt_inr(diff_paise)} difference"
                severity = "warning"
                exception_count += 1
                mismatched_count += 1
                diff_notes.append(f"the {_fmt_inr(diff_paise)} difference on {display_inv}")
                findings.append(
                    {
                        "finding_id": f"F-{uuid.uuid4().hex[:6].upper()}",
                        "invoice_id": display_inv,
                        "supplier_id": sup_id,
                        "status": "VALUE_MISMATCH",
                        "severity": "MEDIUM",
                        "books_value": _paise_to_str(b_sum_paise or 0),
                        "gstr2b_value": _paise_to_str(g_sum_paise or 0),
                        "difference": _paise_to_str(diff_paise),
                        "source_row_number": b_entries[0][0].get("source_row_number"),
                        "explanation": (
                            f"Taxable value mismatch on {display_inv}: Books INR {_paise_to_str(b_sum_paise or 0)} "
                            f"vs GSTR-2B INR {_paise_to_str(g_sum_paise or 0)} (difference INR {_paise_to_str(diff_paise)})."
                        ),
                        "recommended_action": "Verify original tax invoice and credit/debit notes for CA review.",
                    }
                )

        result_rows.append(
            {
                "invoice_no": display_inv,
                "supplier_id": sup_id,
                "finding_id": findings[before]["finding_id"] if len(findings) > before else None,
                "books_rows": [r.get("source_row_number") for r, _ in b_entries],
                "gstr2b_rows": [r.get("source_row_number") for r, _ in g_entries],
                "supplier": supplier,
                "books": b_val,
                "gstr_2b": g_val,
                "difference": _paise_to_inr(diff_paise),
                "status": status,
                "severity": severity,
            }
        )

    variance_paise = raw_books_total_paise - raw_gstr2b_total_paise
    canonical_variance_paise = canonical_books_paise - canonical_g2b_paise

    if exception_count == 0:
        draft_action = "All invoices matched cleanly between Purchase Register and GSTR-2B. Ready for CA filing approval."
    else:
        parts = []
        if missing_notes:
            parts.append(f"request missing invoice evidence ({', '.join(missing_notes[:5])})")
        if diff_notes:
            parts.append(f"review {' and '.join(diff_notes[:5])}")
        draft_action = f"{' and '.join(parts).capitalize()} before CA approval."

    unique_exceptions = mismatched_count + missing_in_2b_count + missing_in_books_count + len(invalid_rows)
    summary = {
        "purchase_total": _paise_to_str(raw_books_total_paise),
        "gstr2b_total": _paise_to_str(raw_gstr2b_total_paise),
        "canonical_purchase_total": _paise_to_str(canonical_books_paise),
        "canonical_gstr2b_total": _paise_to_str(canonical_g2b_paise),
        "matched": matched_count,
        "mismatched": mismatched_count,
        "missing_in_2b": missing_in_2b_count,
        "missing_in_books": missing_in_books_count,
        "duplicate_rows": duplicate_rows_count,
        "unique_exceptions": unique_exceptions,
        "total_exceptions": unique_exceptions,
        "difference": _paise_to_str(variance_paise),
        "canonical_difference": _paise_to_str(canonical_variance_paise),
    }

    run_id = f"rec-{uuid.uuid4().hex[:8]}"
    return {
        "id": run_id,
        "run_id": run_id,
        "client_id": client_id,
        "period": period,
        "total_records": len(result_rows),
        "matched_count": matched_count,
        "exception_count": exception_count,
        "books_total": _paise_to_inr(raw_books_total_paise),
        "gstr2b_total": _paise_to_inr(raw_gstr2b_total_paise),
        "variance": _paise_to_inr(variance_paise),
        "rows": result_rows,
        "summary": summary,
        "findings": findings,
        "draft_action": draft_action,
    }


def run_demo_reconciliation(client_id: str = "c1", period: str = "Nov 2026") -> Dict[str, Any]:
    """Run deterministic reconciliation on the sample Nov 2026 CSV datasets."""
    pr_bytes = SAMPLE_PR.read_bytes()
    g2b_bytes = SAMPLE_2B.read_bytes()
    pr_data = extract_document_data(SAMPLE_PR.name, pr_bytes)
    g2b_data = extract_document_data(SAMPLE_2B.name, g2b_bytes)
    return reconcile_gst_records(
        pr_data["rows"],
        g2b_data["rows"],
        client_id=client_id,
        period=period,
    )
