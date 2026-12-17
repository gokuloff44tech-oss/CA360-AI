# Project memory

## Product intent & audience

- CA360 AI: a professional practice-management / compliance demo workspace for Indian Chartered Accountants (GST reconciliation, audit verification, AI assistant, regulatory intelligence, compliance calendar, task workflow, human-in-the-loop review).
- React + TypeScript + Vite + Tailwind; Zustand store persisted to localStorage key `ca360-ai-demo-v1`; PapaParse for CSV, Recharts (donut), Framer Motion, React Router, Lucide icons.
- Demo-mode-first: service layer respects `VITE_API_BASE_URL` / `VITE_DEMO_MODE` (demo default). All data is synthetic/fictional; AI responses must be deterministic, rule-based, and clearly labelled as demo responses — never simulate a live AI model or fabricate statutory/legal facts, citations, deadlines, or tax rates.
- Core honesty constraints: verification checks are not a statutory/certified audit; regulatory page shows empty state until a verified backend exists; voice uses real browser SpeechRecognition/SpeechSynthesis (en-IN, Tamil ta-IN where supported) or an honest text fallback — never fake functionality.
- Sample dataset: "Kovai Precision" case with 3 invoices → 1 matched, INV-002 mismatch (₹500 taxable-value difference), INV-003 missing from GSTR-2B (₹5,000); totals ₹23,000 vs ₹17,500, difference ₹5,500, 2 exceptions. Computed in integer paise via real local logic — never random results.

## Brand personality & voice

- Professional, precise, trustworthy CA-practice tone. Honest about limitations (e.g., OCR shown as "Processing Unavailable"; no tax-loss language). Fixed fallback string used for unanswerable AI questions.

## Visual design & UX direction

- Navy `#0B1739` sidebar, blue/teal palette, `#F6F8FC` canvas; Plus Jakarta Sans; tabular numerals; light/dark mode; original circular 360° checkmark logo.
- Collapsible sidebar (12 items + Settings/Help/profile), topbar with breadcrumbs, Ctrl+K global search (clients/invoices/documents/tasks/findings), client + financial-year selectors, notifications, theme toggle, demo indicator, floating "Ask CA360", mobile bottom nav (Home/Clients/Assistant/Documents/More).
- Reconciliation: summary cards + comparison table (Invoice, Supplier, Books Value, GSTR-2B Value, Difference, Status, Action); green/amber/red status badges; right-side evidence drawer (invoice no., client, tax period, source files/rows, values, difference, reason, recommended action, reviewer notes) with Request Evidence / Create Follow-up Task / Send for CA Review / Mark as Investigating; staged processing states (Validating → Matching → Checking differences → Preparing findings); CSV templates + validation errors + graceful empty datasets.
- Patterns to keep: task Kanban (To Do / In Progress / Awaiting Client / CA Review / Completed) + table view; findings auto-create tasks with duplicate prevention; calendar synced with tasks, internal vs statutory deadlines clearly distinguished; review queue actions Approve (comment enforced) / Reject / Request More Evidence / Return for Correction.

## Decisions, constraints & rationale

- All reconciliation/audit calculations run locally in the frontend; AI assistant answers deterministically from selected client's actual local data; the exact prescribed response for "Which invoices require my attention?" (INV-002 ₹500 difference, INV-003 missing, 3 recommended actions) with clickable evidence links; if no reconciliation run yet, prompt user to run it; never return sample findings for unrelated clients.
- AI response structure designed for future backend integration: Answer, Evidence, Source, Applicable FY, Effective date, Verification status, Recommended action.
- SHA-256 duplicate detection in Document Hub; drag-and-drop CSV upload with type/size validation and preview.
- Spec received truncated at §16 ("Return for Correctio"); §17+ (if any) not yet provided.

## Open questions & assumptions

- Confirm whether spec sections beyond §16 exist and need implementation.
- Backend/evidence source for regulatory intelligence is assumed unavailable in demo; interface prepared for future integration.
- Voice features depend on browser support; no backend STT/TTS assumed.