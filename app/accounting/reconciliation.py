"""Deterministic Purchase Register vs GSTR-2B reconciliation engine using exact integer paise."""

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
    """Convert numeric/string INR amount into exact integer paise."""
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


def _fmt_inr(paise: int) -> str:
    dec = (Decimal(abs(paise)) / PAISE_FACTOR).quantize(Decimal("0.01"))
    if dec == dec.to_integral_value():
        return f"₹{int(dec):,}"
    return f"₹{dec:,.2f}"


def _norm_invoice(inv: str) -> str:
    return re.sub(r"[\s\-_/\\.]", "", (inv or "").strip().upper())


def _has_multi_gstin_collision(books_rows: List[Dict[str, Any]], gstr2b_rows: List[Dict[str, Any]]) -> set[str]:
    """Identify invoice numbers shared across multiple distinct GSTINs so they don't collide."""
    gstins_by_inv: Dict[str, set[str]] = {}
    for row in (*books_rows, *gstr2b_rows):
        norm_inv = _norm_invoice(row.get("invoice_no") or "")
        gstin = (row.get("supplier_gstin") or "").strip().upper()
        if norm_inv and gstin:
            gstins_by_inv.setdefault(norm_inv, set()).add(gstin)
    return {inv for inv, gstins in gstins_by_inv.items() if len(gstins) > 1}


def _row_group_key(row: Dict[str, Any], multi_gstin_invs: set[str]) -> Tuple[str, str]:
    norm_inv = _norm_invoice(row.get("invoice_no") or "")
    if norm_inv in multi_gstin_invs:
        gstin = (row.get("supplier_gstin") or "").strip().upper()
        return (norm_inv, gstin)
    return (norm_inv, "")


