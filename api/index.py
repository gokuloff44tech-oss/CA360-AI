"""Single-origin synthetic team demo. No durable or private client storage."""
import os
import hmac
from fastapi.responses import HTMLResponse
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


COOKIE = "__Host-ca360"
TTL = 4 * 3600


def session_token(password, expiry):
    signature = hmac.digest(password.encode(), f"ca360:{expiry}".encode(), "sha256")
    return f"{expiry}.{signature.hex()}"


def login_page(error=False):
    message = "Check the team password and try again." if error else "Enter your team password to continue."
    return HTMLResponse(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Team sign in · CA360</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(circle at top,#ddeaff,#f6f8fc 65%);display:grid;place-items:center;min-height:100svh;font:16px system-ui;color:#122442}}
main{{width:min(420px,93vw);padding:clamp(22px,6vw,38px);background:white;border:1px solid #dfe7f4;border-radius:22px;box-shadow:0 18px 65px #1e488514}}
b,a{{color:#1e4fd6}}b{{font-size:22px}}h1{{letter-spacing:-1px;margin:28px 0 0;font-size:28px}}
p,footer{{color:#51617b;font-size:14px;line-height:1.55}}label{{font-weight:600;font-size:14px}}
input,button{{width:100%;padding:14px;border:1px solid #ccd6e5;border-radius:10px;font:inherit;margin:7px 0 16px}}
button{{background:#1e4fd6;color:white;font-weight:650;cursor:pointer}}footer{{border-top:1px solid #e3e9f3;padding-top:18px;margin-top:8px}}
</style><main><b>CA360</b><h1>Team sign in</h1><p role="status">{message}</p>
<form method="post" action="/api/team">
<label>Username<input readonly name="username" value="team" autocomplete="username"></label>
<label>Password<input type="password" name="password" autocomplete="current-password" required maxlength="256" placeholder="Team password"></label>
<button>Sign in to workspace →</button></form>
<footer>Temporary workspace · Sample data only<br><a href="/app/gst?sample=1">Open GST demo without signing in</a></footer></main></html>""",
        status_code=403 if error else 200, headers={"Cache-Control": "private, no-store",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})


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
    if request.method != "GET" and request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        return JSONResponse({"detail": "Cross-site write denied"}, 403, headers=private)
    if path == "/api/team":
        if request.method == "GET":
            return login_page()
        if request.method != "POST" or request.headers.get("content-type","").split(";")[0] != "application/x-www-form-urlencoded":
            return JSONResponse({"detail": "Expected login form"}, 400, headers=private)
        form = await request.form()
        if not secrets.compare_digest(str(form.get("password", "")).encode(), password.encode()):
            return login_page(True)
        response = RedirectResponse("/app?sample=0", status_code=303, headers=private)
        response.set_cookie(COOKIE, session_token(password, int(time.time()) + TTL),
                            max_age=TTL, secure=True, httponly=True, samesite="lax", path="/")
        return response
    token = request.cookies.get(COOKIE, "")
    expiry = token.partition(".")[0]
    valid = (len(expiry) == 10 and expiry.isascii() and expiry.isdigit()
             and int(expiry) > time.time()
             and secrets.compare_digest(token.encode(), session_token(password, expiry).encode()))
    if not valid and not secrets.compare_digest(auth.encode(), expected):
        return JSONResponse({"detail": "Team login required"}, 401, headers=private)
    if path.startswith("/api/assistant/") and not (
        path in {"/api/assistant/chat", "/api/assistant/followup", "/api/assistant/summarize", "/api/assistant/briefing", "/api/assistant/knowledge"}
        or path.startswith("/api/assistant/knowledge/")
    ):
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
