"""Lightweight local Streamlit developer testing dashboard for CA360 AI Backend."""

from __future__ import annotations

import os
import requests
import streamlit as st

API_BASE = os.getenv("CA360_API_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(page_title="CA360 AI — Backend Dev Test Dashboard", layout="wide")
st.title("CA360 AI — Backend Verification & Test Dashboard")
st.caption("Local development & demonstration console connected to the FastAPI backend.")

col_status, col_demo = st.columns([2, 1])

with col_status:
    st.subheader("System & Service Status")
    try:
        status = requests.get(f"{API_BASE}/api/system/status", timeout=3).json()
        st.success(f"Backend Connected ({API_BASE}) | Env: {status.get('app_env')} | Demo Mode: {status.get('demo_mode')}")
        c1, c2, c3 = st.columns(3)
        c1.metric("Database", "Connected" if status["database"]["connected"] else "Error")
        c2.metric("Clients", status["database"]["clients_count"])
        c3.metric("AI Microservice", status["ai_service"]["status"])
    except Exception as exc:
        st.error(f"Backend unreachable at {API_BASE}: {exc}")
        st.stop()

with col_demo:
    st.subheader("Demo Datasets")
    if st.button("Load Quick Demo (C001)", use_container_width=True):
        res = requests.post(f"{API_BASE}/api/demo/load-quick", timeout=5)
        st.json(res.json())
    if st.button("Load Advanced Demo (105 rows)", use_container_width=True):
        res = requests.post(f"{API_BASE}/api/demo/load-advanced", timeout=10)
        st.json(res.json())

clients = requests.get(f"{API_BASE}/api/clients", timeout=3).json().get("clients", [])
if not clients:
    st.warning("No active clients available.")
    st.stop()

client_map = {f"{c['id']} — {c['name']}": c for c in clients}
selected_label = st.selectbox("Select Client", list(client_map.keys()))
selected = client_map[selected_label]

st.subheader(f"GST Reconciliation & Findings ({selected['id']})")
pr_file = st.file_uploader("Purchase Register CSV/XLSX", type=["csv", "xlsx"])
g2b_file = st.file_uploader("GSTR-2B CSV/XLSX", type=["csv", "xlsx"])
period = st.text_input("Period", value=selected.get("financial_period", "Nov 2026"))

if st.button("Run Reconciliation"):
    if pr_file and g2b_file:
        resp = requests.post(
            f"{API_BASE}/api/reconciliation/run",
            data={"client_id": selected["id"], "period": period},
            files={
                "purchase_register": (pr_file.name, pr_file.getvalue()),
                "gstr_2b": (g2b_file.name, g2b_file.getvalue()),
            },
            timeout=15,
        )
    else:
        resp = requests.post(
            f"{API_BASE}/api/reconciliation/run",
            data={"client_id": selected["id"], "period": period, "use_demo_data": "true"},
            timeout=15,
        )
    if resp.ok:
        rec = resp.json()["reconciliation"]
        st.metric("Books Total (INR)", rec["books_total"])
        st.metric("GSTR-2B Total (INR)", rec["gstr2b_total"])
        st.metric("Exceptions", rec["exception_count"])
        st.dataframe(rec["rows"], use_container_width=True)
    else:
        st.error(resp.text)

col_rep, col_act = st.columns(2)
with col_rep:
    st.subheader("Reports")
    if st.button("Generate GST Reconciliation JSON Report"):
        r = requests.post(
            f"{API_BASE}/api/reports/generate",
            json={"client_id": selected["id"], "report_type": "GST_RECONCILIATION", "format": "JSON", "period": period},
            timeout=10,
        )
        st.json(r.json())

with col_act:
    st.subheader("Recent Activity")
    act = requests.get(f"{API_BASE}/api/activity?client_id={selected['id']}&limit=10", timeout=5).json()
    st.dataframe(act.get("activity", []), use_container_width=True)
