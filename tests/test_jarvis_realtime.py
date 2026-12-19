"""Regression & feature tests for CA360 Jarvis real-time briefing, knowledge trainer, and safe actions."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.backend.main import app
from app.database import db
from app.routes import clients_docs
from app.services import reporting


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = tmp_path / "jarvis_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("AI_SERVICE_URL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr(clients_docs, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(reporting, "REPORTS_DIR", tmp_path / "generated_reports")
    db.init_db(force_seed=True)
    return TestClient(app)


def test_jarvis_briefing_returns_live_pulse(client):
    resp = client.get("/api/assistant/briefing?client_id=c1")
    assert resp.status_code == 200
    data = resp.json()
    assert "briefing" in data
    assert "Firm-Wide Live Pulse" in data["briefing"]
    assert "IST" in data["server_time_ist"]
    assert data["pulse"]["active_clients"] >= 1


def test_jarvis_knowledge_crud_and_client_isolation(client):
    # Add a firm-wide rule
    r_firm = client.post(
        "/api/assistant/knowledge",
        json={
            "title": "GSTR-2B Follow-Up SLA",
            "category": "sop",
            "scope": "firm",
            "keywords": ["sla", "follow-up window"],
            "content": "Contact suppliers within 48 hours of GSTR-2B variance detection.",
        },
    )
    assert r_firm.status_code == 200
    firm_id = r_firm.json()["entry"]["id"]

    # Add a client-scoped rule strictly for c1
    r_c1 = client.post(
        "/api/assistant/knowledge",
        json={
            "title": "Secret Alpha Preference",
            "category": "client_note",
            "scope": "client",
            "client_id": "c1",
            "keywords": ["alpha pref", "secret alpha"],
            "content": "Always CC CFO Ramesh for c1 invoices above INR 1,00,000.",
        },
    )
    assert r_c1.status_code == 200
    c1_id = r_c1.json()["entry"]["id"]

    # Verify c1 sees both, c2 sees only firm-wide rule
    list_c1 = client.get("/api/assistant/knowledge?client_id=c1").json()["entries"]
    list_c2 = client.get("/api/assistant/knowledge?client_id=c2").json()["entries"]
    ids_c1 = {e["id"] for e in list_c1}
    ids_c2 = {e["id"] for e in list_c2}
    assert firm_id in ids_c1 and c1_id in ids_c1
    assert firm_id in ids_c2 and c1_id not in ids_c2

    # Chat on c1 matches firm SLA rule
    chat = client.post(
        "/api/assistant/chat",
        json={"client_id": "c1", "question": "What is our GSTR-2B follow-up window SLA?"},
    )
    assert chat.status_code == 200
    assert "48 hours" in chat.json()["answer"]

    # Delete removes entry
    d_res = client.delete(f"/api/assistant/knowledge/{c1_id}")
    assert d_res.status_code == 200
    assert d_res.json()["deleted"] is True


def test_jarvis_safe_task_action_is_idempotent(client):
    r1 = client.post(
        "/api/assistant/chat",
        json={"client_id": "c1", "question": "Create a follow-up task for INV-009"},
    )
    assert r1.status_code == 200
    act1 = r1.json()["executed_action"]
    assert act1 is not None
    assert act1["type"] == "task_created"

    # Repeating the request must NOT duplicate the task
    r2 = client.post(
        "/api/assistant/chat",
        json={"client_id": "c1", "question": "Create a follow-up task for INV-009"},
    )
    assert r2.status_code == 200
    act2 = r2.json()["executed_action"]
    assert act2 is not None
    assert act2["type"] == "task_exists"
    assert act2["id"] == act1["id"]

    # Repeating INV-002 creates once and then deduplicates immediately
    r_inv2_a = client.post(
        "/api/assistant/chat",
        json={"client_id": "c1", "question": "Create a follow-up task for INV-002"},
    )
    assert r_inv2_a.status_code == 200
    assert r_inv2_a.json()["executed_action"]["type"] == "task_created"
    r_inv2_b = client.post(
        "/api/assistant/chat",
        json={"client_id": "c1", "question": "Create a follow-up task for INV-002"},
    )
    assert r_inv2_b.status_code == 200
    assert r_inv2_b.json()["executed_action"]["type"] == "task_exists"
    assert r_inv2_b.json()["executed_action"]["id"] == r_inv2_a.json()["executed_action"]["id"]


def test_jarvis_safe_review_action_stays_pending(client):
    resp = client.post(
        "/api/assistant/chat",
        json={"client_id": "c1", "question": "Queue a review draft for INV-003"},
    )
    assert resp.status_code == 200
    act = resp.json()["executed_action"]
    assert act is not None
    assert act["type"] == "review_queued"
    assert act["status"] == "PENDING_REVIEW"
