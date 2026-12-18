# CA360 | Five-minute walkthrough

Use synthetic data only. Keep the working laptop demo available. The ZIP includes prebuilt assets. The GitHub source branch also requires Node.js and npm to build them on the first run.

## Launch
Extract to a fresh folder. Stop the old CA360 terminal with Ctrl+C if it occupies ports 5174 or 8010. Double-click START-CA360.cmd or run py -3.12 run_local.py in PowerShell. Initial setup requires internet. Keep the terminal open. Open http://ca360.localhost:5174 in Brave or Chrome. If the name fails use http://127.0.0.1:5174 on the same laptop. Stay on one address throughout the pitch because browser storage is origin-specific.

## Presentation
- 0:00–0:30  A CA team receives a purchase register and GSTR-2B. How do they find differences and show the reviewer exactly what needs attention?
- 0:30–1:00  Open the interactive GST demo. Select Sri Murugan Textiles, FY 2026–27, November. Show the two synthetic files.
- 1:00–2:10  Load Sample Data and Run Reconciliation. INV-001 matches. INV-002 differs by INR 500. INV-003 has INR 5,000 in purchases and is absent from the supplied GSTR-2B. The taxable value gap is INR 5,500. Do not present this as tax loss.
- 2:10–3:00  In CA360 Assistant ask “Which invoices require my attention?” Show the evidence links. Describe the actual response mode on screen.
- 3:00–4:00  Open Review Queue. Show the evidence, suggested action and editable follow-up. The CA makes the decision. No message is sent.
- 4:00–4:40  Show Reports and Activity Log. Close with “We connect a discrepancy to its evidence, reviewer and working paper in one workspace.”
- 4:40–5:00  Buffer for loading and questions.

## Adaption Labs demo
In the extracted folder, open PowerShell and run

    py -3.12 .\run_local.py --adaption

First launch installs the SDK. Use a fresh key only at the hidden prompt. The app lists account models and tests up to two using fictional findings. Look for "Adaption live check passed". If setup fails, use py -3.12 .\run_local.py for local rules.

Run the November reconciliation before asking questions. Try "Which invoices require my attention?", "Explain INV-002", and "Draft a client follow-up". The invoice review, summary API and draft API use Adaption to select an intent and permitted actions. Python calculates amounts and formats the response. Check for AI Gateway and a matching Adaption validation log for each live answer. Local fallback, speech playback and reconciliation calculations do not demonstrate model inference.

Use only synthetic questions. Invoice questions, status codes and allowed actions may go to Adaption. Requests can consume credits. No credentials belong in chat, Git or screenshots. Nothing is sent to clients. Use Ctrl+C to end the session.

## Limitations
Local synthetic prototype. No production authentication or statutory filing. Advanced demo totals include duplicate source rows. Treat them as raw uploads. Monthly evidence and FY engagement checklists have different denominators.
