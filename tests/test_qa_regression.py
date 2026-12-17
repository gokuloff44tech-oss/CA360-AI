"""Comprehensive QA regression tests covering financial scenarios A/B/C, isolation, parsing, transactions, and resilience."""

from __future__ import annotations

import io
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.accounting.reconciliation import reconcile_gst_records
from app.ai import llm
from app.backend.logging_config import SensitiveDataFilter
from app.backend.main import app
from app.database import db
from app.documents.extractor import extract_document_data
from app.documents.validator import validate_document


@pytest.fixture(autouse=True)
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    test_db = tmp_path / "ca360_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{test_db}")
    db.init_db(force_seed=True)
    yield


def _xlsx_bytes(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_lifespan_startup_and_all_primary_get_routes():
    with TestClient(app) as client:
        for path in (
            "/",
            "/health",
            "/api/health",
            "/dashboard",
            "/api/dashboard",
            "/clients",
            "/api/clients",
            "/clients/c1",
            "/api/clients/c1",
            "/regulatory/updates",
            "/api/regulatory/updates",
            "/documents",
            "/api/documents",
            "/reconciliation/demo",
            "/api/reconciliation/demo",
            "/approvals",
            "/api/approvals",
            "/tasks",
            "/api/tasks",
            "/audit-logs",
            "/api/audit-logs",
            "/bench",
            "/api/bench",
            "/reports/c1",
            "/api/reports/c1",
        ):
            res = client.get(path)
            assert res.status_code == 200, f"Expected 200 on {path}, got {res.status_code}"

        pdf_res = client.get("/api/reports/c1/pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"].startswith("application/pdf")
        assert pdf_res.content.startswith(b"%PDF")


def test_cors_configuration_compliant():
    cors_mw = [m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware"]
    assert cors_mw
    kwargs = cors_mw[0].kwargs
    assert not (kwargs["allow_origins"] == ["*"] and kwargs["allow_credentials"] is True)

    with TestClient(app) as client:
        preflight = client.options(
            "/api/health",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_monetary_precision_paise_no_float_drift():
    rec_add = reconcile_gst_records(
        [
            {"invoice_no": "INV-A", "supplier_name": "Alpha", "taxable_value": "0.10"},
            {"invoice_no": "INV-B", "supplier_name": "Alpha", "taxable_value": "0.20"},
        ],
        [
            {"invoice_no": "INV-A", "supplier_name": "Alpha", "taxable_value": "0.10"},
            {"invoice_no": "INV-B", "supplier_name": "Alpha", "taxable_value": "0.20"},
        ],
    )
    assert rec_add["books_total"] == 0.3
    assert rec_add["gstr2b_total"] == 0.3
    assert rec_add["variance"] == 0.0
    assert rec_add["exception_count"] == 0

    rec_paise = reconcile_gst_records(
        [{"invoice_no": "INV-1", "supplier_name": "Alpha", "taxable_value": "1000.01"}],
        [{"invoice_no": "INV-1", "supplier_name": "Alpha", "taxable_value": "1000.00"}],
    )
    assert rec_paise["exception_count"] == 1
    assert rec_paise["rows"][0]["difference"] == 0.01
    assert "difference" in rec_paise["rows"][0]["status"]


def test_financial_scenarios_a_b_c_dynamic_updates(monkeypatch):
    from app.routes import assistant_reg
    monkeypatch.setattr(assistant_reg, 'call_ai_gateway', lambda *a: (None, 'offline'))
    def check_evidence(client, count):
        response = client.post('/api/assistant/chat', json={
            'client_id': 'c1', 'period': 'Nov 2026', 'question': 'Which invoices need review?'})
        assert response.status_code == 200, response.text
        assert len(response.json()['evidence_ids']) == count, response.text

    pr_csv = (
        b"invoice_no,invoice_date,supplier_gstin,supplier_name,taxable_value,period\n"
        b"INV-001,2026-11-05,33AAACV1234F1Z2,Vanguard Yarns Pvt Ltd,10000,Nov 2026\n"
        b"INV-002,2026-11-12,33AABCL5678G1Z9,Lakshmi Dyeing Works,8000,Nov 2026\n"
        b"INV-003,2026-11-19,33AADCS9012H1Z4,Southern Logistics LLP,5000,Nov 2026\n"
    )
    g2b_a = (
        b"invoice_no,invoice_date,supplier_gstin,supplier_name,taxable_value,period\n"
        b"INV-001,2026-11-05,33AAACV1234F1Z2,Vanguard Yarns Pvt Ltd,10000,Nov 2026\n"
        b"INV-002,2026-11-12,33AABCL5678G1Z9,Lakshmi Dyeing Works,7500,Nov 2026\n"
    )
    g2b_b = (
        b"invoice_no,invoice_date,supplier_gstin,supplier_name,taxable_value,period\n"
        b"INV-001,2026-11-05,33AAACV1234F1Z2,Vanguard Yarns Pvt Ltd,10000,Nov 2026\n"
        b"INV-002,2026-11-12,33AABCL5678G1Z9,Lakshmi Dyeing Works,8000,Nov 2026\n"
    )
    g2b_c = (
        b"invoice_no,invoice_date,supplier_gstin,supplier_name,taxable_value,period\n"
        b"INV-001,2026-11-05,33AAACV1234F1Z2,Vanguard Yarns Pvt Ltd,10000,Nov 2026\n"
        b"INV-002,2026-11-12,33AABCL5678G1Z9,Lakshmi Dyeing Works,8000,Nov 2026\n"
        b"INV-003,2026-11-19,33AADCS9012H1Z4,Southern Logistics LLP,5000,Nov 2026\n"
    )

    with TestClient(app) as client:
        # Scenario A: 23,000 vs 17,500 -> 2 exceptions
        res_a = client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "Nov 2026"},
            files={
                "purchase_register": ("pr.csv", pr_csv, "text/csv"),
                "gstr_2b": ("2b_a.csv", g2b_a, "text/csv"),
            },
        )
        assert res_a.status_code == 200
        rec_a = res_a.json()["reconciliation"]
        assert rec_a["books_total"] == 23000.0
        assert rec_a["gstr2b_total"] == 17500.0
        assert rec_a["variance"] == 5500.0
        assert rec_a["exception_count"] == 2
        check_evidence(client, 2)
        dash_a = client.get("/api/dashboard?client_id=c1").json()
        assert dash_a["metrics"]["latest_gstr2b_total"] == 17500.0
        assert dash_a["metrics"]["latest_exceptions"] == 2
        score_a = dash_a["active_client"]["readiness_score"]

        # Scenario B: Correct INV-002 to 8000 -> 23,000 vs 18,000 -> 1 exception
        res_b = client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "Nov 2026"},
            files={
                "purchase_register": ("pr.csv", pr_csv, "text/csv"),
                "gstr_2b": ("2b_b.csv", g2b_b, "text/csv"),
            },
        )
        assert res_b.status_code == 200
        rec_b = res_b.json()["reconciliation"]
        assert rec_b["books_total"] == 23000.0
        assert rec_b["gstr2b_total"] == 18000.0
        assert rec_b["variance"] == 5000.0
        assert rec_b["matched_count"] == 2
        assert rec_b["exception_count"] == 1
        check_evidence(client, 1)
        dash_b = client.get("/api/dashboard?client_id=c1").json()
        assert dash_b["metrics"]["latest_gstr2b_total"] == 18000.0
        assert dash_b["metrics"]["latest_exceptions"] == 1
        score_b = dash_b["active_client"]["readiness_score"]
        assert score_b > score_a

        # Scenario C: Add INV-003 at 5000 -> 23,000 vs 23,000 -> 0 exceptions
        res_c = client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "Nov 2026"},
            files={
                "purchase_register": ("pr.csv", pr_csv, "text/csv"),
                "gstr_2b": ("2b_c.csv", g2b_c, "text/csv"),
            },
        )
        assert res_c.status_code == 200
        rec_c = res_c.json()["reconciliation"]
        assert rec_c["books_total"] == 23000.0
        assert rec_c["gstr2b_total"] == 23000.0
        assert rec_c["variance"] == 0.0
        assert rec_c["matched_count"] == 3
        assert rec_c["exception_count"] == 0
        check_evidence(client, 0)
        assert res_c.json()["queued_approval"] is None

        dash_c = client.get("/api/dashboard?client_id=c1").json()
        assert dash_c["metrics"]["latest_gstr2b_total"] == 23000.0
        assert dash_c["metrics"]["latest_variance"] == 0.0
        assert dash_c["metrics"]["latest_exceptions"] == 0
        assert dash_c["metrics"]["pending_approvals"] == 0
        assert dash_c["active_client"]["readiness_score"] > score_b
        assert "Missing Invoice Evidence (INV-003)" not in dash_c["active_client"]["pending_docs"]

        report_c = client.get("/api/reports/c1?period=Nov%202026").json()
        assert report_c["summary"]["gstr2b_total"] == 23000.0
        assert report_c["summary"]["exception_count"] == 0


