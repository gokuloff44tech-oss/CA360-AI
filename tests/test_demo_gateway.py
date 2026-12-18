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
        for route,field in [("followup","draft"),("summarize","summary")]:
            result=c.post("/api/assistant/"+route,json={"client_id":"C001","period":"2026-11"}).json()
            assert result["mode"]=="live_ai" and "INV-003" in result[field],result
        detail=c.post("/api/assistant/chat",json={**q,"question":"Explain INV-002"}).json()
        assert "500.00" in detail["answer"] and "INV-003" not in detail["answer"]
        monkeypatch.setattr(reviewer,"ask",lambda prompt: "{}")
        fallback = c.post("/api/assistant/chat",json=q).json()
        assert fallback["mode"]!="live_ai"


def test_model_discovery(monkeypatch):
    import pytest
    sdk=pytest.importorskip("adaption")
    from unittest.mock import MagicMock
    from types import SimpleNamespace
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "ai-service"))
    import reviewer
    monkeypatch.setattr(reviewer,"MODEL","test")
    monkeypatch.setenv("ADAPTION_API_KEY","placeholder")
    monkeypatch.setattr("getpass.getpass",lambda prompt:"unit-test")
    provider=MagicMock()
    client=provider.return_value.__enter__.return_value
    client.models.list.return_value.data=[SimpleNamespace(id="model-a")]
    client.responses.create.return_value.output_text='{"intent":"all","actions":["verify_amount","request_invoice"]}'
    monkeypatch.setattr(sdk,"Adaption",provider)
    assert reviewer.connect_demo()
    assert client.responses.create.call_args.kwargs["model"]=="model-a"
    assert not reviewer.invoice_question("What is my document readiness?")
    assert reviewer.invoice_question("Explain INV-002")
