"""Full 25-case regression suite (Section 30) and performance benchmarks (Section 33) for CA360 AI."""

from __future__ import annotations

import io
import json
import sqlite3
import time
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.accounting.reconciliation import reconcile_gst_records
from app.backend.main import app
from app.database import db
from app.routes import clients_docs
from app.services import reporting

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "ca360_spec25.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{test_db}")
    monkeypatch.setattr(clients_docs, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(reporting, "REPORTS_DIR", tmp_path / "generated_reports")
    db.init_db(force_seed=True)
    yield test_db


def _make_text_pdf_bytes(text_lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in text_lines:
        c.drawString(50, y, line)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


def _make_blank_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_01_application_startup():
    with TestClient(app) as client:
        for path in ("/health", "/api/health", "/api/system/status", "/docs", "/openapi.json"):
            res = client.get(path)
            assert res.status_code == 200, f"Expected 200 on {path}, got {res.status_code}"
        sys_data = client.get("/api/system/status").json()
        assert sys_data["database"]["connected"] is True
        assert sys_data["database"]["dialect"] == "sqlite"
        assert sys_data["database"]["clients_count"] >= 4


def test_02_database_initialization(isolated_workspace: Path):
    conn = sqlite3.connect(isolated_workspace)
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        expected_12 = {
            "clients",
            "documents",
            "invoices",
            "reconciliation_runs",
            "findings",
            "document_requirements",
            "tasks",
            "reviews",
            "review_decisions",
            "activity_logs",
            "regulatory_sources",
            "report_records",
        }
        assert expected_12.issubset(tables)
        with db.get_conn() as db_conn:
            fk_on = db_conn.execute("PRAGMA foreign_keys").fetchone()[0]
            assert fk_on == 1
    finally:
        conn.close()


def test_03_client_creation_retrieval_archive_restore():
    with TestClient(app) as client:
        create_res = client.post(
            "/api/clients",
            json={
                "client_id": "C901",
                "business_name": "Madurai Auto Spares LLP",
                "business_type": "Automotive components",
                "state": "Tamil Nadu",
                "synthetic_gst_identifier": "DEMO-33MAS9901",
                "contact_email": "accounts@madurai-spares.example",
                "engagement_type": "GST + Audit",
                "assigned_staff": "Priya Raghavan",
                "financial_year": "2026-27",
                "financial_period": "2026-11",
            },
        )
        assert create_res.status_code == 201
        created = create_res.json()["client"]
        assert created["id"] == "C901"
        assert created["business_name"] == "Madurai Auto Spares LLP"

        detail = client.get("/api/clients/C901")
        assert detail.status_code == 200
        assert detail.json()["client"]["id"] == "C901"

        patch = client.patch("/api/clients/C901", json={"assigned_staff": "Arun Mehta"})
        assert patch.status_code == 200
        assert patch.json()["client"]["staff"] == "Arun Mehta"

        search = client.get("/api/clients", params={"q": "Madurai"})
        assert len(search.json()["clients"]) == 1

        arch = client.post("/api/clients/C901/archive")
        assert arch.status_code == 200
        assert arch.json()["client"]["status"] == "Archived"

        active_only = client.get("/api/clients", params={"q": "Madurai"})
        assert len(active_only.json()["clients"]) == 0
        with_archived = client.get("/api/clients", params={"q": "Madurai", "include_archived": True})
        assert len(with_archived.json()["clients"]) == 1

        restored = client.post("/api/clients/C901/restore")
        assert restored.status_code == 200
        assert restored.json()["client"]["status"] != "Archived"


def test_04_valid_csv_upload():
    pr_csv = (
        "supplier_id,invoice_id,invoice_date,taxable_value\n"
        "SUP-A,INV-001,2026-11-01,10000.00\n"
        "SUP-B,INV-002,2026-11-02,8000.00\n"
        "SUP-C,INV-003,2026-11-03,5000.00\n"
    ).encode("utf-8")
    with TestClient(app) as client:
        res = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "financial_year": "2026-27", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("purchase_register_quick.csv", pr_csv, "text/csv")},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["canonical_status"] == "PARSED"
        assert body["extracted_fields"]["row_count"] == 3
        doc_id = body["document"]["id"]
        doc_detail = client.get(f"/api/documents/{doc_id}")
        assert doc_detail.status_code == 200
        assert len(doc_detail.json()["invoices"]) == 3


def test_05_invalid_csv_headers():
    bad_csv = b"supplier_id,invoice_id,invoice_date,taxable_value,taxable_value\nSUP-A,INV-001,2026-11-01,1000,1000\n"
    missing_col_csv = b"supplier_id,invoice_id,invoice_date\nSUP-A,INV-001,2026-11-01\n"
    with TestClient(app) as client:
        res_dup_hdr = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("dup_headers.csv", bad_csv, "text/csv")},
        )
        assert res_dup_hdr.status_code == 200
        assert res_dup_hdr.json()["canonical_status"] == "INVALID"

        res_missing_col = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "GSTR_2B"},
            files={"file": ("missing_col.csv", missing_col_csv, "text/csv")},
        )
        assert res_missing_col.status_code == 200
        assert res_missing_col.json()["canonical_status"] == "INVALID"

        recon = client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "2026-11"},
            files={
                "purchase_register": ("missing_col.csv", missing_col_csv, "text/csv"),
                "gstr_2b": ("ok.csv", b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-001,2026-11-01,100\n", "text/csv"),
            },
        )
        assert recon.status_code == 400


