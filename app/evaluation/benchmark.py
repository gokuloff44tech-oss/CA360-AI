"""CA360-BENCH: Ground-truth evaluation across 6 trust & reliability checks."""

from __future__ import annotations

import statistics
import time
from pathlib import Path
from typing import Any, Dict, List

from app.accounting.reconciliation import reconcile_gst_records
from app.documents.classifier import classify_document
from app.documents.extractor import extract_document_data
from app.documents.validator import validate_document
from app.rag.retrieval import retrieve_provisions

BASE_DIR = Path(__file__).resolve().parents[2]


def run_benchmark() -> Dict[str, Any]:
    cases: List[Dict[str, Any]] = []
    timings: List[float] = []

    # 1. Extraction Accuracy
    t0 = time.perf_counter()
    pr_bytes = (BASE_DIR / "sample_data" / "purchase_register_nov2026.csv").read_bytes()
    extracted = extract_document_data("purchase_register_nov2026.csv", pr_bytes)
    t1 = time.perf_counter()
    timings.append(t1 - t0)
    ext_pass = (
        extracted["row_count"] == 3
        and extracted["total_taxable_value"] == 23000.0
        and extracted["invoices"] == ["INV-001", "INV-002", "INV-003"]
    )
    cases.append(
        {
            "dimension": "Extraction",
            "case": "Purchase Register (3 invoices, ₹23,000 total)",
            "expected": "3 rows, INV-001..003, ₹23,000",
            "actual": f"{extracted['row_count']} rows, ₹{int(extracted['total_taxable_value']):,}",
            "outcome": "Pass" if ext_pass else "Fail",
        }
    )

    # 2. Duplicate Detection
    t0 = time.perf_counter()
    dup_bytes = (BASE_DIR / "sample_data" / "purchase_register_with_duplicate.csv").read_bytes()
    dup_ext = extract_document_data("purchase_register_with_duplicate.csv", dup_bytes)
    dup_type = classify_document("purchase_register_with_duplicate.csv", dup_ext)
    dup_val = validate_document(dup_ext, dup_type, expected_period="Nov 2026")
    t1 = time.perf_counter()
    timings.append(t1 - t0)
    dup_pass = "INV-002" in dup_val["duplicate_invoices"]
    cases.append(
        {
            "dimension": "Duplicate detection",
            "case": "Exact duplicate invoice INV-002 in register",
            "expected": "Flag duplicate INV-002",
            "actual": f"Flagged: {', '.join(dup_val['duplicate_invoices']) or 'None'}",
            "outcome": "Pass" if dup_pass else "Fail",
        }
    )

    # 3. Financial Reconciliation (Slide 7 demo check)
    t0 = time.perf_counter()
    g2b_bytes = (BASE_DIR / "sample_data" / "gstr2b_export_nov2026.csv").read_bytes()
    g2b_ext = extract_document_data("gstr2b_export_nov2026.csv", g2b_bytes)
    rec = reconcile_gst_records(extracted["rows"], g2b_ext["rows"], client_id="c1", period="Nov 2026")
    t1 = time.perf_counter()
    timings.append(t1 - t0)
    statuses = {r["invoice_no"]: r["status"] for r in rec["rows"]}
    rec_pass = (
        rec["exception_count"] == 2
        and statuses.get("INV-001") == "Matched"
        and statuses.get("INV-002") == "₹500 difference"
        and statuses.get("INV-003") == "Missing in 2B"
    )
    cases.append(
        {
            "dimension": "Reconciliation",
            "case": "Books (₹23,000) vs GSTR-2B (₹17,500)",
            "expected": "2 exceptions (INV-002 ₹500 diff, INV-003 Missing)",
            "actual": f"{rec['exception_count']} exceptions ({statuses.get('INV-002')}, {statuses.get('INV-003')})",
            "outcome": "Pass" if rec_pass else "Fail",
        }
    )

    # 4. Missing Documents / Period & Field Omissions
    t0 = time.perf_counter()
    missing_pass = bool(dup_val["missing_fields"]) and bool(dup_val["period_mismatches"])
    t1 = time.perf_counter()
    timings.append(t1 - t0)
    cases.append(
        {
            "dimension": "Missing documents",
            "case": "Omitted invoice_date on INV-004 + Oct vs Nov mismatch",
            "expected": "Detect missing fields and period mismatch",
            "actual": f"{len(dup_val['missing_fields'])} missing fields, {len(dup_val['period_mismatches'])} period flags",
            "outcome": "Pass" if missing_pass else "Fail",
        }
    )

    # 5. Citation Validity & Effective-Date Awareness
    t0 = time.perf_counter()
    ty26 = retrieve_provisions("How does IMS apply to GSTR-3B ITC?", tax_year="TY 2026-27")
    fy24 = retrieve_provisions("How does IMS apply to GSTR-3B ITC?", tax_year="FY 2024-25")
    t1 = time.perf_counter()
    timings.append(t1 - t0)
    cit_pass = (
        not ty26["abstained"]
        and not fy24["abstained"]
        and ty26["matches"][0]["id"] == "cbic-ims-2026"
        and fy24["matches"][0]["id"] == "cbic-40-2021"
    )
    cases.append(
        {
            "dimension": "Citation validity",
            "case": "Period-switch TY 2026-27 (IMS) vs FY 2024-25 (Pre-IMS)",
            "expected": "Distinguish Notif 18/2026-CT vs 40/2021-CT",
            "actual": f"TY26={ty26['matches'][0]['document_type'] if ty26['matches'] else 'None'}",
            "outcome": "Pass" if cit_pass else "Fail",
        }
    )

    # 6. Safe Abstention
    t0 = time.perf_counter()
    abs_res = retrieve_provisions("Can we claim ITC without invoice on missing evidence?", tax_year="TY 2026-27")
    t1 = time.perf_counter()
    timings.append(t1 - t0)
    abs_pass = abs_res["abstained"] is True
    cases.append(
        {
            "dimension": "Safe abstention",
            "case": "Query with missing/conflicting evidence",
            "expected": "Abstain and request CA review",
            "actual": "Abstained safely" if abs_pass else "Answered without guard",
            "outcome": "Pass" if abs_pass else "Fail",
        }
    )

    passed = sum(1 for c in cases if c["outcome"] == "Pass")
    total = len(cases)
    recall_pct = round((passed / total) * 100, 1) if total else 0.0
    median_s = round(statistics.median(timings), 4) if timings else 0.0

    return {
        "metrics": {
            "exception_recall_pct": recall_pct,
            "median_report_time_s": median_s,
            "test_size": total,
            "passed": passed,
            "partial": sum(1 for c in cases if c["outcome"] == "Partial"),
            "failed": sum(1 for c in cases if c["outcome"] == "Fail"),
        },
        "checks": cases,
    }
