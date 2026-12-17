# CA360 AI — One Workspace. Smarter CA Practice.

> HackNorth 2026 | AI-Assisted Chartered Accountancy Workspace

CA360 AI combines a React + TypeScript + Vite frontend (`src/`) with a Python 3.12 + FastAPI + SQLAlchemy 2.x + SQLite backend (`app/`) for Indian CA practices: client management, document validation, exact paise/Decimal GST reconciliation, 4-layer duplicate detection, human-in-the-loop review workflows, deterministic fallback AI assistance, and JSON/CSV/PDF working paper reports.

> **Safety & Compliance Notice**: CA360 AI uses synthetic demonstration data only. It assists Chartered Accountants with workflow prioritization and never replaces professional judgment, statutory certification, or legal review.

---

## Quick Start (Windows)

### 1. Automated Setup & Startup
```powershell
.\setup.ps1
.\start-backend.ps1
```
- Backend API: `http://127.0.0.1:8000`
- Swagger Documentation: `http://127.0.0.1:8000/docs`
- Optional Local Streamlit Test Dashboard: `.\.venv\Scripts\python.exe -m streamlit run app\frontend\dashboard.py`

### 2. Manual Setup (Python 3.12+)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Run Frontend Locally
```powershell
npm install
npm run dev
```
Frontend runs at `http://localhost:5173`.

---

## Database & Migrations (SQLAlchemy 2.x + Alembic)
- Default local database: SQLite (`DATABASE_URL=sqlite:///./ca360.db`), PostgreSQL-compatible via `SQLALCHEMY`.
- Schema covers 12 core tables (`clients`, `documents`, `invoices`, `reconciliation_runs`, `findings`, `document_requirements`, `tasks`, `reviews`, `review_decisions`, `activity_logs`, `regulatory_sources`, `report_records`) plus compatibility tables.
- Initialize / migrate database:
  ```powershell
  .\.venv\Scripts\python.exe -m alembic upgrade head
  ```

---

## Datasets & Verification
- **Quick Demo** (`sample_data/quick_demo/`): `C001` Kovai Precision Components Pvt Ltd (`2026-11`), Books `INR 23,000.00` vs GSTR-2B `INR 17,500.00` -> `1` match, `1` mismatch (`INV-002` `500.00`), `1` missing (`INV-003`), `2` exceptions.
- **Advanced Demo** (`sample_data/advanced_demo/`): Deterministic 105-row Purchase Register (100 unique invoices + 5 identical duplicates) vs 92-row GSTR-2B (`86` matched, `6` mismatches, `8` missing = `14` unique reconciliation exceptions + `5` duplicate rows). Regenerate anytime via `python scripts/generate_advanced_demo.py`.
- **Tests & Linting**:
  ```powershell
  .\.venv\Scripts\ruff.exe check app tests
  .\.venv\Scripts\python.exe -m pytest -v
  ```

---

## AI Service & Frontend Integration
- **AI Gateway**: Configured via `AI_SERVICE_URL` (`http://127.0.0.1:8001`). Core financial calculations and reconciliation operate 100% independently of AI availability; when the AI service is offline, endpoints return a deterministic evidence summary (`mode: "deterministic_fallback"`) and never simulate live model inference.
- **Frontend Config**: Set `VITE_API_BASE_URL=http://127.0.0.1:8000` and `VITE_DEMO_MODE=false` when wiring frontend store calls. See [API_CONTRACT.md](API_CONTRACT.md) for full request/response schemas.
