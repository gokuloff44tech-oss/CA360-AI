import unittest,json,os
from unittest.mock import patch
from fastapi.testclient import TestClient
from reviewer import app,Case,render
payload=dict(client_id="C001",period="2026-11",question="What needs review?",evidence=[
 dict(finding_id="F-A",invoice_id="INV-002",status="VALUE_MISMATCH",books_value="8000.00",gstr2b_value="7500.00"),
 dict(finding_id="F-B",invoice_id="INV-003",status="MISSING_IN_2B",books_value="5000.00",gstr2b_value=None)])
case=Case(**payload)
def run(intent,route="chat"):
    return render(case,route,lambda p:json.dumps(dict(intent=intent,actions=["verify_amount","request_invoice"])))
class TestReviewer(unittest.TestCase):
    def test_gap(self): self.assertIn("500.00",run("all")["answer"])
    def test_filtered(self): self.assertEqual(run("missing")["evidence_ids"],["F-B"])
    def test_abstain(self): self.assertEqual(run("abstain")["evidence_ids"],[])
    def test_bad(self): self.assertRaises(ValueError,render,case,"chat",lambda p:'{}x')
    def test_invented(self): self.assertRaises(ValueError,render,case,"chat",lambda p:'{"intent":"all","actions":["pay","pay"]}')
    def test_disabled(self):
        with patch.dict(os.environ,{"ALLOW_SYNTHETIC_CLOUD":"no"}):
            self.assertEqual(TestClient(app).post("/chat",json=payload).status_code,503)
    def test_paths(self):
        with patch("reviewer.enabled",return_value=True),patch("reviewer.ask",return_value='{"intent":"all","actions":["verify_amount","request_invoice"]}'):
            for route,field in [("chat","answer"),("followup","draft"),("summarize","summary")]:
                self.assertIn(field,TestClient(app).post("/"+route,json=payload).json())
    def test_minimise(self):
        def inspect(p):
            for private in ["C001","8000","INV-002","F-A"]: self.assertNotIn(private,p)
            return '{"intent":"all","actions":["verify_amount","request_invoice"]}'
        render(case,"chat",inspect)
