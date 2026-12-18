from io import BytesIO
from fastapi.testclient import TestClient
from pypdf import PdfReader
from app.backend.main import app
from app.services.reporting import build_report_payload, render_report_pdf

def test_approval_note_in_export(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    with TestClient(app) as c:
        params = dict(client_id="c1", period="2026-11", use_demo_data=True)
        row = c.post("/api/reconciliation/run", data=params).json()["queued_approval"]
        ref = row["id"]
        url = "/api/approvals/" + ref
        for decision, status in [("return_for_correction","Returned"), ("request_evidence","Evidence Requested")]:
            updated = c.post(url, json={"decision": decision, "reviewer_comment":"Check INV-003"}).json()["approval"]
            assert updated["status"] == status
            assert updated["draft_content"] == row["draft_content"]
        for client, period in [("c1","2026-10"),("c2","2026-11")]:
            assert ref not in str(build_report_payload(client,"REVIEW_SUMMARY",period))
        data = build_report_payload("c1","GST_RECONCILIATION","2026-11")
        pdf = PdfReader(BytesIO(render_report_pdf(data)))
        body = " ".join(page.extract_text() for page in pdf.pages)
        for text in [ref,"Evidence Requested","Check INV-003"]:
            assert text in body
