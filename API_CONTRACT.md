# CA360 AI Backend API Contract

**Base URL (Local Development)**: `http://127.0.0.1:8000`
**Swagger UI**: `http://127.0.0.1:8000/docs`
**Monetary Convention**: Financial amounts are computed internally in integer paise (`Decimal` quantized to `0.01`, `ROUND_HALF_UP`). Canonical reconciliation responses (`/api/reconcile/gst`) emit fixed 2-decimal strings (e.g. `"23000.00"`), while legacy workspace endpoints (`/api/reconciliation/run`) preserve float fields for backward compatibility.

---

## 1. System & Health

- `GET /health` / `GET /api/health`: Liveness check (`status: "ok"`, active agents, `gemini_configured`).
- `GET /api/system/status`: Reports `app_name`, `app_env`, `demo_mode`, SQLite `database` status, and external `ai_service` reachability (`127.0.0.1:8001`). Never returns environment secrets.
- `GET /api/dashboard?client_id=<optional>&period=<optional>`: Returns real DB-computed metrics (`total_clients`, `avg_readiness`, `pending_documents`, `open_discrepancies`, `pending_ca_reviews`, `upcoming_tasks`, `overdue_tasks`, `latest_reconciliation`, `recent_activity`, `priority_actions`).

---

## 2. Clients

- `GET /api/clients?q=<search>&status=<status>&include_archived=<bool>`
- `POST /api/clients` (201)
  ```json
  {
    "client_id": "C001",
    "business_name": "Kovai Precision Components Pvt Ltd",
    "business_type": "Precision engineering",
    "state": "Tamil Nadu",
    "synthetic_gst_identifier": "DEMO-29KCAA0001",
    "contact_email": "accounts@kovaiprecision.demo",
    "engagement_type": "GST + Audit",
    "assigned_staff": "Priya Raghavan",
    "financial_year": "2026-27",
    "financial_period": "2026-11"
  }
  ```
- `GET /api/clients/{id}?period=<optional>`
- `PATCH /api/clients/{id}`
- `POST /api/clients/{id}/archive`
- `POST /api/clients/{id}/restore`
- `POST /api/clients/{id}/select`

---

## 3. Documents & Uploads

- `GET /api/documents?client_id=<id>&period=<period>`
- `POST /api/documents/upload` (alias `/api/documents/check`)
  - `multipart/form-data`: `client_id`, `period` (or `expected_period`), `financial_year`, `document_category`, `file`
  - Allowed extensions: `.csv`, `.xlsx`, `.xlsm`, `.pdf`, `.txt`, `.json`, `.jpg`, `.jpeg`, `.png` (max `MAX_UPLOAD_MB`, default `10 MB`)
  - Errors: `400` empty file / unsupported extension, `404` unknown client, `413` size exceeded.
  - Status values: `PARSED`, `DUPLICATE`, `INVALID`, `NEEDS_REVIEW`, `PROCESSING_UNAVAILABLE` (`canonical_status`) alongside legacy `Verified`, `Exceptions Flagged`, `Error`.
  - PDF/Image OCR notice: Scanned/empty PDFs and image uploads return `"OCR required. Reliable text extraction is unavailable."` rather than fabricating extracted text.
- `GET /api/documents/{id}`
- `DELETE /api/documents/{id}`
- `GET /api/clients/{id}/missing-documents?period=<optional>`

---

## 4. GST Reconciliation & Verification

