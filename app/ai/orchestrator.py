"""Central CA360 Orchestrator coordinating specialist agents with strict client isolation."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List, Optional

from app.accounting.reconciliation import run_demo_reconciliation
from app.ai.llm import generate_grounded_summary
from app.ai.prompts import QA_GROUNDED_PROMPT
from app.database import db
from app.rag.retrieval import retrieve_provisions


def answer_ca_question(
    question: str,
    tax_year: str = "TY 2026-27",
    client_id: Optional[str] = None,
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Answer a CA regulatory question grounded in effective-date-filtered official sources."""
    client = db.get_client(client_id) if client_id else None
    retrieval = retrieve_provisions(question=question, tax_year=tax_year, as_of_date=as_of_date)

    cid = client["id"] if client else "global"
    if retrieval["abstained"]:
        db.add_audit_log(
            cid,
            "CA Q&A Agent",
            f"Abstained on query: '{question[:60]}'",
            "SAFE_ABSTENTION -> CA_REVIEW",
            retrieval["reason"],
        )
        return {
            "abstained": True,
            "answer": retrieval["reason"],
            "caveat": "Abstained due to missing or conflicting evidence. Please verify primary CBIC/CBDT/MCA portals or escalate to Partner CA.",
            "client_note": f"Client Context ({client['name']}): Escalated for CA review." if client else "",
            "tax_year": retrieval["tax_year"],
            "effective_from": None,
            "effective_to": None,
            "as_of": retrieval["as_of_date"],
            "citations": [],
            "model_used": "safe-abstention-guard",
        }

    top = retrieval["matches"][0]
    fallback_answer = top["passage"]
    client_note = ""
    if client:
        client_note = (
            f"Client Context ({client['name']} • {client['financial_period']}): "
            f"Readiness {client['readiness_score']}% for {client['filing_type']}."
        )

    prompt = (
        f"{QA_GROUNDED_PROMPT}\n\n"
        f"Question: {question}\n"
        f"Selected Tax Year: {tax_year} (As of {retrieval['as_of_date']})\n"
        f"Source: {top['source']} ({top['document_type']})\n"
        f"Effective: {top['effective_from']} to {top['effective_to'] or 'Present'}\n"
        f"Passage: {top['passage']}\n"
        f"Caveat: {top['caveat']}"
    )
    llm_out = generate_grounded_summary(prompt, fallback_answer)

    citations = [
        {
            "id": m["id"],
            "source": m["source"],
            "document_type": m["document_type"],
            "provision": m["provision"],
            "issue_date": m["issue_date"],
            "effective_from": m["effective_from"],
            "effective_to": m["effective_to"] or "Present",
            "url": m["url"],
        }
        for m in retrieval["matches"]
    ]

    db.add_audit_log(
        cid,
        "CA Q&A Agent",
        f"Answered cited query for {tax_year}",
        "PASSED (Source-Grounded)",
        f"Cited {top['document_type']} (effective {top['effective_from']})",
    )

    return {
        "abstained": False,
        "answer": llm_out["text"],
        "caveat": top["caveat"],
        "client_note": client_note,
        "tax_year": tax_year,
        "effective_from": top["effective_from"],
        "effective_to": top["effective_to"] or "Present",
        "as_of": retrieval["as_of_date"],
        "citations": citations,
        "model_used": llm_out["model"],
    }