def reconcile_gst_records(
    books_rows: List[Dict[str, Any]],
    gstr2b_rows: List[Dict[str, Any]],
    client_id: str = "c1",
    period: str = "Nov 2026",
) -> Dict[str, Any]:
    """Reconcile Purchase Register vs GSTR-2B using integer paise and full duplicate/invalid tracking."""
    multi_gstin_invs = _has_multi_gstin_collision(books_rows, gstr2b_rows)

    books_groups: Dict[Tuple[str, str], List[Tuple[Dict[str, Any], int]]] = {}
    g2b_groups: Dict[Tuple[str, str], List[Tuple[Dict[str, Any], int]]] = {}
    invalid_rows: List[Dict[str, Any]] = []

    books_total_paise = 0
    gstr2b_total_paise = 0

    for idx, row in enumerate(books_rows, start=1):
        inv_raw = (row.get("invoice_no") or "").strip().upper()
        raw_val = row.get("taxable_value_str") if row.get("taxable_value_str") is not None else row.get("taxable_value")
        paise, val_err = _to_paise(raw_val)
        row_err = row.get("value_error") or val_err
        if not inv_raw or row_err:
            invalid_rows.append(
                {
                    "invoice_no": inv_raw or f"(ROW-{idx})",
                    "supplier": row.get("supplier_name", ""),
                    "books": _paise_to_inr(paise) if not row_err else None,
                    "gstr_2b": None,
                    "difference": 0.0,
                    "status": "Invalid Record",
                    "severity": "error",
                    "reason": "Missing invoice_no" if not inv_raw else str(row_err),
                }
            )
            continue
        books_total_paise += paise
        books_groups.setdefault(_row_group_key(row, multi_gstin_invs), []).append((row, paise))

    for idx, row in enumerate(gstr2b_rows, start=1):
        inv_raw = (row.get("invoice_no") or "").strip().upper()
        raw_val = row.get("taxable_value_str") if row.get("taxable_value_str") is not None else row.get("taxable_value")
        paise, val_err = _to_paise(raw_val)
        row_err = row.get("value_error") or val_err
        if not inv_raw or row_err:
            invalid_rows.append(
                {
                    "invoice_no": inv_raw or f"(2B-ROW-{idx})",
                    "supplier": row.get("supplier_name", ""),
                    "books": None,
                    "gstr_2b": _paise_to_inr(paise) if not row_err else None,
                    "difference": 0.0,
                    "status": "Invalid Record",
                    "severity": "error",
                    "reason": "Missing invoice_no in GSTR-2B" if not inv_raw else str(row_err),
                }
            )
            continue
        gstr2b_total_paise += paise
        g2b_groups.setdefault(_row_group_key(row, multi_gstin_invs), []).append((row, paise))

    all_keys = sorted(set(books_groups.keys()) | set(g2b_groups.keys()))
    result_rows: List[Dict[str, Any]] = []
    matched_count = 0
    exception_count = len(invalid_rows)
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
        diff_notes.append(f"invalid record on {inv_row['invoice_no']}")

    for key in all_keys:
        b_entries = books_groups.get(key, [])
        g_entries = g2b_groups.get(key, [])

        ref_row = (b_entries[0][0] if b_entries else g_entries[0][0])
        display_inv = (ref_row.get("invoice_no") or "").strip().upper()
        supplier = ref_row.get("supplier_name", "")

        b_paise: Optional[int] = sum(p for _, p in b_entries) if b_entries else None
        g_paise: Optional[int] = sum(p for _, p in g_entries) if g_entries else None
        b_val = _paise_to_inr(b_paise) if b_paise is not None else None
        g_val = _paise_to_inr(g_paise) if g_paise is not None else None

        if len(b_entries) > 1:
            status = "Duplicate in Books"
            severity = "error"
            diff_paise = (b_paise or 0) - (g_paise or 0)
            exception_count += 1
            diff_notes.append(f"duplicate entry on {display_inv}")
        elif len(g_entries) > 1:
            status = "Duplicate in 2B"
            severity = "error"
            diff_paise = (b_paise or 0) - (g_paise or 0)
            exception_count += 1
            diff_notes.append(f"duplicate 2B entry on {display_inv}")
        elif b_paise is not None and g_paise is None:
            status = "Missing in 2B"
            severity = "error"
            diff_paise = b_paise
            exception_count += 1
            missing_notes.append(display_inv)
        elif b_paise is None and g_paise is not None:
            status = "Missing in Books"
            severity = "warning"
            diff_paise = -g_paise
            exception_count += 1
            diff_notes.append(f"{display_inv} missing in books")
        else:
            diff_paise = (b_paise or 0) - (g_paise or 0)
            if diff_paise == 0:
                status = "Matched"
                severity = "success"
                matched_count += 1
            else:
                status = f"{_fmt_inr(diff_paise)} difference"
                severity = "warning"
                exception_count += 1
                diff_notes.append(f"the {_fmt_inr(diff_paise)} difference on {display_inv}")

        result_rows.append(
            {
                "invoice_no": display_inv,
                "supplier": supplier,
                "books": b_val,
                "gstr_2b": g_val,
                "difference": _paise_to_inr(diff_paise),
                "status": status,
                "severity": severity,
            }
        )

    variance_paise = books_total_paise - gstr2b_total_paise

    if exception_count == 0:
        draft_action = "All invoices matched cleanly between Purchase Register and GSTR-2B. Ready for CA filing approval."
    else:
        parts = []
        if missing_notes:
            parts.append(f"request missing invoice evidence ({', '.join(missing_notes)})")
        if diff_notes:
            parts.append(f"review {' and '.join(diff_notes)}")
        draft_action = f"{' and '.join(parts).capitalize()} before CA approval."

    return {
        "id": f"rec-{uuid.uuid4().hex[:8]}",
        "client_id": client_id,
        "period": period,
        "total_records": len(result_rows),
        "matched_count": matched_count,
        "exception_count": exception_count,
        "books_total": _paise_to_inr(books_total_paise),
        "gstr2b_total": _paise_to_inr(gstr2b_total_paise),
        "variance": _paise_to_inr(variance_paise),
        "rows": result_rows,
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