def test_06_quick_demonstration_calculations():
    with TestClient(app) as client:
        loaded = client.post("/api/demo/load-quick")
        assert loaded.status_code == 200
        ids = loaded.json()
        assert ids["client_id"] == "C001"

        rec = client.post("/api/reconcile/gst", json=ids)
        assert rec.status_code == 200
        data = rec.json()
        s = data["summary"]
        assert s["purchase_total"] == "23000.00"
        assert s["gstr2b_total"] == "17500.00"
        assert s["matched"] == 1
        assert s["mismatched"] == 1
        assert s["missing_in_2b"] == 1
        assert s["total_exceptions"] == 2
        assert s["difference"] == "5500.00"

        findings_by_inv = {f["invoice_id"]: f for f in data["findings"]}
        assert findings_by_inv["INV-002"]["status"] == "VALUE_MISMATCH"
        assert findings_by_inv["INV-002"]["difference"] == "500.00"
        assert findings_by_inv["INV-003"]["status"] == "MISSING_IN_2B"
        assert findings_by_inv["INV-003"]["gstr2b_value"] is None
        assert findings_by_inv["INV-003"]["difference"] is None

        run_get = client.get(f"/api/reconcile/{data['run_id']}")
        assert run_get.status_code == 200
        run_findings = client.get(f"/api/reconcile/{data['run_id']}/findings")
        assert run_findings.status_code == 200
        assert len(run_findings.json()["findings"]) == 2


def test_07_scenario_b_inv002_corrected():
    g2b_b = (
        "supplier_id,invoice_id,invoice_date,taxable_value\n"
        "SUP-A,INV-001,2026-11-01,10000.00\n"
        "SUP-B,INV-002,2026-11-02,8000.00\n"
    ).encode("utf-8")
    with TestClient(app) as client:
        loaded = client.post("/api/demo/load-quick").json()
        up = client.post(
            "/api/documents/upload",
            data={"client_id": "C001", "period": "2026-11", "document_category": "GSTR_2B"},
            files={"file": ("gstr2b_scenario_b.csv", g2b_b, "text/csv")},
        ).json()
        rec = client.post(
            "/api/reconcile/gst",
            json={
                "client_id": "C001",
                "period": "2026-11",
                "purchase_document_id": loaded["purchase_document_id"],
                "gstr2b_document_id": up["document"]["id"],
            },
        )
        assert rec.status_code == 200
        s = rec.json()["summary"]
        assert s["purchase_total"] == "23000.00"
        assert s["gstr2b_total"] == "18000.00"
        assert s["difference"] == "5000.00"
        assert s["matched"] == 2
        assert s["mismatched"] == 0
        assert s["missing_in_2b"] == 1
        assert s["total_exceptions"] == 1


