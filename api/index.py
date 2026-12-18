"""Single-origin synthetic team demo. No durable or private client storage."""
import os
import secrets
import sys
import time
from collections import deque
from pathlib import Path
from threading import Lock

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "ai-service"))
work = Path(os.getenv("CA360_DATA_DIR", "/tmp/ca360-demo"))
work.mkdir(exist_ok=True, parents=True)
os.environ.update(DATABASE_URL=f"sqlite:///{work / 'workspace.db'}", DEMO_MODE="true",
                  GEMINI_API_KEY="", ELEVENLABS_API_KEY="", AI_SERVICE_URL="")

import reviewer
from app.ai import llm
from app.backend.main import app
from app.routes import clients_docs
from app.services import reporting

clients_docs.UPLOADS_DIR = work / "uploads"
reporting.REPORTS_DIR = work / "reports"
if reviewer.enabled():
    llm.demo_reviewer = reviewer

calls = deque()
lock = Lock()


@app.middleware("http")
async def guard(request: Request, call_next):
    import base64
    path = request.url.path.rstrip("/")
    password = os.getenv("CA360_TEAM_PASSWORD", "")
    private = {"Cache-Control": "private, no-store"}
    if len(password) < 20:
        return JSONResponse({"detail": "Team demo is disabled"}, 503, headers=private)
    auth = request.headers.get("authorization", "")
    expected = b"Basic " + base64.b64encode(("team:" + password).encode())
    if not secrets.compare_digest(auth.encode(), expected):
        return JSONResponse({"detail": "Team login required"}, 401, headers={
            **private, "WWW-Authenticate": 'Basic realm="CA360 synthetic demo"'})
    if request.method != "GET" and request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        return JSONResponse({"detail": "Cross-site write denied"}, 403, headers=private)
    if path == "/api/team":
        return RedirectResponse("/app?sample=0", headers=private)
    if path.startswith("/api/assistant/") and path not in {
            "/api/assistant/chat", "/api/assistant/followup", "/api/assistant/summarize"}:
        return JSONResponse({"detail": "Disabled on this demo"}, 403, headers=private)
    if path.startswith("/api/assistant/"):
        with lock:
            now = time.monotonic()
            while calls and calls[0] <= now - 60:
                calls.popleft()
            if len(calls) >= 12:
                return JSONResponse({"detail": "Wait one minute before retrying"}, 429, headers=private)
            calls.append(now)
    response = await call_next(request)
    response.headers.update(private)
    return response
