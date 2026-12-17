"""Professional report generation service (JSON, CSV, PDF) with Indian formatting."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Optional

from app.database import db

BASE_DIR = Path(__file__).resolve().parents[2]
REPORTS_DIR = BASE_DIR / "generated_reports"
REPORT_FOOTER = "AI-assisted working paper. Subject to professional verification."


def format_indian_currency(value: Any) -> str:
    """Format numeric/string rupees using Indian grouping without assuming missing values."""
    if value is None or value == "":
        return "N/A"
    dec = Decimal(str(value)).quantize(Decimal("0.01"))
    sign = "-" if dec < 0 else ""
    abs_dec = abs(dec)
    whole, frac = f"{abs_dec:.2f}".split(".")
    if len(whole) <= 3:
        grouped = whole
    else:
        last3 = whole[-3:]
        rest = whole[:-3]
        parts = []
        while len(rest) > 2:
            parts.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            parts.append(rest)
        grouped = ",".join(reversed(parts)) + "," + last3
    return f"{sign}INR {grouped}.{frac}"


def build_report_payload(client_id: str, report_type: str, period: Optional[str] = None) -> Dict[str, Any]:
    client = db.get_client(client_id)
    if not client:
        raise ValueError("Client not found")
    target_period = period or client["financial_period"]
    docs = db.list_documents(client_id=client_id, period=target_period)
    recs = db.list_reconciliation_runs(client_id=client_id, period=target_period)
    latest_rec = recs[0] if recs else None
    findings = db.list_findings(client_id=client_id, period=target_period)
    missing_summary = db.get_missing_documents_summary(client_id, period=target_period)
    tasks = db.list_tasks(client_id=client_id)
    reviews = db.list_reviews(client_id=client_id)
    approvals = db.list_approvals(client_id=client_id)

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    source_docs = [{"document_id": d["id"], "filename": d["filename"], "status": d["status"]} for d in docs]

    summary_section: Dict[str, Any] = {
        "client_id": client_id,
        "client_name": client["name"],
        "period": target_period,
        "generated_at": generated_at,
        "source_documents": source_docs,
    }

    rtype = (report_type or "GST_RECONCILIATION").upper()
    if rtype == "GST_RECONCILIATION":
        summary_section["reconciliation"] = latest_rec
        summary_section["books_total_formatted"] = format_indian_currency(latest_rec["books_total"]) if latest_rec else "INR 0.00"
        summary_section["gstr2b_total_formatted"] = format_indian_currency(latest_rec["gstr2b_total"]) if latest_rec else "INR 0.00"
        summary_section["variance_formatted"] = format_indian_currency(latest_rec["variance"]) if latest_rec else "INR 0.00"
        summary_section["rows"] = latest_rec["rows"] if latest_rec else []
    elif rtype == "MISSING_DOCUMENTS":
        summary_section["missing_documents"] = missing_summary.get("missing_documents", [])
        summary_section["checklist"] = missing_summary
    elif rtype == "VERIFICATION_FINDINGS":
        summary_section["findings"] = findings
        summary_section["finding_count"] = len(findings)
    elif rtype == "CLIENT_READINESS":
        summary_section["readiness_score"] = client["readiness_score"]
        summary_section["status"] = client["status"]
        summary_section["missing_documents"] = missing_summary.get("missing_documents", [])
        summary_section["latest_reconciliation"] = latest_rec
    elif rtype == "PENDING_TASKS":
        open_tasks = [t for t in tasks if (t["status"] or "").upper() != "COMPLETED"]
        summary_section["tasks"] = open_tasks
        summary_section["open_count"] = len(open_tasks)
    elif rtype == "REVIEW_SUMMARY":
        summary_section["reviews"] = reviews
        summary_section["legacy_approvals"] = approvals
    else:
        raise ValueError(f"Unsupported report_type '{report_type}'")

    return {
        "branding": "CA360 AI — One Workspace. Smarter CA Practice.",
        "report_type": rtype,
        "client": client,
        "period": target_period,
        "generated_at": generated_at,
        "source_documents": source_docs,
        "reviews": reviews,
        "data": summary_section,
        "footer": REPORT_FOOTER,
    }


def render_report_csv(payload: Dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["CA360 AI Report", payload["report_type"], payload["client"]["name"], payload["period"], payload["generated_at"]])
    writer.writerow([])

    data = payload["data"]
    rtype = payload["report_type"]
    if rtype == "GST_RECONCILIATION":
        writer.writerow(["Invoice ID", "Supplier", "Books (INR)", "GSTR-2B (INR)", "Difference (INR)", "Status", "Severity"])
        for row in data.get("rows", []):
            writer.writerow(
                [
                    row.get("invoice_no"),
                    row.get("supplier"),
                    format_indian_currency(row.get("books")),
                    format_indian_currency(row.get("gstr_2b")),
                    format_indian_currency(row.get("difference")),
                    row.get("status"),
                    row.get("severity"),
                ]
            )
    elif rtype == "MISSING_DOCUMENTS":
        writer.writerow(["Missing Document"])
        for doc in data.get("missing_documents", []):
            writer.writerow([doc])
    elif rtype == "VERIFICATION_FINDINGS":
        writer.writerow(["Finding ID", "Category", "Severity", "Invoice ID", "Explanation", "Original Value", "Compared Value", "Review Status"])
        for f in data.get("findings", []):
            writer.writerow([f["finding_id"], f["category"], f["severity"], f["invoice_id"], f["explanation"], f["original_value"], f["compared_value"], f["review_status"]])
    elif rtype == "PENDING_TASKS":
        writer.writerow(["Task ID", "Title", "Priority", "Status", "Assignee", "Due Date"])
        for t in data.get("tasks", []):
            writer.writerow([t["id"], t["title"], t["priority"], t["status"], t["assignee"], t["due_date"]])
    elif rtype == "REVIEW_SUMMARY":
        writer.writerow(["Review ID", "Category", "Status", "Reviewer Comment", "Proposed Action", "Updated At"])
        for rev in data.get("reviews", []):
            writer.writerow([rev["id"], rev["category"], rev["status"], rev["reviewer_comment"], rev["proposed_action"], rev["updated_at"]])
    else:
        writer.writerow(["Readiness Score", "Status", "Missing Documents Count"])
        writer.writerow([data.get("readiness_score"), data.get("status"), len(data.get("missing_documents", []))])

    writer.writerow([])
    writer.writerow([REPORT_FOOTER])
    return buf.getvalue().encode("utf-8")


def render_report_pdf(payload: Dict[str, Any]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    client = payload["client"]
    data = payload["data"]
    y = 805

    def draw_line(text: str, font: str = "Helvetica", size: int = 10, step: int = 14) -> None:
        nonlocal y
        if y < 70:
            pdf.setFont("Helvetica-Oblique", 8)
            pdf.drawString(48, 36, REPORT_FOOTER)
            pdf.showPage()
            y = 805
        pdf.setFont(font, size)
        pdf.drawString(48, y, text[:105])
        y -= step

    draw_line(f"CA360 AI Working Paper - {payload['report_type']}", "Helvetica-Bold", 13, 18)
    draw_line(f"Client: {client['name']} ({client['id']}) | Period: {payload['period']} | Generated: {payload['generated_at']}")
    draw_line(f"Source Documents: {len(payload['source_documents'])} | Readiness: {client['readiness_score']}% ({client['status']})", step=20)

    rtype = payload["report_type"]
    if rtype == "GST_RECONCILIATION":
        rec = data.get("reconciliation")
        if rec:
            draw_line(
                f"Totals: Books {data['books_total_formatted']} | GSTR-2B {data['gstr2b_total_formatted']} | Gap {data['variance_formatted']}",
                "Helvetica-Bold",
                10,
                16,
            )
            for row in data.get("rows", [])[:35]:
                draw_line(
                    f"- {row['invoice_no']} | {row['supplier']} | Books: {format_indian_currency(row.get('books'))} | 2B: {format_indian_currency(row.get('gstr_2b'))} | {row['status']}"
                )
        else:
            draw_line("No reconciliation run recorded for this period.")
    elif rtype == "MISSING_DOCUMENTS":
        missing = data.get("missing_documents", [])
        draw_line(f"Missing Documents ({len(missing)}):", "Helvetica-Bold", 10, 16)
        for item in missing:
            draw_line(f"- {item}")
    elif rtype == "VERIFICATION_FINDINGS":
        for f in data.get("findings", [])[:35]:
            draw_line(f"- [{f['severity']}] {f['category']} ({f['invoice_id']}): {f['explanation']}")
    elif rtype == "PENDING_TASKS":
        for t in data.get("tasks", [])[:30]:
            draw_line(f"- [{t['priority']}] {t['title']} ({t['status']}) - Due {t['due_date']}")
    elif rtype == "REVIEW_SUMMARY":
        for rev in data.get("reviews", [])[:25]:
            draw_line(f"- {rev['id']} [{rev['status']}]: {rev['proposed_action']} | Comment: {rev['reviewer_comment'] or 'None'}")
    else:
        draw_line(f"Readiness Score: {data.get('readiness_score')}% | Status: {data.get('status')}")
        for item in data.get("missing_documents", []):
            draw_line(f"- Missing: {item}")

    if payload.get("reviews"):
        y -= 8
        draw_line("Reviewer Comments & Status:", "Helvetica-Bold", 10, 14)
        for rev in payload["reviews"][:5]:
            draw_line(f"- {rev['id']}: {rev['status']} ({rev['reviewer_comment'] or 'No comment'})")

    pdf.setFont("Helvetica-Oblique", 8)
    pdf.drawString(48, 36, REPORT_FOOTER)
    pdf.save()
    buf.seek(0)
    return buf.getvalue()


def generate_and_store_report(
    client_id: str,
    report_type: str,
    fmt: str = "JSON",
    period: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate JSON/CSV/PDF report, save safely outside public static dirs, and record metadata."""
    fmt_u = (fmt or "JSON").strip().upper()
    if fmt_u not in ("JSON", "CSV", "PDF"):
        raise ValueError("format must be JSON, CSV, or PDF")

    payload = build_report_payload(client_id, report_type=report_type, period=period)
    report_id = f"rep-{uuid.uuid4().hex[:8]}"
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    file_path: Optional[str] = None
    if fmt_u == "CSV":
        out_path = REPORTS_DIR / f"{report_id}.csv"
        out_path.write_bytes(render_report_csv(payload))
        file_path = str(out_path)
    elif fmt_u == "PDF":
        out_path = REPORTS_DIR / f"{report_id}.pdf"
        out_path.write_bytes(render_report_pdf(payload))
        file_path = str(out_path)

    rec = db.save_report_record(
        {
            "id": report_id,
            "client_id": client_id,
            "report_type": payload["report_type"],
            "period": payload["period"],
            "format": fmt_u,
            "file_path": file_path,
            "payload": payload,
        }
    )
    db.add_audit_log(
        client_id,
        "Workflow & Report Agent",
        f"Generated {payload['report_type']} report ({fmt_u})",
        "PASSED (Client-Isolated)",
        f"Report ID: {report_id}",
        related_record_id=report_id,
    )
    return rec
