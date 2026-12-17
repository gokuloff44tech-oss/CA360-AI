"""FastAPI entrypoint for CA360 AI Backend — mounts system, client, reconciliation, AI, and workflow routes."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.ai.llm import check_ai_service_health, is_elevenlabs_configured, is_gemini_configured
from app.backend.logging_config import setup_logging
from app.config import get_cors_origins, get_settings
from app.database import db
from app.evaluation.benchmark import run_benchmark
from app.rag.ingestion import list_regulatory_updates
from app.routes import assistant_reg, clients_docs, reconcile_verify, workflow_reports

logger = setup_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    db.init_db()
    logger.info("CA360 AI backend started cleanly.")
    yield


app = FastAPI(
    title="CA360 AI Backend",
    description="Regulatory Intelligence + Agentic CA Workspace API (HackNorth 2026)",
    version="1.1.0",
    lifespan=lifespan,
)

_cors_origins = get_cors_origins()
_allow_credentials = _cors_origins != ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(clients_docs.router)
app.include_router(reconcile_verify.router)
app.include_router(assistant_reg.router)
app.include_router(workflow_reports.router)


@app.get("/")
def root():
    return {
        "service": "CA360 AI Backend",
        "docs": "/docs",
        "health": "/api/health",
        "status": "/api/system/status",
    }


@app.get("/health")
@app.get("/api/health")
def health():
    db.ensure_initialized()
    return {
        "status": "ok",
        "service": "CA360 AI",
        "as_of": datetime.now().strftime("%Y-%m-%d"),
        "gemini_configured": is_gemini_configured(),
        "elevenlabs_configured": is_elevenlabs_configured(),
        "agents": [
            "CA360 Orchestrator",
            "Regulatory Research Agent",
            "CA Q&A Agent",
            "Document Intelligence Agent",
            "Finance & Readiness Agent",
            "Workflow & Report Agent",
        ],
    }


@app.get("/api/system/status")
def system_status():
    db.ensure_initialized()
    settings = get_settings()
    db_ok = False
    client_count = 0
    try:
        client_count = len(db.list_clients(include_archived=True))
        db_ok = True
    except Exception:
        db_ok = False
    return {
        "app_name": settings.app_name,
        "app_env": settings.app_env,
        "demo_mode": settings.demo_mode,
        "database": {"connected": db_ok, "dialect": "sqlite", "clients_count": client_count},
        "ai_service": check_ai_service_health(),
        "gemini_configured": is_gemini_configured(),
        "elevenlabs_configured": is_elevenlabs_configured(),
    }


@app.get("/dashboard")
@app.get("/api/dashboard")
def get_dashboard(client_id: Optional[str] = None, period: Optional[str] = None):
    db.ensure_initialized()
    clients = db.list_clients()

    if client_id is not None:
        active_client = db.get_client(client_id)
        if not active_client:
            raise HTTPException(status_code=404, detail="Client not found")
        scope_cid: Optional[str] = client_id
        active_id = client_id
    else:
        active_id = db.get_active_client_id()
        active_client = db.get_client(active_id) or (clients[0] if clients else None)
        scope_cid = None

    target_period = period or (active_client["financial_period"] if active_client else None)
    updates = list_regulatory_updates()
    approvals = db.list_approvals(client_id=scope_cid)
    reviews = db.list_reviews(client_id=scope_cid)
    tasks = db.list_tasks(client_id=scope_cid)
    audit_logs = db.list_audit_logs(client_id=scope_cid, limit=15)
    activity_logs = db.list_activity_logs(client_id=scope_cid, limit=15)
    reconciliations = db.list_reconciliation_runs(active_id, period=target_period)
    latest_rec = reconciliations[0] if reconciliations else None
    findings = db.list_findings(client_id=scope_cid, period=target_period if scope_cid else None)

    metric_clients = [active_client] if (scope_cid and active_client) else clients
    avg_readiness = round(sum(c["readiness_score"] for c in metric_clients) / len(metric_clients)) if metric_clients else 0
    pending_approvals = sum(1 for a in approvals if a["status"] == "Pending CA Approval")
    pending_reviews = sum(1 for r in reviews if r["status"] in ("PENDING_REVIEW", "MORE_EVIDENCE_REQUESTED", "RETURNED_FOR_CORRECTION"))
    pending_documents = sum(len(c["pending_docs"]) for c in metric_clients)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    open_tasks_list = [t for t in tasks if (t["status"] or "").upper() != "COMPLETED"]
    overdue_tasks = [t for t in open_tasks_list if t["due_date"] < today]
    upcoming_tasks = [t for t in open_tasks_list if t["due_date"] >= today]
    open_discrepancies = latest_rec["exception_count"] if latest_rec else sum(1 for f in findings if f["review_status"] == "OPEN")

    priority_actions: List[Dict[str, Any]] = []
    for t in sorted(open_tasks_list, key=lambda x: (x["priority"] not in ("Critical", "CRITICAL", "High", "HIGH"), x["due_date"]))[:5]:
        priority_actions.append({"kind": "task", "id": t["id"], "title": t["title"], "priority": t["priority"], "due_date": t["due_date"], "client_id": t["client_id"]})

    return {
        "active_client": active_client,
        "clients": clients,
        "regulatory_updates": updates,
        "approvals": approvals,
        "reviews": reviews,
        "tasks": tasks,
        "audit_logs": audit_logs,
        "recent_activity": activity_logs,
        "priority_actions": priority_actions,
        "latest_reconciliation": latest_rec,
        "workflow_steps": [
            {"step": 1, "title": "Select Client", "status": "completed"},
            {"step": 2, "title": "Upload Documents", "status": "completed"},
            {"step": 3, "title": "Extract & Verify", "status": "completed"},
            {"step": 4, "title": "AI-Powered Investigation", "status": "active"},
            {"step": 5, "title": "Workflow Automation", "status": "pending"},
            {"step": 6, "title": "Review & Reporting", "status": "pending"},
        ],
        "metrics": {
            "total_clients": len(clients),
            "avg_readiness": avg_readiness,
            "pending_documents": pending_documents,
            "open_discrepancies": open_discrepancies,
            "pending_approvals": pending_approvals,
            "pending_ca_reviews": pending_approvals + pending_reviews,
            "active_updates": len(updates),
            "open_tasks": len(open_tasks_list),
            "upcoming_tasks": len(upcoming_tasks),
            "overdue_tasks": len(overdue_tasks),
            "latest_books_total": latest_rec["books_total"] if latest_rec else 0.0,
            "latest_gstr2b_total": latest_rec["gstr2b_total"] if latest_rec else 0.0,
            "latest_variance": latest_rec["variance"] if latest_rec else 0.0,
            "latest_exceptions": latest_rec["exception_count"] if latest_rec else 0,
        },
    }


@app.get("/bench")
@app.post("/bench/run")
@app.get("/api/bench")
@app.post("/api/bench/run")
def get_benchmark():
    db.ensure_initialized()
    res = run_benchmark()
    db.add_audit_log(
        "global",
        "CA360-BENCH",
        f"Executed {res['metrics']['test_size']} ground-truth checks ({res['metrics']['exception_recall_pct']}% pass)",
        "PASSED (Verified)",
        f"Median check time: {res['metrics']['median_report_time_s']}s",
    )
    return res
