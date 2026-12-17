# CA360 AI • review build

Based on rijoaruljoshwin-ai/CA360-AI, main c3464d77aa35f52707a1b91f14cfdc13f26103e8.
Use synthetic examples only. This is a separate snapshot. Keep teammates' newer work in Git.
Voice settings are unchanged. A public deployment and real client use need authentication, authorization, storage and data-retention review.

## Run on Windows

Extract the full source into a new folder. Open PowerShell inside the folder with package.json.
Use Python 3.12 and Node 22.12+ with npm. Use two terminal windows and leave them open.

Window 1

    .\setup.ps1
    .\start-backend.ps1

Check http://127.0.0.1:8000/docs before continuing. If scripts are disabled, on a fresh copy use

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env
    .\.venv\Scripts\python.exe -m alembic upgrade head
    .\.venv\Scripts\python.exe -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000

Window 2

    npm ci
    npm run dev

Open http://localhost:5173 in a fresh browser profile. Check for Backend connected on the GST page.
If you need an offline fallback, stop Vite and run these in window 2

    $env:VITE_DEMO_MODE="true"
    npm run dev

Use a separate browser profile for offline mode. The repo uses different synthetic clients for c1 in backend mode (Sri Murugan Textiles) and local demo mode (Kovai Precision). Never combine their records. The backend uses a local SQLite database. Do not commit it.

## Rehearse

Open interactive GST demo → GST Reconciliation → November, FY 2026–27 → Load Sample Data → Run Reconciliation.
Confirm ₹23,000 and ₹17,500 with two exceptions. Check INV-002 and INV-003.
Ask CA360 Assistant "Which invoices require my attention?" Check the source under the response.
Switch to January and ask again. A fresh database should prompt for a new run.
Change back to November and check Back. Historical messages stay in their original client and month.
Test correcting the CSV files by uploading both again. Make INV-002 equal 8000, then include INV-003 at 5000. Expect 2 → 1 → 0.
The difference is in taxable values. A professional must review the evidence.
The UI withholds unverified regulatory summaries. The backend still has sample regulatory routes, unsuitable for live legal research.

## Optional Adaption service

Read ai-service/README.txt. Leave cloud off for the first rehearsal. No model training or balance verification has occurred.
The service supports GST evidence review in English. Other languages have not been evaluated.

## Verification

46 backend tests and 8 separate reviewer tests passed in the build environment. Run separately with
    .\.venv\Scripts\python.exe -m pytest tests -q
and the reviewer instructions. npm run typecheck and npm run build passed with a bundle size warning.
Before the latest Welcome page was included, local Chromium checked API reconciliation, desktop and mobile-width Back and January/November chat.
Windows setup, pinned dependency installation on Windows, cloud responses, public hosting and the complete approval/export path remain unverified.
Old year-only chat and reconciliation cache entries are excluded from the new month-specific views.

The latest welcome page has a demo email form and a direct GST button. Use the direct button. The form provides no authentication.
Use an isolated PowerShell window in the extracted folder. If setup cannot run, use the manual commands above. If python or npm is missing, install Python 3.12 and Node.js 22 LTS and reopen PowerShell. If a port is occupied, stop your previous copy with Ctrl+C in its terminal. If the API fails, open http://127.0.0.1:8000/docs and check the server terminal before retrying. In API mode a failed connection blocks the workspace.
For the optional local AI reviewer, open ai-service in a third PowerShell window and follow README.txt. With cloud access disabled, the reviewer returns 503 and the backend labels the deterministic response. Live model generation has not been verified.
Gemini supplied only a test file for a different module layout. It failed to import app.config.settings. Those 13 tests are excluded from the pass counts.