def test_frontend_csv_aliases_and_excel_xlsx_parsing_and_recon():
    fe_pr = (
        b"Invoice ID,Supplier,Supplier GSTIN,Taxable Value\n"
        b"INV-001,Supplier A,33AAACV1234F1Z2,10000\n"
        b"INV-002,Supplier B,33AABCL5678G1Z9,8000\n"
        b"INV-003,Supplier C,33AADCS9012H1Z4,5000\n"
    )
    fe_2b = _xlsx_bytes(
        [
            ["Invoice ID", "Supplier", "Supplier GSTIN", "Taxable Value"],
            ["INV-001", "Supplier A", "33AAACV1234F1Z2", 10000],
            ["INV-002", "Supplier B", "33AABCL5678G1Z9", 7500],
        ]
    )

    with TestClient(app) as client:
        res = client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "Nov 2026"},
            files={
                "purchase_register": ("template_purchase_register.csv", fe_pr, "text/csv"),
                "gstr_2b": ("gstr2b.xlsx", fe_2b, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            },
        )
        assert res.status_code == 200
        rec = res.json()["reconciliation"]
        assert rec["books_total"] == 23000.0
        assert rec["gstr2b_total"] == 17500.0
        assert rec["exception_count"] == 2


def test_duplicate_invoice_detection_variants():
    dup_diff_amount = (
        b"invoice_no,invoice_date,supplier_gstin,supplier_name,taxable_value,period\n"
        b"INV-002,2026-11-12,33AABCL5678G1Z9,Lakshmi Dyeing Works,8000,Nov 2026\n"
        b"INV-002,2026-11-12,33AABCL5678G1Z9,Lakshmi Dyeing Works,9000,Nov 2026\n"
    )
    ext = extract_document_data("purchase_register.csv", dup_diff_amount)
    val = validate_document(ext, "purchase_register", "Nov 2026")
    assert "INV-002" in val["duplicate_invoices"]

    rec_books_dup = reconcile_gst_records(
        ext["rows"],
        [{"invoice_no": "INV-002", "supplier_gstin": "33AABCL5678G1Z9", "supplier_name": "Lakshmi Dyeing Works", "taxable_value": 8000}],
    )
    assert rec_books_dup["books_total"] == 17000.0
    assert rec_books_dup["rows"][0]["status"] == "Duplicate in Books"
    assert rec_books_dup["exception_count"] == 1

    rec_2b_dup = reconcile_gst_records(
        [{"invoice_no": "INV-002", "supplier_gstin": "33AABCL5678G1Z9", "supplier_name": "Lakshmi Dyeing Works", "taxable_value": 8000}],
        [
            {"invoice_no": "INV-002", "supplier_gstin": "33AABCL5678G1Z9", "supplier_name": "Lakshmi Dyeing Works", "taxable_value": 8000},
            {"invoice_no": "INV-002", "supplier_gstin": "33AABCL5678G1Z9", "supplier_name": "Lakshmi Dyeing Works", "taxable_value": 8000},
        ],
    )
    assert rec_2b_dup["rows"][0]["status"] == "Duplicate in 2B"
    assert rec_2b_dup["exception_count"] == 1