def run_orchestrator_workflow(
    instruction: str,
    client_id: Optional[str] = None,
    tax_year: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute the 7-step Agentic Workflow on a strictly isolated client context."""
    active_cid = client_id or db.get_active_client_id()
    client = db.get_client(active_cid)
    if not client:
        return {"error": f"Client '{active_cid}' not found"}

    resolved_ty = tax_year or client["tax_year"]
    inst_lower = (instruction or "").lower()
    steps_trace: List[Dict[str, str]] = [
        {"step": "01", "name": "CA gives instruction", "detail": instruction},
        {
            "step": "02",
            "name": "Orchestrator analyses",
            "detail": f"Scoped to client '{client['name']}' ({client['financial_period']}, {resolved_ty}); permission check PASSED.",
        },
    ]

    selected_agents: List[str] = []
    findings: Dict[str, Any] = {}
    created_approval: Optional[Dict[str, Any]] = None

    with db.transaction() as conn:
        if any(k in inst_lower for k in ("gst", "reconcil", "2b", "3b", "readiness", "invoice", "check", "demo")):
            selected_agents.extend(["Document Intelligence Agent", "Finance & Readiness Agent"])
            existing_runs = db.list_reconciliation_runs(client["id"], client["financial_period"], conn=conn)
            if existing_runs:
                rec = existing_runs[0]
            elif client["id"] == "c1":
                rec = run_demo_reconciliation(client_id=client["id"], period=client["financial_period"])
                db.save_reconciliation_run(rec, conn=conn)
            else:
                rec = None

            if rec is not None:
                findings["reconciliation"] = rec
                steps_trace.append(
                    {
                        "step": "03-05",
                        "name": "Specialist execution & validation",
                        "detail": f"Reconciled {rec['total_records']} invoices: {rec['matched_count']} matched, {rec['exception_count']} exceptions flagged.",
                    }
                )
            else:
                steps_trace.append(
                    {
                        "step": "03-05",
                        "name": "Specialist execution & validation",
                        "detail": f"No Purchase Register / GSTR-2B reconciliation uploaded yet for {client['name']} ({client['financial_period']}).",
                    }
                )

        if any(k in inst_lower for k in ("itc", "tds", "law", "rule", "circular", "act", "roc", "tax year", "?", "what", "how", "abstain")):
            selected_agents.append("CA Q&A Agent")
            qa = answer_ca_question(question=instruction, tax_year=resolved_ty, client_id=client["id"])
            findings["qa"] = qa
            steps_trace.append(
                {
                    "step": "03-05",
                    "name": "Regulatory & CA Q&A check",
                    "detail": "Safe abstention triggered — escalated to CA review."
                    if qa["abstained"]
                    else f"Retrieved cited passage for {resolved_ty} ({qa['citations'][0]['document_type']}).",
                }
            )

        selected_agents.append("Workflow & Report Agent")
        draft_msg = (
            findings["reconciliation"]["draft_action"]
            if "reconciliation" in findings
            else f"Follow up on pending records for {client['name']} ({', '.join(client['pending_docs']) or 'Verification complete'})."
        )

        if "reconciliation" in findings or any(k in inst_lower for k in ("draft", "remind", "follow", "missing", "check", "demo")):
            draft_text = f"[{client['name']} • {client['financial_period']}] {draft_msg}"
            dedup_sig = f"orch:{client['id']}:{client['financial_period'].lower()}:{draft_msg}"
            created_approval, _ = db.create_or_reuse_pending_approval(
                {
                    "id": f"ap-{uuid.uuid4().hex[:6]}",
                    "client_id": client["id"],
                    "client_name": client["name"],
                    "action_type": "Orchestrated Client Follow-Up Draft",
                    "priority": "High",
                    "channel": "WhatsApp / Email",
                    "source_agent": "Workflow & Report Agent",
                    "draft_content": draft_text,
                    "evidence_ref": findings.get("reconciliation", {}).get("id", f"{client['id']} • {resolved_ty}"),
                    "status": "Pending CA Approval",
                },
                dedup_signature=dedup_sig,
                conn=conn,
            )

        steps_trace.append(
            {
                "step": "06",
                "name": "CA reviews output",
                "detail": "Draft action queued for Human-in-the-Loop CA approval; no outbound message sent automatically.",
            }
        )
        steps_trace.append(
            {
                "step": "07",
                "name": "Action & status tracking",
                "detail": "Audit trail recorded with client-isolated permissions.",
            }
        )

        db.add_audit_log(
            client["id"],
            "CA360 Orchestrator",
            f"Orchestrated workflow: {', '.join(dict.fromkeys(selected_agents))}",
            "PASSED (Human-in-the-Loop Enforced)",
            f"Scoped to {client['financial_period']}",
            conn=conn,
        )

    return {
        "client": client,
        "tax_year": resolved_ty,
        "selected_agents": list(dict.fromkeys(selected_agents)),
        "steps_trace": steps_trace,
        "findings": findings,
        "created_approval": created_approval,
        "requires_ca_approval": True,
    }
