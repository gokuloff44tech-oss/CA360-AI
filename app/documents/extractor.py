"""Document extraction engine for CSV, Excel (.xlsx), PDF, and text invoices/statements."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

GSTIN_REGEX = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
INV_REGEX = re.compile(r"\bINV[-_/]?\d{2,6}\b", re.IGNORECASE)
DATE_REGEX = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{2}[-/]\d{2}[-/]\d{4}\b")
AMOUNT_REGEX = re.compile(r"(?:INR|Rs\.?|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xlsm", ".pdf", ".txt", ".json", ".jpg", ".jpeg", ".png"}
TABULAR_EXTENSIONS = {".csv", ".xlsx", ".xlsm"}

_INVOICE_KEYS = ("invoice_no", "invoice_id", "invoice", "inv_no", "invoice_number", "bill_no", "bill_number")
_SUPPLIER_KEYS = ("supplier_name", "supplier", "party", "party_name", "vendor", "vendor_name")
_GSTIN_KEYS = ("supplier_gstin", "gstin", "party_gstin")
_TAXABLE_KEYS = ("taxable_value", "taxable_amount", "taxable", "amount", "value", "books")
_TAX_KEYS = ("tax_amount", "gst", "tax")
_DATE_KEYS = ("invoice_date", "date")
_PERIOD_KEYS = ("period", "tax_period", "return_period")
_IMS_KEYS = ("ims_status", "ims")


def compute_sha256(content: bytes) -> str:
    """Compute SHA-256 hex digest of raw file bytes."""
    return hashlib.sha256(content).hexdigest()


def _normalize_header(header: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(header or "").strip().lower()).strip("_")


def _pick(norm_row: Dict[str, Any], aliases: Tuple[str, ...]) -> Any:
    for alias in aliases:
        if alias in norm_row and norm_row[alias] not in (None, ""):
            return norm_row[alias]
    return ""


def _parse_decimal(val: Any) -> Tuple[Decimal, Optional[str]]:
    """Parse monetary input into exact 2-decimal Decimal without float rounding drift."""
    if val is None or val == "":
        return Decimal("0.00"), "missing taxable_value"
    if isinstance(val, bool):
        return Decimal("0.00"), f"invalid taxable_value '{val}'"
    cleaned = re.sub(r"(?i)(?:INR|Rs\.?|₹|,|\s)", "", str(val)).strip()
    if not cleaned:
        return Decimal("0.00"), "missing taxable_value"
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0.00"), f"invalid taxable_value '{val}'"
    if not dec.is_finite():
        return Decimal("0.00"), f"invalid taxable_value '{val}'"
    quantized = dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if quantized < Decimal("0.00"):
        return quantized, "negative taxable_value"
    return quantized, None


def _build_tabular_row(raw_map: Dict[str, Any]) -> Dict[str, Any]:
    invoice_no = str(_pick(raw_map, _INVOICE_KEYS) or "").strip().upper()
    supplier_name = str(_pick(raw_map, _SUPPLIER_KEYS) or "").strip()
    supplier_gstin = str(_pick(raw_map, _GSTIN_KEYS) or "").strip().upper()
    raw_taxable = _pick(raw_map, _TAXABLE_KEYS)
    taxable_dec, value_error = _parse_decimal(raw_taxable)

    raw_tax = _pick(raw_map, _TAX_KEYS)
    tax_dec, _ = _parse_decimal(raw_tax) if raw_tax not in (None, "") else (Decimal("0.00"), None)

    inv_date = _pick(raw_map, _DATE_KEYS)
    inv_date_str = inv_date.strftime("%Y-%m-%d") if hasattr(inv_date, "strftime") else str(inv_date or "").strip()

    return {
        "invoice_no": invoice_no,
        "invoice_date": inv_date_str,
        "supplier_gstin": supplier_gstin,
        "supplier_name": supplier_name,
        "taxable_value": float(taxable_dec),
        "taxable_value_str": str(taxable_dec),
        "tax_amount": float(tax_dec),
        "period": str(_pick(raw_map, _PERIOD_KEYS) or "").strip(),
        "ims_status": str(_pick(raw_map, _IMS_KEYS) or "").strip(),
        "value_error": value_error,
    }


def _extract_tabular_dicts(raw_rows: List[Dict[Any, Any]], headers: List[str]) -> Tuple[List[Dict[str, Any]], List[str]]:
    norm_headers = {_normalize_header(h) for h in headers if h is not None and str(h).strip()}
    missing_cols: List[str] = []
    if not any(k in norm_headers for k in _INVOICE_KEYS):
        missing_cols.append("invoice_no")
    if not any(k in norm_headers for k in _TAXABLE_KEYS):
        missing_cols.append("taxable_value")

    rows: List[Dict[str, Any]] = []
    for raw in raw_rows:
        if not any(str(v).strip() for v in raw.values() if v is not None):
            continue
        norm = {
            _normalize_header(k): (v.strip() if isinstance(v, str) else v)
            for k, v in raw.items()
            if k is not None and _normalize_header(k)
        }
        rows.append(_build_tabular_row(norm))
    return rows, missing_cols


def _extract_excel_rows(content: bytes) -> Tuple[List[Dict[str, Any]], List[str], str, Optional[str]]:
    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            ws = wb.active
            all_rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
    except Exception as exc:
        return [], [], "", f"Corrupt or unreadable Excel file ({type(exc).__name__})."

    non_empty_rows = [list(r) for r in all_rows if r and any(c is not None and str(c).strip() for c in r)]
    if not non_empty_rows:
        return [], ["invoice_no", "taxable_value"], "", "Excel worksheet contains no data rows."

    headers = [str(c).strip() if c is not None else "" for c in non_empty_rows[0]]
    raw_dicts: List[Dict[Any, Any]] = []
    for data_row in non_empty_rows[1:]:
        row_dict = {headers[i]: (data_row[i] if i < len(data_row) else None) for i in range(len(headers)) if headers[i]}
        raw_dicts.append(row_dict)

    rows, missing_cols = _extract_tabular_dicts(raw_dicts, headers)
    preview_lines = [", ".join(headers)] + [
        ", ".join("" if c is None else str(c) for c in r) for r in non_empty_rows[1:8]
    ]
    return rows, missing_cols, "\n".join(preview_lines), None


def extract_document_data(filename: str, content: bytes) -> Dict[str, Any]:
    """Extract structured accounting rows and metadata from CSV, Excel, PDF, or text files."""
    fname = (filename or "document").lower()
    file_hash = compute_sha256(content)
    rows: List[Dict[str, Any]] = []
    raw_text = ""
    missing_columns: List[str] = []
    parse_error: Optional[str] = None
    is_tabular = False

    if fname.endswith(".csv"):
        is_tabular = True
        text = content.decode("utf-8-sig", errors="replace")
        raw_text = text
        reader = csv.DictReader(io.StringIO(text))
        headers = list(reader.fieldnames or [])
        raw_dicts = list(reader)
        rows, missing_columns = _extract_tabular_dicts(raw_dicts, headers)
    elif fname.endswith((".xlsx", ".xlsm")):
        is_tabular = True
        rows, missing_columns, raw_text, parse_error = _extract_excel_rows(content)
    elif fname.endswith(".pdf"):
        if not content.startswith(b"%PDF"):
            parse_error = "Corrupt or invalid PDF file (missing %PDF header)."
        else:
            try:
                import pdfplumber

                with pdfplumber.open(io.BytesIO(content)) as pdf:
                    raw_text = "\n".join((p.extract_text() or "") for p in pdf.pages[:5]).strip()
            except Exception as exc:
                raw_text = ""
                parse_error = f"Unable to parse PDF content ({type(exc).__name__})."
    elif fname.endswith((".txt", ".json")):
        raw_text = content.decode("utf-8", errors="replace")
    else:
        raw_text = ""

    gstins = list(dict.fromkeys(GSTIN_REGEX.findall(raw_text)))
    invoices = list(dict.fromkeys(m.upper() for m in INV_REGEX.findall(raw_text)))
    dates = list(dict.fromkeys(DATE_REGEX.findall(raw_text)))
    amounts = []
    for raw_amt in AMOUNT_REGEX.findall(raw_text):
        dec_amt, err = _parse_decimal(raw_amt)
        if err is None:
            amounts.append(float(dec_amt))

    if rows:
        total_dec = sum(
            (Decimal(str(r.get("taxable_value_str") or r["taxable_value"])) for r in rows if not r.get("value_error")),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_val = float(total_dec)
        extracted_invoices = [r["invoice_no"] for r in rows if r["invoice_no"]]
        periods = list(dict.fromkeys(r["period"] for r in rows if r.get("period")))
        if not gstins:
            gstins = list(dict.fromkeys(r["supplier_gstin"] for r in rows if r.get("supplier_gstin")))
    else:
        total_val = max(amounts) if amounts else 0.0
        extracted_invoices = invoices
        periods = []

    return {
        "filename": filename,
        "file_hash": file_hash,
        "file_size_bytes": len(content),
        "is_tabular": is_tabular,
        "has_required_recon_columns": is_tabular and not missing_columns and parse_error is None,
        "missing_columns": missing_columns,
        "parse_error": parse_error,
        "row_count": len(rows),
        "rows": rows,
        "invoices": extracted_invoices,
        "gstins": gstins,
        "dates": dates,
        "periods": periods,
        "total_taxable_value": total_val,
        "raw_preview": raw_text[:400] if raw_text else "Binary/scanned document detected — ready for OCR escalation.",
    }
