"""End-to-end backend tests for CA360 AI."""

from pathlib import Path
from fastapi.testclient import TestClient

from app.backend.main import app
from app.database import db

BASE_DIR = Path(__file__).resolve().parents[1]


def setup_function():
    db.init_db(force_seed=True)


client = TestClient(app)


def test_health_and_dashboard():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    data = dash.json()
    assert len(data["clients"]) == 4
    assert data["metrics"]["pending_approvals"] >= 2


def test_slide7_demo_reconciliation():
    r = client.get("/api/reconciliation/demo")
    assert r.status_code == 200
    rec = r.json()
    assert rec["total_records"] == 3
    assert rec["matched_count"] == 1
    assert rec["exception_count"] == 2
    assert rec["books_total"] == 23000.0
    assert rec["gstr2b_total"] == 17500.0
    statuses = {row["invoice_no"]: row["status"] for row in rec["rows"]}
    assert statuses["INV-001"] == "Matched"
    assert statuses["INV-002"] == "₹500 difference"
    assert statuses["INV-003"] == "Missing in 2B"


def test_effective_date_qa_and_safe_abstention():
    r1 = client.post(
        "/api/qa",
        json={"question": "How does IMS affect GSTR-3B ITC claims?", "tax_year": "TY 2026-27", "client_id": "c1"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["abstained"] is False
    assert d1["citations"][0]["document_type"] == "Notification No. 18/2026-CT"

    r2 = client.post(
        "/api/qa",
        json={"question": "How does IMS affect GSTR-3B ITC claims?", "tax_year": "FY 2024-25", "client_id": "c1"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["abstained"] is False
    assert "40/2021-CT" in d2["citations"][0]["document_type"]

    r3 = client.post(
        "/api/qa",
        json={"question": "Can we claim ITC without invoice on missing evidence?", "tax_year": "TY 2026-27"},
    )
    assert r3.status_code == 200
    assert r3.json()["abstained"] is True


def test_document_upload_duplicate_and_period_check():
    dup_file = BASE_DIR / "sample_data" / "purchase_register_with_duplicate.csv"
    with open(dup_file, "rb") as f:
        r = client.post(
            "/api/documents/check",
            data={"client_id": "c1", "expected_period": "Nov 2026"},
            files={"file": ("purchase_register_with_duplicate.csv", f, "text/csv")},
        )
    assert r.status_code == 200
    res = r.json()
    codes = {flag["code"] for flag in res["flags"]}
    assert "DUPLICATE_INVOICE" in codes
    assert "PERIOD_MISMATCH" in codes
    assert "MISSING_REQUIRED_FIELDS" in codes


def test_orchestrator_approval_and_bench():
    orch = client.post(
        "/api/orchestrator/run",
        json={"instruction": "Run Nov 2026 GST readiness check and draft follow-up", "client_id": "c1"},
    )
    assert orch.status_code == 200
    odata = orch.json()
    assert "Finance & Readiness Agent" in odata["selected_agents"]
    assert odata["created_approval"] is not None

    ap_id = odata["created_approval"]["id"]
    dec = client.post(f"/api/approvals/{ap_id}", json={"decision": "approved", "reviewer": "CA Demo"})
    assert dec.status_code == 200
    assert dec.json()["approval"]["status"] == "Approved & Sent"

    bench = client.get("/api/bench")
    assert bench.status_code == 200
    bdata = bench.json()
    assert bdata["metrics"]["test_size"] == 6
    assert bdata["metrics"]["exception_recall_pct"] == 100.0