def test_08_scenario_c_inv002_and_inv003_corrected():
    g2b_c = (
        "supplier_id,invoice_id,invoice_date,taxable_value\n"
        "SUP-A,INV-001,2026-11-01,10000.00\n"
        "SUP-B,INV-002,2026-11-02,8000.00\n"
        "SUP-C,INV-003,2026-11-03,5000.00\n"
    ).encode("utf-8")
    with TestClient(app) as client:
        loaded = client.post("/api/demo/load-quick").json()
        up = client.post(
            "/api/documents/upload",
            data={"client_id": "C001", "period": "2026-11", "document_category": "GSTR_2B"},
            files={"file": ("gstr2b_scenario_c.csv", g2b_c, "text/csv")},
        ).json()
        rec = client.post(
            "/api/reconcile/gst",
            json={
                "client_id": "C001",
                "period": "2026-11",
                "purchase_document_id": loaded["purchase_document_id"],
                "gstr2b_document_id": up["document"]["id"],
            },
        )
        assert rec.status_code == 200
        s = rec.json()["summary"]
        assert s["purchase_total"] == "23000.00"
        assert s["gstr2b_total"] == "23000.00"
        assert s["difference"] == "0.00"
        assert s["matched"] == 3
        assert s["total_exceptions"] == 0
        assert rec.json()["findings"] == []


def test_09_identical_duplicate_invoice():
    pr = [
        {"supplier_id": "SUP-A", "invoice_no": "INV-010", "invoice_date": "2026-11-05", "taxable_value": 1000.0},
        {"supplier_id": "SUP-A", "invoice_no": "INV-010", "invoice_date": "2026-11-05", "taxable_value": 1000.0},
    ]
    g2b = [{"supplier_id": "SUP-A", "invoice_no": "INV-010", "invoice_date": "2026-11-05", "taxable_value": 1000.0}]
    res = reconcile_gst_records(pr, g2b, client_id="C001", period="2026-11")
    assert res["summary"]["duplicate_rows"] == 1
    assert res["summary"]["purchase_total"] == "2000.00"
    assert res["summary"]["canonical_purchase_total"] == "1000.00"
    assert any(f["status"] == "DUPLICATE_IN_BOOKS" for f in res["findings"])


def test_10_conflicting_duplicate_invoice():
    pr = [
        {"supplier_id": "SUP-A", "invoice_no": "INV-011", "invoice_date": "2026-11-05", "taxable_value": 1000.0},
        {"supplier_id": "SUP-A", "invoice_no": "INV-011", "invoice_date": "2026-11-05", "taxable_value": 1500.0},
    ]
    g2b = [{"supplier_id": "SUP-A", "invoice_no": "INV-011", "invoice_date": "2026-11-05", "taxable_value": 1000.0}]
    res = reconcile_gst_records(pr, g2b, client_id="C001", period="2026-11")
    assert res["summary"]["duplicate_rows"] == 1
    assert res["exception_count"] == 1
    assert any(f["status"] == "AMBIGUOUS_MATCH" for f in res["findings"])


def test_11_identical_invoice_number_from_different_suppliers():
    pr = [
        {"supplier_id": "SUP-A", "invoice_no": "INV-001", "invoice_date": "2026-11-01", "taxable_value": 1000.0},
        {"supplier_id": "SUP-B", "invoice_no": "INV-001", "invoice_date": "2026-11-02", "taxable_value": 2000.0},
    ]
    g2b = [
        {"supplier_id": "SUP-A", "invoice_no": "INV-001", "invoice_date": "2026-11-01", "taxable_value": 1000.0},
        {"supplier_id": "SUP-B", "invoice_no": "INV-001", "invoice_date": "2026-11-02", "taxable_value": 2000.0},
    ]
    res = reconcile_gst_records(pr, g2b, client_id="C001", period="2026-11")
    assert res["summary"]["duplicate_rows"] == 0
    assert res["summary"]["matched"] == 2
    assert res["summary"]["total_exceptions"] == 0