def test_client_and_period_isolation():
    oct_csv = (
        b"invoice_no,invoice_date,supplier_gstin,supplier_name,taxable_value,period\n"
        b"INV-099,2026-10-09,33AAACR5055K1Z2,Test Supplier,4200,Oct 2026\n"
    )
    with TestClient(app) as client:
        # Dashboard client isolation for c2
        dash_c2 = client.get("/api/dashboard?client_id=c2").json()
        assert all(a["client_id"] == "c2" for a in dash_c2["approvals"])
        assert all(t["client_id"] == "c2" for t in dash_c2["tasks"])
        assert all(log_row["client_id"] == "c2" for log_row in dash_c2["audit_logs"])
        assert dash_c2["latest_reconciliation"] is None

        # Orchestrator for c2 must not leak c1's demo data
        orch_c2 = client.post(
            "/api/orchestrator/run",
            json={"instruction": "Run GST readiness check", "client_id": "c2"},
        )
        assert orch_c2.status_code == 200
        assert "reconciliation" not in orch_c2.json()["findings"]

        # Period isolation: upload Oct 2026 doc for c1 and verify Nov 2026 queries exclude it
        up_oct = client.post(
            "/api/documents/check",
            data={"client_id": "c1", "expected_period": "Oct 2026"},
            files={"file": ("oct_pr.csv", oct_csv, "text/csv")},
        )
        assert up_oct.status_code == 200

        nov_docs = client.get("/api/documents?client_id=c1&period=Nov%202026").json()["documents"]
        assert all(d["period"] == "Nov 2026" for d in nov_docs)
        oct_docs = client.get("/api/documents?client_id=c1&period=Oct%202026").json()["documents"]
        assert len(oct_docs) == 1
        assert oct_docs[0]["filename"] == "oct_pr.csv"

        # Missing document resolution dynamically updates client pending_docs
        hsn_doc = b"HSN Summary Nov 2026\nHSN 5208 Total Value INR 10000\n"
        up_hsn = client.post(
            "/api/documents/check",
            data={"client_id": "c1", "expected_period": "Nov 2026"},
            files={"file": ("hsn_outward_summary_nov2026.txt", hsn_doc, "text/plain")},
        )
        assert up_hsn.status_code == 200
        c1_detail = client.get("/api/clients/c1").json()["client"]
        assert "HSN-wise Outward Summary" not in c1_detail["pending_docs"]


