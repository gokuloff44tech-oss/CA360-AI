"""Deterministic generator for the CA360 AI advanced synthetic GST dataset (105 PR rows, 92 GSTR-2B rows)."""

from __future__ import annotations

import csv
import json
import random
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
OUT_DIR = BASE_DIR / "sample_data" / "advanced_demo"


def generate(seed: int = 202611) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    suppliers = [f"SUP-{i:02d}" for i in range(1, 21)]
    unique_pr: list[dict] = []
    gstr2b_rows: list[dict] = []
    ground_truth: list[dict] = []

    raw_pr_paise = 0
    canonical_pr_paise = 0
    g2b_paise = 0

    for idx in range(1, 101):
        sup = suppliers[(idx - 1) % len(suppliers)]
        inv_id = f"ADV-{idx:04d}"
        day = ((idx - 1) % 28) + 1
        inv_date = f"2026-11-{day:02d}"
        rupees = rng.randint(2500, 45000)
        paise = rupees * 100
        pr_row = {
            "supplier_id": sup,
            "invoice_id": inv_id,
            "invoice_date": inv_date,
            "taxable_value": f"{Decimal(paise) / 100:.2f}",
        }
        unique_pr.append(pr_row)
        canonical_pr_paise += paise
        raw_pr_paise += paise

        if idx <= 86:
            gstr2b_rows.append(dict(pr_row))
            g2b_paise += paise
            ground_truth.append(
                {
                    "supplier_id": sup,
                    "invoice_id": inv_id,
                    "expected_status": "MATCHED",
                    "books_value": pr_row["taxable_value"],
                    "gstr2b_value": pr_row["taxable_value"],
                    "difference": "0.00",
                }
            )
        elif idx <= 92:
            delta_paise = 50000  # INR 500.00 mismatch
            g_paise = paise - delta_paise
            g_val_str = f"{Decimal(g_paise) / 100:.2f}"
            gstr2b_rows.append(
                {
                    "supplier_id": sup,
                    "invoice_id": inv_id,
                    "invoice_date": inv_date,
                    "taxable_value": g_val_str,
                }
            )
            g2b_paise += g_paise
            ground_truth.append(
                {
                    "supplier_id": sup,
                    "invoice_id": inv_id,
                    "expected_status": "VALUE_MISMATCH",
                    "books_value": pr_row["taxable_value"],
                    "gstr2b_value": g_val_str,
                    "difference": "500.00",
                }
            )
        else:
            ground_truth.append(
                {
                    "supplier_id": sup,
                    "invoice_id": inv_id,
                    "expected_status": "MISSING_IN_2B",
                    "books_value": pr_row["taxable_value"],
                    "gstr2b_value": "",
                    "difference": pr_row["taxable_value"],
                }
            )

    # Add 5 identical duplicate rows (from matched invoices 1..5) -> 105 total rows
    pr_rows = list(unique_pr)
    for dup_idx in range(5):
        dup = dict(unique_pr[dup_idx])
        pr_rows.append(dup)
        raw_pr_paise += int(Decimal(dup["taxable_value"]) * 100)

    pr_path = OUT_DIR / "purchase_register_advanced.csv"
    with open(pr_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["supplier_id", "invoice_id", "invoice_date", "taxable_value"])
        writer.writeheader()
        writer.writerows(pr_rows)

    g2b_path = OUT_DIR / "gstr2b_advanced.csv"
    with open(g2b_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["supplier_id", "invoice_id", "invoice_date", "taxable_value"])
        writer.writeheader()
        writer.writerows(gstr2b_rows)

    checklist = [
        {"document_name": "Purchase Register (2026-11)", "category": "PURCHASE_REGISTER", "required": "true", "status": "PARSED"},
        {"document_name": "GSTR-2B Export (2026-11)", "category": "GSTR_2B", "required": "true", "status": "PARSED"},
        {"document_name": "Sales Register (2026-11)", "category": "SALES_REGISTER", "required": "true", "status": "MISSING"},
        {"document_name": "Bank Statement (Nov 2026)", "category": "BANK_STATEMENT", "required": "true", "status": "MISSING"},
        {"document_name": "Supporting Invoices (Missing Batch)", "category": "PURCHASE_INVOICE", "required": "true", "status": "MISSING"},
    ]
    with open(OUT_DIR / "document_checklist.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["document_name", "category", "required", "status"])
        writer.writeheader()
        writer.writerows(checklist)

    with open(OUT_DIR / "ground_truth.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["supplier_id", "invoice_id", "expected_status", "books_value", "gstr2b_value", "difference"],
        )
        writer.writeheader()
        writer.writerows(ground_truth)

    expected = {
        "seed": seed,
        "purchase_register_rows": len(pr_rows),
        "unique_purchase_invoices": len(unique_pr),
        "gstr2b_unique_records": len(gstr2b_rows),
        "matched": 86,
        "mismatched": 6,
        "missing_in_2b": 8,
        "unique_reconciliation_exceptions": 14,
        "additional_duplicate_rows": 5,
        "missing_supporting_documents": 3,
        "raw_purchase_total": f"{Decimal(raw_pr_paise) / 100:.2f}",
        "canonical_purchase_total": f"{Decimal(canonical_pr_paise) / 100:.2f}",
        "gstr2b_total": f"{Decimal(g2b_paise) / 100:.2f}",
        "raw_difference": f"{Decimal(raw_pr_paise - g2b_paise) / 100:.2f}",
        "canonical_difference": f"{Decimal(canonical_pr_paise - g2b_paise) / 100:.2f}",
    }
    with open(OUT_DIR / "expected_results.json", "w", encoding="utf-8") as f:
        json.dump(expected, f, indent=2)
    return expected


if __name__ == "__main__":
    print(json.dumps(generate(), indent=2))