def test_12_cross_client_record_isolation():
    csv_a = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-C1,2026-11-01,1000.00\n"
    csv_b = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-C1,2026-11-01,1000.00\n"
    with TestClient(app) as client:
        d1 = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("c1_pr.csv", csv_a, "text/csv")},
        ).json()["document"]["id"]
        d2 = client.post(
            "/api/documents/upload",
            data={"client_id": "c2", "period": "2026-11", "document_category": "GSTR_2B"},
            files={"file": ("c2_2b.csv", csv_b, "text/csv")},
        ).json()["document"]["id"]

        cross = client.post(
            "/api/reconcile/gst",
            json={"client_id": "c1", "period": "2026-11", "purchase_document_id": d1, "gstr2b_document_id": d2},
        )
        assert cross.status_code == 403
        # Legacy November seed records now correctly appear in ISO November queries.
        docs1 = client.get("/api/documents", params={"client_id": "c1", "period": "2026-11"}).json()["documents"]
        docs2 = client.get("/api/documents", params={"client_id": "c2", "period": "2026-11"}).json()["documents"]
        assert {d["id"] for d in docs1} == {d1, "doc-c1-pr", "doc-c1-2b"}
        assert {d["id"] for d in docs2} == {d2}
        assert all(d["client_id"] == "c1" for d in docs1)
        assert all(d["client_id"] == "c2" for d in docs2)


def test_13_cross_period_record_isolation():
    csv_oct = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-OCT,2026-10-10,1000.00\n"
    csv_nov = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-NOV,2026-11-10,1000.00\n"
    with TestClient(app) as client:
        d_oct = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-10", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("oct.csv", csv_oct, "text/csv")},
        ).json()["document"]["id"]
        d_nov = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "GSTR_2B"},
            files={"file": ("nov.csv", csv_nov, "text/csv")},
        ).json()["document"]["id"]

        mismatch_period = client.post(
            "/api/reconcile/gst",
            json={"client_id": "c1", "period": "2026-11", "purchase_document_id": d_oct, "gstr2b_document_id": d_nov},
        )
        assert mismatch_period.status_code == 400
        oct_docs = client.get("/api/documents", params={"client_id": "c1", "period": "2026-10"}).json()["documents"]
        assert len(oct_docs) == 1 and oct_docs[0]["id"] == d_oct


def test_14_decimal_accuracy():
    pr = [{"supplier_id": "SUP-A", "invoice_no": "INV-DEC-1", "invoice_date": "2026-11-01", "taxable_value": "12500.75"}]
    g2b = [{"supplier_id": "SUP-A", "invoice_no": "INV-DEC-1", "invoice_date": "2026-11-01", "taxable_value": "12500.25"}]
    res = reconcile_gst_records(pr, g2b, client_id="C001", period="2026-11")
    assert res["summary"]["difference"] == "0.50"
    assert res["findings"][0]["difference"] == "0.50"

    # Binary float hazard test: 0.10 + 0.20 vs 0.30 must be exact 0.00
    pr2 = [
        {"supplier_id": "SUP-A", "invoice_no": "INV-A", "invoice_date": "2026-11-01", "taxable_value": "0.10"},
        {"supplier_id": "SUP-A", "invoice_no": "INV-B", "invoice_date": "2026-11-01", "taxable_value": "0.20"},
    ]
    g2b2 = [
        {"supplier_id": "SUP-A", "invoice_no": "INV-A", "invoice_date": "2026-11-01", "taxable_value": "0.10"},
        {"supplier_id": "SUP-A", "invoice_no": "INV-B", "invoice_date": "2026-11-01", "taxable_value": "0.20"},
    ]
    res2 = reconcile_gst_records(pr2, g2b2, client_id="C001", period="2026-11")
    assert res2["summary"]["purchase_total"] == "0.30"
    assert res2["summary"]["difference"] == "0.00"


def test_15_missing_mandatory_fields():
    csv_bad_rows = (
        "supplier_id,invoice_id,invoice_date,taxable_value\n"
        "SUP-A,,2026-11-01,1000.00\n"
        ",INV-902,2026-11-01,abc\n"
    ).encode("utf-8")
    with TestClient(app) as client:
        up = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("bad_rows.csv", csv_bad_rows, "text/csv")},
        )
        assert up.status_code == 200
        assert up.json()["canonical_status"] == "NEEDS_REVIEW"
        assert any(f["code"] == "MISSING_REQUIRED_FIELDS" for f in up.json()["flags"])

    rec = reconcile_gst_records(
        [{"supplier_id": "SUP-A", "invoice_no": "", "invoice_date": "2026-11-01", "taxable_value": "1000.00", "source_row_number": 2}],
        [],
        client_id="c1",
        period="2026-11",
    )
    assert rec["findings"][0]["status"] == "INVALID_RECORD"
    assert rec["findings"][0]["source_row_number"] == 2


