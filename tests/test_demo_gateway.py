import json
from pathlib import Path
from fastapi.testclient import TestClient
from app.backend.main import app
from app.ai import llm
from app.database import db


def test_review_and_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/demo.db")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "ai-service"))
    import reviewer
    db.init_db(force_seed=True)
    monkeypatch.setattr(llm, "demo_reviewer", reviewer)
    def plan(prompt):
        statuses = json.loads(prompt[prompt.index('{"question"'):])["statuses"]
        return json.dumps(dict(intent="all", actions=["verify_amount" if s=="VALUE_MISMATCH" else "request_invoice" for s in statuses]))
    monkeypatch.setattr(reviewer, "ask", plan)
    monkeypatch.setattr("app.routes.assistant_reg.generate_gemini_response", lambda *a: None)
    with TestClient(app) as c:
        ids = c.post("/api/demo/load-quick").json()
        assert c.post("/api/reconcile/gst", json=ids).status_code == 200
        q = dict(client_id="C001",period="2026-11",question="Which invoices require my attention?")
        answer = c.post("/api/assistant/chat",json=q).json()
        assert answer["mode"]=="live_ai" and len(answer["evidence_ids"])==2, answer
        monkeypatch.setattr(reviewer,"ask",lambda prompt: "{}")
        fallback = c.post("/api/assistant/chat",json=q).json()
        assert fallback["mode"]!="live_ai"
