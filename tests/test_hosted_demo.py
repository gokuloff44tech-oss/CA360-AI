"""Run in a fresh interpreter so hosted configuration stays isolated."""
import subprocess
import sys

def test_team_api(tmp_path):
    subprocess.run([sys.executable, "-c", """
import os, secrets, sys
os.environ.update(CA360_DATA_DIR=sys.argv[1], CA360_TEAM_PASSWORD="", ALLOW_SYNTHETIC_CLOUD="no")
from api.index import app
from fastapi.testclient import TestClient
with TestClient(app) as c:
    assert c.get('/api/health').status_code == 503
    key = secrets.token_hex(20)
    os.environ['CA360_TEAM_PASSWORD'] = key
    assert c.get('/api/health').status_code == 401
    c.auth = ('team', key)
    assert c.get('/api/health').json()['status'] == 'ok'
    assert c.post('/api/assistant/configure', json={}).status_code == 403
    assert c.post('/api/demo/reset',headers={'Sec-Fetch-Site':'cross-site'}).status_code == 403
    assert c.get('/api/dashboard').status_code == 200
    run=c.post('/api/reconciliation/run',data={'client_id':'c1','period':'2026-11','use_demo_data':True}).json()
    ref=run['queued_approval']['id']
    assert c.post('/api/approvals/'+ref,json={'decision':'request_evidence','reviewer_comment':'Missing receipt'}).status_code==200
    pdf=c.post('/api/reports/generate',json={'client_id':'c1','period':'2026-11','report_type':'GST_RECONCILIATION','format':'PDF'}).json()
    assert c.get(pdf['download_url']).content.startswith(b'%PDF')
    for _ in range(12):
        assert c.post('/api/assistant/chat',json={}).status_code == 422
    assert c.post('/api/assistant/chat',json={}).status_code == 429
""",str(tmp_path)],check=True)