def test_16_empty_dataset():
    header_only = b"supplier_id,invoice_id,invoice_date,taxable_value\n"
    with TestClient(app) as client:
        empty_up = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert empty_up.status_code == 400

        hdr_up = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("header_only.csv", header_only, "text/csv")},
        )
        assert hdr_up.status_code == 200
        assert hdr_up.json()["canonical_status"] in ("INVALID", "NEEDS_REVIEW")


def test_17_repeated_upload_duplicate_detection():
    csv_ok = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-001,2026-11-01,1000.00\n"
    with TestClient(app) as client:
        before_count = len(client.get("/api/documents", params={"client_id": "c1"}).json()["documents"])
        r1 = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("pr.csv", csv_ok, "text/csv")},
        )
        assert r1.status_code == 200
        assert r1.json()["canonical_status"] == "PARSED"

        r2 = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("pr.csv", csv_ok, "text/csv")},
        )
        assert r2.status_code == 200
        assert r2.json()["canonical_status"] == "DUPLICATE"
        assert len(client.get("/api/documents", params={"client_id": "c1"}).json()["documents"]) == before_count + 1


def test_18_duplicate_task_prevention_and_lifecycle():
    with TestClient(app) as client:
        payload = {
            "client_id": "c1",
            "title": "Collect supplier GSTR-1 proof for INV-003",
            "priority": "High",
            "due_date": "2026-12-20",
            "related_finding_id": "F-INV003",
        }
        t1 = client.post("/api/tasks", json=payload)
        assert t1.status_code == 200
        assert t1.json()["created"] is True
        task_id = t1.json()["task"]["id"]

        t2 = client.post("/api/tasks", json=payload)
        assert t2.status_code == 200
        assert t2.json()["created"] is False
        assert t2.json()["task"]["id"] == task_id

        detail = client.get(f"/api/tasks/{task_id}")
        assert detail.status_code == 200

        upd = client.patch(f"/api/tasks/{task_id}", json={"status": "Completed"})
        assert upd.status_code == 200
        assert upd.json()["task"]["status"] == "Completed"

        deny_del = client.delete(f"/api/tasks/{task_id}", params={"confirm": False})
        assert deny_del.status_code == 400
        ok_del = client.delete(f"/api/tasks/{task_id}", params={"confirm": True})
        assert ok_del.status_code == 200


def test_19_review_approval_and_transition_guard():
    with TestClient(app) as client:
        created = client.post(
            "/api/reviews",
            json={
                "client_id": "c1",
                "period": "2026-11",
                "category": "VALUE_MISMATCH",
                "evidence": "INV-002 INR 500.00 difference",
                "proposed_action": "Request supplier credit note clarification",
                "draft_content": "Draft notice for INV-002 discrepancy.",
            },
        )
        assert created.status_code == 200
        rev_id = created.json()["review"]["id"]

        dec = client.post(
            f"/api/reviews/{rev_id}/decision",
            json={"action": "APPROVE_DRAFT", "reviewer": "Partner CA", "comment": "Verified with ledger."},
        )
        assert dec.status_code == 200
        assert dec.json()["review"]["status"] == "APPROVED"
        assert len(dec.json()["decisions"]) == 1

        # Disallow re-deciding an already-finalized review
        second = client.post(
            f"/api/reviews/{rev_id}/decision",
            json={"action": "REJECT", "reviewer": "Partner CA", "comment": "Late change"},
        )
        assert second.status_code == 400


def test_20_rejection_without_required_comment():
    with TestClient(app) as client:
        rev_id = client.post(
            "/api/reviews",
            json={
                "client_id": "c1",
                "period": "2026-11",
                "proposed_action": "Send client reminder",
                "draft_content": "Draft body",
            },
        ).json()["review"]["id"]

        bad_reject = client.post(
            f"/api/reviews/{rev_id}/decision",
            json={"action": "REJECT", "reviewer": "Partner CA", "comment": "   "},
        )
        assert bad_reject.status_code == 400

        good_reject = client.post(
            f"/api/reviews/{rev_id}/decision",
            json={"action": "REJECT", "reviewer": "Partner CA", "comment": "Need original tax invoice copy."},
        )
        assert good_reject.status_code == 200
        assert good_reject.json()["review"]["status"] == "REJECTED"