- `POST /api/reconcile/gst`
  ```json
  {
    "client_id": "C001",
    "period": "2026-11",
    "purchase_document_id": "doc-xxxx",
    "gstr2b_document_id": "doc-yyyy"
  }
  ```
  Response (`200`):
  ```json
  {
    "run_id": "rec-xxxxxxxx",
    "client_id": "C001",
    "period": "2026-11",
    "summary": {
      "purchase_total": "23000.00",
      "gstr2b_total": "17500.00",
      "canonical_purchase_total": "23000.00",
      "canonical_gstr2b_total": "17500.00",
      "matched": 1,
      "mismatched": 1,
      "missing_in_2b": 1,
      "missing_in_books": 0,
      "duplicate_rows": 0,
      "unique_exceptions": 2,
      "total_exceptions": 2,
      "difference": "5500.00"
    },
    "findings": [
      {"invoice_id": "INV-002", "status": "VALUE_MISMATCH", "difference": "500.00"},
      {"invoice_id": "INV-003", "status": "MISSING_IN_2B", "difference": null}
    ]
  }
  ```
- `GET /api/reconcile/{run_id}` & `GET /api/reconcile/{run_id}/findings`
- Legacy routes preserved: `GET /api/reconciliation/demo`, `POST /api/reconciliation/run`
- `POST /api/verify` (`{"client_id": "C001", "period": "2026-11"}`), `GET /api/findings`, `GET /api/findings/{id}`

---

## 5. AI Assistant & Regulatory Intelligence

- `POST /api/assistant/chat`: `{ "client_id": "C001", "period": "2026-11", "question": "Which invoices require attention?" }` -> `{ "answer", "citations", "evidence_ids", "review_required": true, "mode": "live_ai" | "deterministic_fallback" }`
- `POST /api/assistant/summarize`, `POST /api/assistant/followup`, `POST /api/knowledge/search`
- `GET /api/regulations`, `GET /api/regulatory/updates`, `POST /api/regulatory/ingest`
- Legacy routes preserved: `POST /api/qa`, `POST /api/orchestrator/run`

---

## 6. Tasks, Reviews, Reports, Activity & Demo

- `GET /api/tasks`, `POST /api/tasks` (idempotent on duplicate open tasks/findings), `GET /api/tasks/{id}`, `PATCH /api/tasks/{id}`, `DELETE /api/tasks/{id}`
- `GET /api/reviews`, `POST /api/reviews`, `POST /api/reviews/{id}/decision` (`APPROVE_DRAFT`, `REJECT` [requires `comment`], `REQUEST_MORE_EVIDENCE`, `RETURN_FOR_CORRECTION`)
- Legacy approvals preserved: `GET /api/approvals`, `POST /api/approvals/{id}`
- `GET /api/reports`, `POST /api/reports/generate` (`report_type`: `GST_RECONCILIATION | MISSING_DOCUMENTS | VERIFICATION_FINDINGS | CLIENT_READINESS | PENDING_TASKS | REVIEW_SUMMARY`; `format`: `JSON | CSV | PDF`), `GET /api/reports/{id}/download`
- Legacy reports preserved: `GET /api/reports/{client_id}`, `GET /api/reports/{client_id}/pdf`
- `GET /api/activity`, `GET /api/audit-logs`
- `POST /api/demo/load-quick`, `POST /api/demo/load-advanced`, `POST /api/demo/reset` (`{"confirm": true}`) — active only when `DEMO_MODE=true`.

---

## 7. Frontend Compatibility Mapping (`src/lib/service.ts` & `src/types.ts`)

1. **CSV Headers**: Both `Invoice ID, Supplier, Supplier GSTIN, Taxable Value` (Bolt frontend templates) and `supplier_id, invoice_id, invoice_date, taxable_value` / `invoice_no, supplier_name, taxable_value` are normalized identically by `app/documents/extractor.py`.
2. **Client IDs**: Default initial DB seeds `c1..c4` for legacy test compatibility; `/api/demo/load-quick` and `/api/demo/load-advanced` seed `C001..C005` matching the 5 synthetic businesses (`Kovai Precision Components Pvt Ltd` .. `Nilgiri Engineering Works`).
3. **Frontend Store Integration**: `src/lib/service.ts` provides `apiCall()` (`VITE_API_BASE_URL=http://127.0.0.1:8000`, `VITE_DEMO_MODE=false`), while `src/store/useStore.ts` currently runs local Zustand demo mode until its actions call these endpoints.
