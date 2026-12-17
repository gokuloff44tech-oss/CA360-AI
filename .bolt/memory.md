# Project memory

## Product intent & audience

- **CA360 AI** — practice-management web app for Chartered Accountants / accounting firms; GST-reconciliation flagship plus audit, assistant, tasks, review, calendar, document hub, and regulatory workspaces.
- Demo-mode prototype: all logic runs locally on synthetic/user-uploaded CSV data; no backend. UI honestly labels synthetic data and rule-based responses.
- Target demo flow: welcome → Load GST Demo (Kovai Precision) → Run Reconciliation → exception drawer/evidence → Send for CA Review → Assistant → follow-up → task creation → approve → export report.

## Brand personality & voice

- Professional, compliance-aware, transparent about demo limits ("Demo workspace • Synthetic data", "rule-based demo response" tags); no fake statutory audit claims or fabricated citations.
- Deterministic, evidence-first; declines with a fixed insufficient-information message when data doesn't support an answer.

## Visual design & UX direction

- ChatGPT-style workspace; dashboard with count cards, donut chart, readiness bars; Kanban + table views; month-grid calendar with list view; right-side evidence drawers.
- Green/amber/red status badges with text labels; staged reconciliation states ("Validating records" → "Matching invoices" → "Checking differences" → "Preparing findings").
- Light/dark mode, Ctrl+K search, floating "Ask CA360" button, mobile bottom nav, print-to-PDF working papers. Lucide icons only; no extra UI-theme packages (per `.bolt/prompt`).

## Decisions, constraints & rationale

- Vite + React, JSX, Tailwind, hooks, lucide-react, `@/` alias (global rules in `.bolt/prompt`). Shared UI primitives + central demo state store with synthetic seed data; per-client tabs.
- Reconciliation, audit checks, CSV parsing are real local computations; CSV templates + samples downloadable; column validation with visible errors; empty datasets handled gracefully.
- Seeded reconciliation expectation (verified by QA): books ₹23,000, GSTR-2B ₹17,500, matched 1, mismatched 1 (INV-002, ₹500), missing 1 (INV-003, ₹5,000), 2 exceptions.
- Assistant: deterministic engine scoped to selected client; pre-shaped response structure (Answer, Evidence, Source, FY, Effective date, Verification status, Recommended action) for future backend.
- Voice uses real SpeechRecognition/SpeechSynthesis with permission handling, English (India) default, text fallback; no fake voice.
- Tasks sync with calendar and GST findings (duplicate-creation prevention); finding tasks appear in Kanban automatically.
- Regulatory page shows honest empty state + official source directory.
- Auth/secrets: keep credentials out of memory; no secrets committed.
- QA pass fixes (all verified): CSV parser accepts `Invoice ID` header used by samples/templates; "Load GST Demo" stores data under the key pages read; audit findings computed from dataset with corrected arithmetic (seed text fixed ₹6,000 → ₹600); review approval enforces reviewer comment; client-workspace store update moved from render into an effect. Typecheck and production build pass.

## Open questions & assumptions

- Remaining work: wire Document Hub CSV uploads into reconciliation state; code-split the single large bundle; backend/API-mode integration points; add automated test suite (none exists in repo).
- Browser-only behaviors (print, voice, drag-drop) unverified in automated environment; Tamil voice support depends on browser availability.
- Presumed future backend supplies verified regulatory data, evidence-backed answers, live AI, OCR; current shapes/empties are placeholders.
- No Kanban drag-and-drop; upload progress and processing stages are simulated (labelled as such).