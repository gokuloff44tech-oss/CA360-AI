CA360 optional synthetic GST reviewer. Run from ai-service in a separate PowerShell window. Never share credentials or real records.
Run from the extracted folder in PowerShell:
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m uvicorn reviewer:app --host 127.0.0.1 --port 8001
Do not start a second listener if Vishnu already uses 8001. Coordinate with him.
GET http://127.0.0.1:8001/health describes configuration, not live provider availability.
When disabled, review POSTs return 503 so the existing backend can fall back.
Only after checking account eligibility, model access, billing and approval to spend:
Create .env.local in this separate folder only, with
ALLOW_SYNTHETIC_CLOUD=yes
ADAPTION_API_KEY=replace_locally
ADAPTION_MODEL=gemma-4-31b-it
Restart the reviewer. Synthetic questions only. The cloud sees the entire question, status list and action options. No raw invoice files. Do not include secrets or real details in questions. Each enabled review may use credits. Remove .env.local and restart to disable.
Use Swagger at http://127.0.0.1:8001/docs to POST /chat using sample.json. The model chooses a request type and permitted actions. Python renders money and references. No custom training. Unsupported types or malformed model output cause failure. Validate model choices manually.
Backend root .env should have AI_SERVICE_URL=http://127.0.0.1:8001
Check the model identifier against the provider account before enabling. The default model is an example.
https://docs.adaptionlabs.ai/api/python/resources/responses/methods/create
Use the backend /api/assistant/chat endpoint with client_id c1, period 2026-11 after running the demo. Verify the mode and evidence IDs. A successful health check alone does not prove live model access.
