"""Document extraction engine for CSV, Excel (.xlsx), PDF (pypdf/pdfplumber), images, and text."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

GSTIN_REGEX = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
INV_REGEX = re.compile(r"\bINV[-_/]?\d{2,6}\b", re.IGNORECASE)
DATE_REGEX = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{2}[-/]\d{2}[-/]\d{4}\b")
AMOUNT_REGEX = re.compile(r"(?:INR|Rs\.?|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xlsm", ".pdf", ".txt", ".json", ".jpg", ".jpeg", ".png"}
TABULAR_EXTENSIONS = {".csv", ".xlsx", ".xlsm"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}

_INVOICE_KEYS = ("invoice_no", "invoice_id", "invoice", "inv_no", "invoice_number", "bill_no", "bill_number")
_SUPPLIER_ID_KEYS = ("supplier_id", "vendor_id", "party_id")
_SUPPLIER_KEYS = ("supplier_name", "supplier", "party", "party_name", "vendor", "vendor_name")
_GSTIN_KEYS = ("supplier_gstin", "gstin", "party_gstin")
_TAXABLE_KEYS = ("taxable_value", "taxable_amount", "taxable", "amount", "value", "books")
_CGST_KEYS = ("cgst",)
_SGST_KEYS = ("sgst",)
_IGST_KEYS = ("igst",)
_TAX_KEYS = ("tax_amount", "gst", "tax")
_TOTAL_KEYS = ("total_amount", "invoice_total", "grand_total", "total")
_TYPE_KEYS = ("invoice_type", "doc_type", "type")
_DATE_KEYS = ("invoice_date", "date")
_PERIOD_KEYS = ("period", "tax_period", "return_period")
_IMS_KEYS = ("ims_status", "ims")

PAISE_FACTOR = Decimal("100")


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


def _to_paise(dec: Decimal) -> int:
    return int((dec * PAISE_FACTOR).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _validate_date_str(raw: str) -> Tuple[str, Optional[str]]:
    if not raw:
        return "", None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(raw.strip(), fmt)
            return dt.strftime("%Y-%m-%d"), None
        except ValueError:
            continue
    return raw.strip(), f"invalid invoice_date '{raw}'"


def _build_tabular_row(
    raw_map: Dict[str, Any],
    source_row_number: int,
    worksheet_name: Optional[str] = None,
) -> Dict[str, Any]:
    original_inv = str(_pick(raw_map, _INVOICE_KEYS) or "").strip()
    normalized_inv = re.sub(r"\s+", " ", original_inv.upper()).strip()
    supplier_id_raw = str(_pick(raw_map, _SUPPLIER_ID_KEYS) or "").strip().upper()
    supplier_name = str(_pick(raw_map, _SUPPLIER_KEYS) or "").strip()
    supplier_gstin = str(_pick(raw_map, _GSTIN_KEYS) or "").strip().upper()
    supplier_id = supplier_id_raw or supplier_gstin or supplier_name.upper()

    raw_taxable = _pick(raw_map, _TAXABLE_KEYS)
    taxable_dec, value_error = _parse_decimal(raw_taxable)

    raw_cgst = _pick(raw_map, _CGST_KEYS)
    raw_sgst = _pick(raw_map, _SGST_KEYS)
    raw_igst = _pick(raw_map, _IGST_KEYS)
    raw_tax = _pick(raw_map, _TAX_KEYS)
    raw_total = _pick(raw_map, _TOTAL_KEYS)

    cgst_dec = _parse_decimal(raw_cgst)[0] if raw_cgst not in (None, "") else Decimal("0.00")
    sgst_dec = _parse_decimal(raw_sgst)[0] if raw_sgst not in (None, "") else Decimal("0.00")
    igst_dec = _parse_decimal(raw_igst)[0] if raw_igst not in (None, "") else Decimal("0.00")
    tax_dec = _parse_decimal(raw_tax)[0] if raw_tax not in (None, "") else (cgst_dec + sgst_dec + igst_dec)

    total_err: Optional[str] = None
    if raw_total not in (None, ""):
        total_dec, total_err = _parse_decimal(raw_total)
    else:
        total_dec = taxable_dec + tax_dec

    inv_date_raw = _pick(raw_map, _DATE_KEYS)
    if hasattr(inv_date_raw, "strftime"):
        inv_date_str, date_error = inv_date_raw.strftime("%Y-%m-%d"), None
    else:
        inv_date_str, date_error = _validate_date_str(str(inv_date_raw or "").strip())

    row_errors = [e for e in (value_error, total_err, date_error) if e]
    if not original_inv:
        row_errors.append("missing invoice_id")
    if not supplier_id:
        row_errors.append("missing supplier_id")

    return {
        "source_row_number": source_row_number,
        "worksheet_name": worksheet_name,
        "original_invoice_id": original_inv,
        "normalized_invoice_id": normalized_inv,
        "invoice_no": normalized_inv,
        "invoice_date": inv_date_str,
        "supplier_id": supplier_id,
        "supplier_gstin": supplier_gstin,
        "supplier_name": supplier_name or supplier_id_raw,
        "taxable_value": float(taxable_dec),
        "taxable_value_str": str(taxable_dec),
        "taxable_value_paise": _to_paise(taxable_dec),
        "cgst_paise": _to_paise(cgst_dec),
        "sgst_paise": _to_paise(sgst_dec),
        "igst_paise": _to_paise(igst_dec),
        "tax_amount": float(tax_dec),
        "total_amount_paise": _to_paise(total_dec),
        "has_explicit_total": raw_total not in (None, ""),
        "invoice_type": str(_pick(raw_map, _TYPE_KEYS) or "PURCHASE").strip().upper(),
        "period": str(_pick(raw_map, _PERIOD_KEYS) or "").strip(),
        "ims_status": str(_pick(raw_map, _IMS_KEYS) or "").strip(),
        "value_error": value_error,
        "date_error": date_error,
        "validation_errors": row_errors,
    }


def _extract_tabular_rows(
    headers: List[str],
    data_rows: List[List[Any]],
    worksheet_name: Optional[str] = None,
    physical_rows: Optional[List[int]] = None,
) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    seen_norm: Dict[str, int] = {}
    dup_headers: List[str] = []
    norm_headers: List[str] = []
    for h in headers:
        nh = _normalize_header(h)
        norm_headers.append(nh)
        if nh:
            seen_norm[nh] = seen_norm.get(nh, 0) + 1
            if seen_norm[nh] == 2:
                dup_headers.append(str(h).strip())

    header_set = set(norm_headers)
    missing_cols: List[str] = []
    if not any(k in header_set for k in _INVOICE_KEYS):
        missing_cols.append("invoice_no")
    if not any(k in header_set for k in _TAXABLE_KEYS):
        missing_cols.append("taxable_value")

    rows: List[Dict[str, Any]] = []
    for row_idx, raw_vals in enumerate(data_rows, start=2):
        if not any(v is not None and str(v).strip() for v in raw_vals):
            continue
        norm_map: Dict[str, Any] = {}
        for col_idx, nh in enumerate(norm_headers):
            if not nh or nh in norm_map:
                continue
            val = raw_vals[col_idx] if col_idx < len(raw_vals) else None
            norm_map[nh] = val.strip() if isinstance(val, str) else val
        rows.append(_build_tabular_row(norm_map, source_row_number=physical_rows[row_idx - 2] if physical_rows else row_idx, worksheet_name=worksheet_name))

    return rows, missing_cols, dup_headers


def _extract_excel_rows(content: bytes) -> Tuple[List[Dict[str, Any]], List[str], List[str], str, Optional[str]]:
    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            ws = wb.active
            sheet_name = ws.title
            all_rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
    except Exception as exc:
        return [], [], [], "", f"Corrupt or unreadable Excel file ({type(exc).__name__})."

    indices = [i for i, r in enumerate(all_rows) if r and any(c is not None and str(c).strip() for c in r)]
    non_empty = [list(all_rows[i]) for i in indices]
    if not non_empty:
        return [], ["invoice_no", "taxable_value"], [], "", "Excel worksheet contains no data rows."

    headers = [str(c).strip() if c is not None else "" for c in non_empty[0]]
    rows, missing_cols, dup_headers = _extract_tabular_rows(headers, non_empty[1:], worksheet_name=sheet_name, physical_rows=[i + 1 for i in indices[1:]])
    preview_lines = [", ".join(headers)] + [
        ", ".join("" if c is None else str(c) for c in r) for r in non_empty[1:8]
    ]
    return rows, missing_cols, dup_headers, "\n".join(preview_lines), None


def _extract_pdf_pages(content: bytes) -> Tuple[str, List[Dict[str, Any]], int, Optional[str]]:
    if not content.startswith(b"%PDF"):
        return "", [], 0, "Corrupt or invalid PDF file (missing %PDF header)."
    pages_out: List[Dict[str, Any]] = []
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            return "", [], len(reader.pages), "Encrypted PDF requires decryption; OCR/text extraction unavailable."
        total_pages = len(reader.pages)
        for idx, page in enumerate(reader.pages[:10], start=1):
            txt = (page.extract_text() or "").strip()
            pages_out.append(
                {
                    "page_number": idx,
                    "text": txt,
                    "extraction_status": "EXTRACTED" if txt else "EMPTY_OR_SCANNED",
                }
            )
        combined = "\n".join(p["text"] for p in pages_out if p["text"]).strip()
        if not combined:
            try:
                import pdfplumber

                with pdfplumber.open(io.BytesIO(content)) as pdf:
                    combined = "\n".join((p.extract_text() or "") for p in pdf.pages[:5]).strip()
            except Exception:
                pass
        if not combined:
            return (
                "OCR required. Reliable text extraction is unavailable.",
                pages_out,
                total_pages,
                "OCR required. Reliable text extraction is unavailable.",
            )
        return combined, pages_out, total_pages, None
    except Exception as exc:
        return "", [], 0, f"Corrupt or unreadable PDF file ({type(exc).__name__})."


def extract_document_data(filename: str, content: bytes) -> Dict[str, Any]:
    """Extract structured accounting rows, PDF pages, and validation metadata."""
    fname = (filename or "document").lower()
    file_hash = compute_sha256(content)
    rows: List[Dict[str, Any]] = []
    pages: List[Dict[str, Any]] = []
    page_count = 0
    raw_text = ""
    missing_columns: List[str] = []
    duplicate_headers: List[str] = []
    parse_error: Optional[str] = None
    ocr_required = False
    is_tabular = False

    if fname.endswith(".csv"):
        is_tabular = True
        text = content.decode("utf-8-sig", errors="replace")
        raw_text = text
        reader = csv.reader(io.StringIO(text, newline=""))
        parsed_rows, starts = [], []
        next_line = 1
        for record in reader:
            parsed_rows.append(record)
            starts.append(next_line)
            next_line = reader.line_num + 1
        if parsed_rows:
            rows, missing_columns, duplicate_headers = _extract_tabular_rows(parsed_rows[0], parsed_rows[1:], worksheet_name="csv", physical_rows=starts[1:])
        else:
            missing_columns = ["invoice_no", "taxable_value"]
    elif fname.endswith((".xlsx", ".xlsm")):
        is_tabular = True
        rows, missing_columns, duplicate_headers, raw_text, parse_error = _extract_excel_rows(content)
    elif fname.endswith(".pdf"):
        raw_text, pages, page_count, pdf_msg = _extract_pdf_pages(content)
        if pdf_msg == "OCR required. Reliable text extraction is unavailable.":
            ocr_required = True
        elif pdf_msg:
            parse_error = pdf_msg
    elif fname.endswith((".jpg", ".jpeg", ".png")):
        try:
            from PIL import Image

            with Image.open(io.BytesIO(content)) as img:
                img.verify()
            ocr_required = True
            raw_text = "OCR required. Reliable text extraction is unavailable."
        except Exception as exc:
            parse_error = f"Corrupt or unreadable image file ({type(exc).__name__})."
    elif fname.endswith((".txt", ".json")):
        raw_text = content.decode("utf-8", errors="replace")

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
        "duplicate_headers": duplicate_headers,
        "parse_error": parse_error,
        "ocr_required": ocr_required,
        "page_count": page_count,
        "pages": pages,
        "row_count": len(rows),
        "rows": rows,
        "invoices": extracted_invoices,
        "gstins": gstins,
        "dates": dates,
        "periods": periods,
        "total_taxable_value": total_val,
        "raw_preview": raw_text[:400] if raw_text else "OCR required. Reliable text extraction is unavailable.",
        "extracted_text": raw_text[:8000],
    }
