from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.database import db
from app.backend.main import app
from app.ai.knowledge import build_workspace_context
from app.documents.verification import run_verification_for_client

@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("AI_SERVICE_URL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    db.init_db(force_seed=True)

def test_legacy_months_and_scope():
    for period in ("2026-11", "Nov 2026", "November 2026"):
        ids = {d["id"] for d in db.list_documents("c1", period)}
        assert ids == {"doc-c1-pr", "doc-c1-2b"}
    assert not db.list_documents("c1", "2026-10")
    assert not db.list_documents("c1", "2025-11")
    assert not db.list_documents("c2", "2026-11")

def test_checklist():
    result = db.get_missing_documents_summary("c1", "2026-11")
    assert result["received_count"] == 2
    assert result["readiness_pct"] == 50
    assert set(result["missing_documents"]) == {"Missing Invoice Evidence (INV-003)", "HSN-wise Outward Summary"}

def test_verification_api():
    with TestClient(app) as client:
        r = client.post("/api/verify", json={"client_id":"c1","period":"2026-11"})
        assert r.status_code == 200
        findings = r.json()["findings"]
        assert len(findings) == 2
        assert {f["original_value"] for f in findings} == {"Missing Invoice Evidence (INV-003)", "HSN-wise Outward Summary"}

def test_context():
    ctx = build_workspace_context("c1","2026-11",[])
    assert ctx["client"]["checklist_completion"] == "50%"
    assert ctx["documents"]["uploaded_count"] == 2
    assert len(ctx["documents"]["missing_documents"]) == 2
    assert build_workspace_context("c1","2026-10",[])["documents"]["uploaded_count"] == 0

def test_cross_source_not_duplicate():
    books = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-006,2026-11-10,1000.00\nSUP-A,INV-006,2026-11-10,1000.00\n"
    gstr = b"supplier_id,invoice_id,invoice_date,taxable_value\nSUP-A,INV-006,2026-11-10,950.00\n"
    with TestClient(app) as client:
        for category, filename, content in [("PURCHASE_REGISTER","pr_test.csv",books),("GSTR_2B","2b_test.csv",gstr)]:
            r = client.post("/api/documents/upload", data={"client_id":"c1","period":"2026-11","document_category":category},files={"file":(filename,content,"text/csv")})
            assert r.status_code == 200, r.text
        r = client.post("/api/verify",json={"client_id":"c1","period":"2026-11"})
        assert r.status_code == 200
        dup = [f for f in r.json()["findings"] if f["category"] in ("DUPLICATE_INVOICE","CONFLICTING_DUPLICATE_INVOICE")]
        assert len(dup) == 1, dup
        assert dup[0]["category"] == "DUPLICATE_INVOICE"

def test_demo_assistant_after_month_fix():
    with TestClient(app) as client:
        rec = client.post("/api/reconciliation/run",data={"client_id":"c1","period":"2026-11","use_demo_data":"true"})
        assert rec.status_code == 200
        r = client.post("/api/assistant/chat",json={"client_id":"c1","period":"2026-11","question":"Which invoices require my attention?"})
        assert r.status_code == 200
        response = r.json()
        message = response["answer"]
        assert "50%" in message and "INV-002" in message and "INV-003" in message
        assert "Purchase Register (Nov 2026)" not in message
        assert "GSTR-2B Export (Nov 2026)" not in message
        assert len(response["evidence_ids"]) == 2