def test_idempotent_repeated_requests_and_workflow():
    with TestClient(app) as client:
        # Repeated task creation returns same task without duplicates
        payload = {"client_id": "c1", "title": "Follow up INV-003 supplier", "due_date": "2026-12-20", "priority": "High"}
        t1 = client.post("/api/tasks", json=payload).json()
        t2 = client.post("/api/tasks", json=payload).json()
        assert t1["task"]["id"] == t2["task"]["id"]
        assert t1["created"] is True
        assert t2["created"] is False

        patched = client.patch(f"/api/tasks/{t1['task']['id']}", json={"status": "Completed"})
        assert patched.status_code == 200
        assert patched.json()["task"]["status"] == "Completed"

        # Repeated identical reconciliation run reuses pending approval
        r1 = client.post("/api/reconciliation/run", data={"client_id": "c1", "period": "Nov 2026", "use_demo_data": "true"}).json()
        r2 = client.post("/api/reconciliation/run", data={"client_id": "c1", "period": "Nov 2026", "use_demo_data": "true"}).json()
        assert r1["queued_approval"]["id"] == r2["queued_approval"]["id"]


def test_schema_validation_and_invalid_uploads():
    with TestClient(app) as client:
        assert client.post("/api/tasks", json={"client_id": "c1", "title": "   ", "priority": "High"}).status_code == 422
        assert client.post("/api/tasks", json={"client_id": "c1", "title": "Valid", "priority": "BOGUS"}).status_code == 422
        assert client.patch("/api/tasks/t1", json={"status": "INVALID_STATUS"}).status_code == 422
        assert client.post("/api/qa", json={"question": "   "}).status_code == 422
        assert client.post("/api/orchestrator/run", json={"instruction": ""}).status_code == 422
        assert client.post("/api/approvals/ap1", json={"decision": "auto_send"}).status_code == 400

        # Invalid uploads
        assert client.post(
            "/api/documents/check",
            data={"client_id": "c1", "expected_period": "Nov 2026"},
            files={"file": ("empty.csv", b"", "text/csv")},
        ).status_code == 400
        assert client.post(
            "/api/documents/check",
            data={"client_id": "c1", "expected_period": "Nov 2026"},
            files={"file": ("malware.exe", b"MZ\x90\x00" * 10, "application/octet-stream")},
        ).status_code == 400
        assert client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "Nov 2026"},
            files={
                "purchase_register": ("bad.csv", b"col1,col2\n1,2\n", "text/csv"),
                "gstr_2b": ("bad2.csv", b"col1,col2\n1,2\n", "text/csv"),
            },
        ).status_code == 400
        assert client.post(
            "/api/reconciliation/run",
            data={"client_id": "c1", "period": "Nov 2026"},
            files={
                "purchase_register": ("corrupt.xlsx", b"not-a-valid-xlsx", "application/octet-stream"),
                "gstr_2b": ("corrupt2.xlsx", b"not-a-valid-xlsx", "application/octet-stream"),
            },
        ).status_code == 400


