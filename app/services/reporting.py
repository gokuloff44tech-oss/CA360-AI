"""Professional report generation service (JSON, CSV, PDF) with Indian formatting."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timedelta, timezone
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
    # Legacy demo records use abbreviated months, newer imports use YYYY-MM.
    periods = {target_period}
    for pattern in ("%Y-%m", "%b %Y", "%B %Y"):
        try:
            month = datetime.strptime(target_period, pattern)
            periods.update(month.strftime(fmt) for fmt in ("%Y-%m", "%b %Y", "%B %Y"))
            break
        except ValueError:
            continue
    docs = [d for d in db.list_documents(client_id=client_id) if d.get("period") in periods]
    recs = db.list_reconciliation_runs(client_id=client_id, period=target_period)
    latest_rec = recs[0] if recs else None
    findings = db.list_findings(client_id=client_id, period=target_period)
    missing_summary = db.get_missing_documents_summary(client_id, period=target_period)
    tasks = db.list_tasks(client_id=client_id)
    reviews = [r for r in db.list_reviews(client_id=client_id) if r.get("period") in periods]
    # Reconciliation actions live in approval_queue, separate from reviews.
    # Only include actions whose evidence points to this client and period.
    approvals = []
    for item in db.list_approvals(client_id=client_id):
        run_id, sep, month = (item.get("evidence_ref") or "").partition(" • ")
        if not sep or month not in periods or not run_id:
            continue
        approvals.append(item)
        reviews.append({
            **item, "category": item["action_type"],
            "proposed_action": item["action_type"] + " | " + item["evidence_ref"],
            "updated_at": item.get("reviewed_at") or item["created_at"],
        })
    reviews.sort(key=lambda item: item.get("updated_at") or "", reverse=True)

    generated_at = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M:%S IST")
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
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, LongTable, Paragraph, Spacer, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36,
                            topMargin=64, bottomMargin=56, title="CA360 AI Working Paper")
    navy = colors.HexColor("#0B1739")
    story = []

    def para(value, bold=False, size=9, color=navy):
        text = escape(str(value).replace("₹", "INR ").replace("−", "-")).replace("\n", "<br/>")
        return Paragraph(text, ParagraphStyle("body", fontName="Helvetica-Bold" if bold else "Helvetica",
                                             fontSize=size, leading=size+4, textColor=color))

    def line(value, bold=False, size=10):
        story.extend([para(value, bold, size), Spacer(1, 6)])

    def page(canvas, document):
        canvas.setFillColor(navy)
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(42, 802, "CA360 AI    /    Working paper")
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(552, 802, "DEMO   /   SYNTHETIC DATA")
        canvas.drawString(42, 30, REPORT_FOOTER)
        canvas.drawRightString(552, 30, f"Page {document.page}")

    client, data = payload["client"], payload["data"]
    period = payload["period"]
    try:
        dt = datetime.strptime(period, "%Y-%m")
        fy = dt.year - int(dt.month < 4)
        period = f"{dt:%B %Y} (FY {fy}-{str(fy+1)[2:]})"
    except (ValueError, TypeError):
        pass
    line(payload["report_type"].replace("_", " "), True, 16)
    line(f"{client['name']} ({client['id']}) | {period}", True, 11)
    line(f"Generated {payload['generated_at']}")
    rec = data.get("reconciliation")
    if rec:
        line(f"Books {data['books_total_formatted']}   |   GSTR-2B {data['gstr2b_total_formatted']}   |   Gap {data['variance_formatted']}", True)
        line(f"Matched: {rec['matched_count']}   |   Exceptions: {rec['exception_count']}")
        rows = [[para(h, True, 9, colors.white) for h in ("Invoice", "Supplier", "Books", "GSTR-2B", "Difference", "Status")]]
        sources = set()
        for r in data["rows"]:
            evidence = []
            for key, label in (("books", "Books"), ("gstr2b", "2B")):
                name = r.get(key + "_file")
                if name:
                    sources.add(name)
                if r.get(key + "_rows"):
                    evidence.append(f"{label} row " + ", ".join(map(str, r[key + "_rows"])))
            cells = ["\n".join([r["invoice_no"], *evidence]), r["supplier"],
                     format_indian_currency(r.get("books")), format_indian_currency(r.get("gstr_2b")),
                     format_indian_currency(r.get("difference")), r["status"]]
            rows.append([para(v, size=8) for v in cells])
        table = LongTable(rows, colWidths=[80,85,84,84,82,95], repeatRows=1, splitInRow=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),navy),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#EFF4FB")]),
            ("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),7)]))
        story.extend([table, Spacer(1,12)])
        line("Reconciliation source files: " + (", ".join(sorted(sources)) or "Names unavailable"))
        line("Differences compare supplied taxable values only. They do not establish tax loss or credit eligibility.")
    elif payload["report_type"] == "GST_RECONCILIATION":
        line("No reconciliation recorded for this period.")
    elif payload["report_type"] == "VERIFICATION_FINDINGS":
        for f in data.get("findings", []):
            line(f"[{f['severity']}] {f['category']} ({f['invoice_id']}): {f['explanation']}")
    elif payload["report_type"] == "PENDING_TASKS":
        for t in data.get("tasks", []):
            line(f"[{t['priority']}] {t['title']} ({t['status']}) - Due {t['due_date']}")
    elif payload["report_type"] != "REVIEW_SUMMARY":
        if "readiness_score" in data:
            line(f"Workspace readiness: {data['readiness_score']}% | {data.get('status')}")
        line(f"Missing documents: {len(data.get('missing_documents', []))}", True)
        for item in data.get("missing_documents", []):
            line(item)
    line(f"Registered documents for this period: {len(payload['source_documents'])}", True)
    for item in payload["source_documents"]:
        line(f"{item['filename']} ({item['status']})")
    if payload.get("reviews"):
        line("Reviewer comments and status", True, 12)
        for rev in payload["reviews"]:
            line(f"{rev['id']} | {rev['status']} | {rev.get('updated_at', '')} UTC", True)
            line(rev.get("proposed_action", ""))
            line(rev.get("reviewer_comment") or "No comment recorded")
    doc.build(story, onFirstPage=page, onLaterPages=page)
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