def test_21_pdf_generation_and_pdf_ocr_handling():
    with TestClient(app) as client:
        client.post("/api/demo/load-quick")
        gen = client.post(
            "/api/reports/generate",
            json={"client_id": "C001", "report_type": "GST_RECONCILIATION", "format": "PDF", "period": "2026-11"},
        )
        assert gen.status_code == 200
        dl = client.get(gen.json()["download_url"])
        assert dl.status_code == 200
        assert dl.headers["content-type"].startswith("application/pdf")
        assert dl.content.startswith(b"%PDF-")
        assert len(dl.content) > 500

        # Selectable text PDF extraction
        pdf_bytes = _make_text_pdf_bytes(["CA360 AI Invoice Evidence INV-001 INR 10000.00"])
        pdf_up = client.post(
            "/api/documents/upload",
            data={"client_id": "C001", "period": "2026-11", "document_category": "SUPPORTING_DOCUMENT"},
            files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
        )
        assert pdf_up.status_code == 200
        assert pdf_up.json()["extracted_fields"]["ocr_required"] is False
        assert len(pdf_up.json()["extracted_fields"]["pages"]) == 1

        # Scanned/blank PDF returns honest OCR message instead of fake extraction
        blank_up = client.post(
            "/api/documents/upload",
            data={"client_id": "C001", "period": "2026-11", "document_category": "SUPPORTING_DOCUMENT"},
            files={"file": ("scanned.pdf", _make_blank_pdf_bytes(), "application/pdf")},
        )
        assert blank_up.status_code == 200
        assert blank_up.json()["canonical_status"] == "PROCESSING_UNAVAILABLE"
        assert blank_up.json()["extracted_fields"]["ocr_required"] is True
        assert "OCR required" in blank_up.json()["extracted_fields"]["preview_snippet"]


def test_22_csv_and_json_report_export():
    with TestClient(app) as client:
        ids = client.post("/api/demo/load-quick").json()
        client.post("/api/reconcile/gst", json=ids)

        csv_gen = client.post(
            "/api/reports/generate",
            json={"client_id": "C001", "report_type": "GST_RECONCILIATION", "format": "CSV", "period": "2026-11"},
        )
        assert csv_gen.status_code == 200
        csv_dl = client.get(csv_gen.json()["download_url"])
        assert csv_dl.status_code == 200
        text = csv_dl.text
        assert "CA360 AI" in text
        assert "Kovai Precision Components Pvt Ltd" in text
        assert "AI-assisted working paper. Subject to professional verification." in text

        json_gen = client.post(
            "/api/reports/generate",
            json={"client_id": "C001", "report_type": "CLIENT_READINESS", "format": "JSON", "period": "2026-11"},
        )
        assert json_gen.status_code == 200
        json_dl = client.get(json_gen.json()["download_url"]).json()
        assert json_dl["footer"] == "AI-assisted working paper. Subject to professional verification."