def test_transaction_rollback_on_failure():
    before_tasks = len(db.list_tasks("c1"))
    with pytest.raises(RuntimeError):
        with db.transaction() as conn:
            db.create_task(
                {"id": "t-rollback", "client_id": "c1", "title": "Should roll back"},
                conn=conn,
            )
            raise RuntimeError("Simulated mid-transaction failure")
    after_tasks = len(db.list_tasks("c1"))
    assert after_tasks == before_tasks


def test_ai_service_failure_fallback_and_no_secret_logging(monkeypatch: pytest.MonkeyPatch, caplog):
    fake_secret = "AIzaSyTestSecretKey9876543210"
    monkeypatch.setenv("AI_SERVICE_URL", "http://127.0.0.1:59999")
    monkeypatch.setenv("AI_SERVICE_TIMEOUT_S", "0.2")
    monkeypatch.setenv("GEMINI_API_KEY", fake_secret)

    # Verify logging filter redacts secrets, GSTINs, PANs, and currency amounts
    test_logger = logging.getLogger("ca360.test_redaction")
    test_logger.addFilter(SensitiveDataFilter())
    with caplog.at_level(logging.INFO, logger="ca360"):
        test_logger.warning("Failed call key=%s gstin=33AABCS1429B1Z5 pan=AABCS1429B amt=₹23,000", fake_secret)
        with TestClient(app) as client:
            qa = client.post(
                "/api/qa",
                json={"question": "How does IMS apply to GSTR-3B ITC?", "tax_year": "TY 2026-27", "client_id": "c1"},
            )
            assert qa.status_code == 200
            data = qa.json()
            assert data["abstained"] is False
            assert data["citations"]
            assert data["model_used"] == "deterministic-grounded-fallback"

    combined_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert fake_secret not in combined_logs
    assert "33AABCS1429B1Z5" not in combined_logs
    assert "AABCS1429B" not in combined_logs
    assert "23,000" not in combined_logs
    assert llm.is_gemini_configured() is True


def test_unknown_reviewer_references_are_rejected(monkeypatch):
    from app.routes import assistant_reg as gateway
    monkeypatch.setattr(gateway, "_collect_client_evidence",
                        lambda *_: [{"finding_id": "current"}])
    monkeypatch.setattr(gateway, "call_ai_gateway",
                        lambda *_: ({"answer": "Review", "evidence_ids": ["old"]}, "live_ai"))
    with TestClient(app) as client:
        resp = client.post("/api/assistant/chat", json={
            "client_id": "c1", "period": "2026-11", "question": "Which invoices?"})
        assert resp.status_code == 502


def test_no_run_does_not_lookup_other_period():
    with TestClient(app) as client:
        resp = client.post("/api/assistant/chat", json={
            "client_id": "c1", "period": "2027-01", "question": "Which invoices?"})
        assert resp.status_code == 409
        assert "Run reconciliation" in resp.json()["detail"]