def test_23_ai_service_unavailable(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AI_SERVICE_URL", "http://127.0.0.1:59999")
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with TestClient(app) as client:
        ids = client.post("/api/demo/load-quick").json()
        client.post("/api/reconcile/gst", json=ids)

        chat = client.post(
            "/api/assistant/chat",
            json={"client_id": "C001", "period": "2026-11", "question": "Which invoices require attention?"},
        )
        assert chat.status_code == 200
        body = chat.json()
        assert body["mode"] == "deterministic_fallback"
        assert body["review_required"] is True
        assert body["ai_service_status"] == "ai_unavailable"
        assert len(body["evidence_ids"]) == 2

        summ = client.post("/api/assistant/summarize", json={"client_id": "C001", "period": "2026-11"})
        assert summ.status_code == 200 and summ.json()["mode"] == "deterministic_fallback"

        fol = client.post("/api/assistant/followup", json={"client_id": "C001", "period": "2026-11"})
        assert fol.status_code == 200 and fol.json()["mode"] == "deterministic_fallback"

        abstain = client.post("/api/knowledge/search", json={"query": "Unverified crypto GST rule 2029"})
        assert abstain.status_code == 200
        assert abstain.json()["abstained"] is True
        assert "Insufficient verified regulatory evidence." in abstain.json()["message"]


def test_24_advanced_synthetic_dataset():
    expected_path = REPO_ROOT / "sample_data" / "advanced_demo" / "expected_results.json"
    expected = json.loads(expected_path.read_text(encoding="utf-8"))

    with TestClient(app) as client:
        ids = client.post("/api/demo/load-advanced").json()
        rec = client.post("/api/reconcile/gst", json=ids)
        assert rec.status_code == 200
        s = rec.json()["summary"]
        assert s["matched"] == expected["matched"] == 86
        assert s["mismatched"] == expected["mismatched"] == 6
        assert s["missing_in_2b"] == expected["missing_in_2b"] == 8
        assert s["unique_exceptions"] == expected["unique_reconciliation_exceptions"] == 14
        assert s["duplicate_rows"] == expected["additional_duplicate_rows"] == 5
        assert s["purchase_total"] == expected["raw_purchase_total"]
        assert s["canonical_purchase_total"] == expected["canonical_purchase_total"]
        assert s["gstr2b_total"] == expected["gstr2b_total"]

        missing_info = client.get("/api/clients/C001/missing-documents", params={"period": "2026-11"}).json()
        assert missing_info["configured"] is True
        assert "Sales Register" in missing_info["missing_documents"]


def test_25_dashboard_statistics_and_verification_after_workflow_changes():
    with TestClient(app) as client:
        before = client.get("/api/dashboard").json()
        initial_clients = before["metrics"]["total_clients"]

        ids = client.post("/api/demo/load-quick").json()
        client.post("/api/reconcile/gst", json=ids)
        verify = client.post("/api/verify", json={"client_id": "C001", "period": "2026-11"})
        assert verify.status_code == 200
        assert "certified statutory audit conclusion" in verify.json()["disclaimer"]

        client.post("/api/tasks", json={"client_id": "C001", "title": "Follow up INV-003", "priority": "High"})
        rev = client.post(
            "/api/reviews",
            json={"client_id": "C001", "period": "2026-11", "proposed_action": "CA check", "draft_content": "Draft"},
        ).json()["review"]

        after = client.get("/api/dashboard", params={"client_id": "C001", "period": "2026-11"}).json()
        assert after["metrics"]["total_clients"] > initial_clients
        assert after["metrics"]["open_discrepancies"] >= 2
        assert after["metrics"]["pending_ca_reviews"] >= 1
        assert len(after["recent_activity"]) > 0

        # Approving the review decrements pending reviews
        client.post(
            f"/api/reviews/{rev['id']}/decision",
            json={"action": "APPROVE_DRAFT", "reviewer": "Partner CA"},
        )
        after_approve = client.get("/api/dashboard", params={"client_id": "C001", "period": "2026-11"}).json()
        assert after_approve["metrics"]["pending_ca_reviews"] == after["metrics"]["pending_ca_reviews"] - 1

        # Activity feed and demo reset confirmation guard
        act = client.get("/api/activity", params={"client_id": "C001"}).json()["activity"]
        assert len(act) >= 2
        assert client.post("/api/demo/reset", json={"confirm": False}).status_code == 400
        assert client.post("/api/demo/reset", json={"confirm": True}).status_code == 200


def test_section33_performance_benchmarks():
    """Measure reconciliation engine execution latency on 3, 100, 500, and 1000 synthetic invoices."""
    timings_ms: dict[int, float] = {}
    for count in (3, 100, 500, 1000):
        pr_rows = []
        g2b_rows = []
        for idx in range(1, count + 1):
            sup = f"SUP-{((idx - 1) % 20) + 1:02d}"
            inv = f"BENCH-{idx:05d}"
            amt = Decimal("1000.00") + Decimal(idx)
            pr_rows.append({"supplier_id": sup, "invoice_no": inv, "invoice_date": "2026-11-10", "taxable_value": str(amt)})
            if idx % 10 != 0:
                g2b_amt = amt - Decimal("100.00") if idx % 15 == 0 else amt
                g2b_rows.append({"supplier_id": sup, "invoice_no": inv, "invoice_date": "2026-11-10", "taxable_value": str(g2b_amt)})

        t0 = time.perf_counter()
        result = reconcile_gst_records(pr_rows, g2b_rows, client_id="BENCH", period="2026-11")
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        timings_ms[count] = elapsed_ms

        assert result["total_records"] == count
        expected_missing = count // 10
        assert result["summary"]["missing_in_2b"] == expected_missing

    print(f"SECTION33_BENCHMARK_MS={json.dumps(timings_ms)}")


def test_elevenlabs_tts_and_key_redaction(isolated_workspace: Path, monkeypatch: pytest.MonkeyPatch):
    from app.backend.logging_config import redact_sensitive_text

    sample_el_key = "sk_" + ("a" * 48)
    sample_aq_key = "AQ." + ("Ab8RN6abcdef12345678")
    monkeypatch.setenv("ELEVENLABS_API_KEY", sample_el_key)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert "[REDACTED" in redact_sensitive_text(f"header xi-api-key={sample_el_key}")
    assert sample_el_key not in redact_sensitive_text(f"failed key={sample_el_key}")
    assert "[REDACTED_API_KEY]" in redact_sensitive_text(f"Authorization {sample_el_key}")
    assert "[REDACTED_API_KEY]" in redact_sensitive_text(f"key={sample_aq_key}")
    assert sample_aq_key not in redact_sensitive_text(f"key={sample_aq_key}")

    with TestClient(app) as client:
        status = client.get("/api/system/status").json()
        assert status["elevenlabs_configured"] is True
        assert sample_el_key not in json.dumps(status)

        monkeypatch.setattr("app.routes.assistant_reg.synthesize_elevenlabs_speech", lambda *args, **kwargs: (b"ID3FAKEAUDIO", "live_elevenlabs"))
        ok = client.post("/api/assistant/tts", json={"text": "Invoice INV-002 has an INR 500 discrepancy."})
        assert ok.status_code == 200
        assert ok.headers["content-type"].startswith("audio/mpeg")
        assert ok.content == b"ID3FAKEAUDIO"

        monkeypatch.setattr("app.routes.assistant_reg.synthesize_elevenlabs_speech", lambda *args, **kwargs: (None, "elevenlabs_unavailable"))
        fail = client.post("/api/assistant/tts", json={"text": "Fallback check"})
        assert fail.status_code == 503

        proj = client.post(
            "/api/assistant/chat",
            json={"client_id": "c1", "question": "What is CA360 AI and how does it help CA firms?"},
        )
        assert proj.status_code == 200
        assert "HackNorth 2026" in proj.json()["answer"]

        reg_chat = client.post(
            "/api/assistant/chat",
            json={"client_id": "c1", "question": "How does IMS affect GSTR-3B ITC claims?"},
        )
        assert reg_chat.status_code == 200
        assert len(reg_chat.json()["citations"]) >= 1

        ta_chat = client.post(
            "/api/assistant/chat",
            json={"client_id": "c1", "question": "CA360 AI என்றால் என்ன?"},
        )
        assert ta_chat.status_code == 200
        assert "HackNorth" in ta_chat.json()["answer"]

        monkeypatch.setattr("app.routes.assistant_reg.ENV_FILE", isolated_workspace.parent / ".env.test")
        assert client.post("/api/assistant/test-gemini", json={"api_key": "   "}).json()["success"] is False
        cfg = client.post("/api/assistant/configure", json={"elevenlabs_voice_id": "21m00Tcm4TlvDq8ikWAM"})
        assert cfg.status_code == 200
        assert cfg.json()["elevenlabs_voice_id"] == "21m00Tcm4TlvDq8ikWAM"

        attach_csv = (
            "supplier_id,invoice_id,invoice_date,taxable_value\n"
            "SUP-Z,INV-901,2026-11-05,12345.00\n"
        ).encode("utf-8")
        up = client.post(
            "/api/documents/upload",
            data={"client_id": "c1", "period": "2026-11", "financial_year": "2026-27", "document_category": "PURCHASE_REGISTER"},
            files={"file": ("attached_sample.csv", attach_csv, "text/csv")},
        )
        assert up.status_code == 200
        attached_id = up.json()["document"]["id"]
        attach_chat = client.post(
            "/api/assistant/chat",
            json={
                "client_id": "c1",
                "period": "2026-11",
                "question": "Summarize the attached file",
                "attached_document_id": attached_id,
            },
        )
        assert attach_chat.status_code == 200
        assert "attached_sample.csv" in attach_chat.json()["answer"]