def test_multiline_csv_and_spreadsheet_physical_evidence():
    csv_data = (b'Invoice ID,Supplier,Supplier GSTIN,Taxable Value\n'
                b'INV-001,"Supplier\nA",S1,10000\n\nINV-002,B,S2,8000\n')
    excel = _xlsx_bytes([
        ["Invoice ID", "Supplier", "Supplier GSTIN", "Taxable Value"],
        ["INV-001", "A", "S1", 10000], [None] * 4, ["INV-002", "B", "S2", 7500]])
    with TestClient(app) as client:
        response = client.post("/api/reconciliation/run",
            data={"client_id": "c1", "period": "2026-11"},
            files={"purchase_register": ("source.csv", csv_data), "gstr_2b": ("return.xlsx", excel)})
        assert response.status_code == 200, response.text
        rec = response.json()["reconciliation"]
        row = next(r for r in rec["rows"] if r["invoice_no"] == "INV-002")
        assert row["books_rows"] == [5] and row["gstr2b_rows"] == [4]
        assert row["books_file"] == "source.csv" and row["gstr2b_file"] == "return.xlsx"
        assert row["difference"] == 500
        assert row["finding_id"] == rec["findings"][0]["finding_id"]
        assert row in db.get_reconciliation_run(rec["id"])["rows"]


def test_reviewer_ids_and_offline_marker(monkeypatch):
    from app.routes import assistant_reg as gateway
    with TestClient(app) as client:
        rec = client.post("/api/reconciliation/run",
            data={"client_id": "c1", "period": "2026-11", "use_demo_data": "true"}).json()["reconciliation"]
        ids = [f["finding_id"] for f in rec["findings"]]
        assert len(ids) == 2
        body = {"client_id": "c1", "period": "2026-11", "question": "Which invoices?"}
        monkeypatch.setattr(gateway, "call_ai_gateway", lambda *_: (None, "ai_unavailable"))
        data = client.post("/api/assistant/chat", json=body).json()
        assert data["ai_service_used"] is False and data["mode"] == "deterministic_fallback"
        assert set(data["evidence_ids"]) == set(ids)
        monkeypatch.setattr(gateway, "call_ai_gateway",
            lambda *_: ({"draft": "Review", "evidence_ids": ["unknown"]}, "live_ai"))
        assert client.post("/api/assistant/followup", json=body).status_code == 502


def test_note_is_scoped_and_retry_safe():
    with TestClient(app) as client:
        meta = {"client_id": "c1", "period": "2026-11"}
        result = client.post("/api/reconciliation/run", data={**meta, "use_demo_data": "true"})
        assert result.status_code == 200
        finding = db.list_findings(client_id="c1", period="2026-11")[0]
        url = f"/api/findings/{finding['id']}/notes"
        body = {**meta, "note": "Verify source amount"}
        assert client.post(url, json={**body, "client_id": "c2"}).status_code == 404
        assert client.post(url, json={**body, "period": "2027-01"}).status_code == 404
        for _ in range(2):
            assert client.post(url, json=body).json()["saved"]
        assert sum("Verify source amount" in log["action"] for log in db.list_audit_logs("c1")) == 1


def test_report_keeps_long_comments_and_final_invoice():
    import pdfplumber
    from app.services.reporting import build_report_payload, render_report_pdf
    with TestClient(app) as client:
        client.post("/api/reconciliation/run", data={"client_id":"c1", "period":"2026-11", "use_demo_data":"true"})
        report = build_report_payload("c1", "GST_RECONCILIATION", "2026-11")
        rows = report["data"]["rows"]
        report["data"]["rows"] = rows * 30 + [dict(rows[0], invoice_no="INV-LAST")]
        report["reviews"] = [{"id":"r", "status":"APPROVED", "reviewer_comment":"₹500 <check> & " + "review " * 95 + "ENDNOTE"}]
        with pdfplumber.open(io.BytesIO(render_report_pdf(report))) as pdf:
            assert len(pdf.pages) > 1
            text = " ".join(page.extract_text() for page in pdf.pages)
            for expected in ("INV-LAST", "INR 500", "ENDNOTE", "November 2026"):
                assert expected in text
