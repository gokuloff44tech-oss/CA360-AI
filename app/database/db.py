"""SQLAlchemy 2.x + SQLite database layer with atomic transactions, foreign keys, and seeding."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_database_url
from app.database.orm import Base

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = BASE_DIR / "ca360.db"
LEGAL_SOURCES_PATH = BASE_DIR / "sample_data" / "legal_sources.json"


def get_db_path() -> Path:
    """Resolve SQLite path dynamically from DATABASE_URL or default ca360.db."""
    db_url = get_database_url()
    if db_url.startswith("sqlite:///"):
        raw = db_url.replace("sqlite:///", "", 1)
        p = Path(raw)
        return p if p.is_absolute() else (BASE_DIR / p)
    return DEFAULT_DB_PATH


def get_sqlalchemy_url() -> str:
    """Return SQLAlchemy connection URL (SQLite default, PostgreSQL-compatible)."""
    db_url = get_database_url()
    if not db_url:
        return f"sqlite:///{get_db_path().as_posix()}"
    if db_url.startswith("sqlite:///"):
        return f"sqlite:///{get_db_path().as_posix()}"
    return db_url


def get_engine() -> Engine:
    """Build SQLAlchemy Engine for the active DATABASE_URL with foreign-key enforcement."""
    url = get_sqlalchemy_url()
    connect_args = {"check_same_thread": False, "timeout": 30.0} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, future=True)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_conn, _conn_record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys = ON")
            cur.close()

    return engine


def get_session() -> Session:
    """Create a SQLAlchemy ORM Session bound to the current DATABASE_URL."""
    engine = get_engine()
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)()


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with rollback-on-error and foreign keys enabled."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Explicit atomic multi-step transaction context manager."""
    with get_conn() as conn:
        yield conn


@contextmanager
def _use_conn(conn: Optional[sqlite3.Connection] = None) -> Iterator[sqlite3.Connection]:
    if conn is not None:
        yield conn
    else:
        with get_conn() as owned:
            yield owned


def now_str() -> str:
    """Return microsecond-precision UTC timestamp string so ordering is deterministic."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def _norm_period(period: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (period or "").strip().lower())


def _document_period_aliases(period: str) -> tuple[str, ...]:
    """Accept legacy month labels and ISO month without crossing months or years."""
    normalized = _norm_period(period)
    for pattern in ("%Y-%m", "%b %Y", "%B %Y"):
        try:
            month = datetime.strptime(normalized, pattern)
        except ValueError:
            continue
        return tuple(sorted({_norm_period(month.strftime(fmt))
                             for fmt in ("%Y-%m", "%b %Y", "%B %Y")}))
    return (normalized,)


def _ensure_column(cur: sqlite3.Cursor, table: str, column: str, col_def: str) -> None:
    cols = {row["name"] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db(force_seed: bool = False) -> None:
    """Initialize SQLAlchemy schema, safe column migrations, and seed data."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    engine.dispose()

    with get_conn() as conn:
        cur = conn.cursor()
        _ensure_column(cur, "clients", "business_type", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "clients", "state", "TEXT NOT NULL DEFAULT 'Tamil Nadu'")
        _ensure_column(cur, "clients", "staff", "TEXT NOT NULL DEFAULT 'Priya Raghavan'")
        _ensure_column(cur, "clients", "financial_year", "TEXT NOT NULL DEFAULT '2026-27'")
        _ensure_column(cur, "clients", "contact_email", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "clients", "created_at", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "clients", "archived_at", "TEXT")
        _ensure_column(cur, "documents", "storage_path", "TEXT")
        _ensure_column(cur, "documents", "document_category", "TEXT NOT NULL DEFAULT 'SUPPORTING_DOCUMENT'")
        _ensure_column(cur, "documents", "financial_year", "TEXT NOT NULL DEFAULT '2026-27'")
        _ensure_column(cur, "documents", "page_count", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(cur, "documents", "extracted_text", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "documents", "parse_error", "TEXT")
        _ensure_column(cur, "reconciliation_runs", "financial_year", "TEXT NOT NULL DEFAULT '2026-27'")
        _ensure_column(cur, "reconciliation_runs", "purchase_document_id", "TEXT")
        _ensure_column(cur, "reconciliation_runs", "gstr2b_document_id", "TEXT")
        _ensure_column(cur, "reconciliation_runs", "summary_json", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(cur, "approval_queue", "dedup_key", "TEXT")
        _ensure_column(cur, "approval_queue", "reviewer_comment", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "tasks", "description", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(cur, "tasks", "related_finding_id", "TEXT")
        _ensure_column(cur, "tasks", "related_document_id", "TEXT")
        _ensure_column(cur, "tasks", "dedup_key", "TEXT")
        _ensure_column(cur, "tasks", "updated_at", "TEXT NOT NULL DEFAULT ''")

        existing = cur.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        if existing == 0 or force_seed:
            if force_seed:
                for tbl in (
                    "review_decisions",
                    "reviews",
                    "findings",
                    "invoices",
                    "document_requirements",
                    "report_records",
                    "documents",
                    "reconciliation_runs",
                    "approval_queue",
                    "tasks",
                    "audit_logs",
                    "activity_logs",
                    "app_state",
                    "regulatory_sources",
                    "clients",
                ):
                    cur.execute(f"DELETE FROM {tbl}")
            _seed_initial_data(cur)
        else:
            reg_count = cur.execute("SELECT COUNT(*) FROM regulatory_sources").fetchone()[0]
            if reg_count == 0:
                _seed_regulatory_sources_cur(cur)


def ensure_initialized() -> None:
    """Fast check ensuring schema and seed rows exist before serving requests."""
    db_path = get_db_path()
    if not db_path.exists():
        init_db()
        return
    with get_conn() as conn:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='clients'").fetchone()
        rev_row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reviews'").fetchone()
        if not row or not rev_row:
            init_db()
            return
        if conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0] == 0:
            init_db()


def _seed_regulatory_sources_cur(cur: sqlite3.Cursor) -> None:
    if not LEGAL_SOURCES_PATH.exists():
        return
    with open(LEGAL_SOURCES_PATH, "r", encoding="utf-8") as f:
        items = json.load(f)
    for item in items:
        cur.execute(
            """
            INSERT OR REPLACE INTO regulatory_sources (
                id, source, issuing_authority, document_type, title, reference_number,
                jurisdiction, tax_year, aliases_tax_year_json, publication_date, effective_date,
                effective_to, applicable_period, verification_status, document_version,
                affected_workflow, impacted_clients, provision, keywords_json, passage, caveat, url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["id"],
                item["source"],
                item["source"],
                item["document_type"],
                item["title"],
                item["document_type"],
                item.get("jurisdiction", "India"),
                item["tax_year"],
                json.dumps(item.get("aliases_tax_year", [item["tax_year"]])),
                item["issue_date"],
                item["effective_from"],
                item.get("effective_to"),
                item["tax_year"],
                "VERIFIED_OFFICIAL_SOURCE",
                "1.0",
                item.get("affected_workflow", "General Compliance"),
                item.get("impacted_clients", 1),
                item.get("provision", ""),
                json.dumps(item.get("keywords", [])),
                item["passage"],
                item.get("caveat", ""),
                item["url"],
            ),
        )


def _seed_initial_data(cur: sqlite3.Cursor) -> None:
    ts = now_str()
    clients = [
        {
            "id": "c1",
            "name": "Sri Murugan Textiles Pvt Ltd",
            "business_type": "Textile manufacturing",
            "state": "Tamil Nadu",
            "gstin": "33AABCS1429B1Z5",
            "pan": "AABCS1429B",
            "entity_type": "Private Limited",
            "engagement_type": "GST Monthly Compliance",
            "staff": "Priya Raghavan",
            "financial_period": "Nov 2026",
            "tax_year": "TY 2026-27",
            "financial_year": "2026-27",
            "readiness_score": 72,
            "next_deadline": "2026-12-20",
            "filing_type": "GSTR-3B (Nov 2026)",
            "status": "Action Needed",
            "contact_email": "accounts@srimurugantextiles.demo",
            "required_docs": [
                "Purchase Register (Nov 2026)",
                "GSTR-2B Export (Nov 2026)",
                "Missing Invoice Evidence (INV-003)",
                "HSN-wise Outward Summary",
            ],
            "pending_docs": [
                "Missing Invoice Evidence (INV-003)",
                "HSN-wise Outward Summary",
            ],
        },
        {
            "id": "c2",
            "name": "Kaveri Precision Components",
            "business_type": "Precision engineering",
            "state": "Tamil Nadu",
            "gstin": "33AAACR5055K1Z2",
            "pan": "AAACR5055K",
            "entity_type": "Partnership Firm",
            "engagement_type": "GST & TDS Retainer",
            "staff": "Arun Mehta",
            "financial_period": "Nov 2026",
            "tax_year": "TY 2026-27",
            "financial_year": "2026-27",
            "readiness_score": 96,
            "next_deadline": "2026-12-20",
            "filing_type": "GSTR-3B (Nov 2026)",
            "status": "Ready for CA Review",
            "contact_email": "accounts@kaveriprecision.demo",
            "required_docs": [
                "Purchase Register (Nov 2026)",
                "GSTR-2B Export (Nov 2026)",
                "Sales Register (Nov 2026)",
            ],
            "pending_docs": [],
        },
        {
            "id": "c3",
            "name": "Apex MedTech Solutions LLP",
            "business_type": "Medical devices",
            "state": "Karnataka",
            "gstin": "29AADFA8812M1Z9",
            "pan": "AADFA8812M",
            "entity_type": "LLP",
            "engagement_type": "Income Tax & Audit",
            "staff": "Divya Krishnan",
            "financial_period": "FY 2025-26",
            "tax_year": "FY 2025-26",
            "financial_year": "2025-26",
            "readiness_score": 58,
            "next_deadline": "2026-12-31",
            "filing_type": "Belated ITR / Audit",
            "status": "Critical Delay",
            "contact_email": "finance@apexmedtech.demo",
            "required_docs": [
                "Q3 Bank Statement (HDFC)",
                "Form 26AS & AIS Reconciliation",
                "TDS Challan 281",
            ],
            "pending_docs": [
                "Q3 Bank Statement (HDFC)",
                "Form 26AS & AIS Reconciliation",
                "TDS Challan 281",
            ],
        },
        {
            "id": "c4",
            "name": "GreenLeaf Agro Exports",
            "business_type": "Agricultural exports",
            "state": "Tamil Nadu",
            "gstin": "33AABCG9921L1Z1",
            "pan": "AABCG9921L",
            "entity_type": "Proprietorship",
            "engagement_type": "TDS & Export GST",
            "staff": "Rahul Iyer",
            "financial_period": "Dec 2026",
            "tax_year": "TY 2026-27",
            "financial_year": "2026-27",
            "readiness_score": 81,
            "next_deadline": "2027-01-07",
            "filing_type": "TDS Payment (Dec 2026)",
            "status": "In Progress",
            "contact_email": "ops@greenleafagro.demo",
            "required_docs": [
                "Contractor Invoices (Sec 194C / Equivalent)",
                "Shipping Bills & LUT Copy",
            ],
            "pending_docs": ["Contractor Invoices (Sec 194C / Equivalent)"],
        },
    ]

    for c in clients:
        cur.execute(
            """
            INSERT INTO clients (
                id, name, business_type, state, gstin, pan, entity_type, engagement_type,
                staff, financial_period, tax_year, financial_year, readiness_score,
                next_deadline, filing_type, status, contact_email,
                required_docs_json, pending_docs_json, created_at, updated_at, archived_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                c["id"],
                c["name"],
                c["business_type"],
                c["state"],
                c["gstin"],
                c["pan"],
                c["entity_type"],
                c["engagement_type"],
                c["staff"],
                c["financial_period"],
                c["tax_year"],
                c["financial_year"],
                c["readiness_score"],
                c["next_deadline"],
                c["filing_type"],
                c["status"],
                c["contact_email"],
                json.dumps(c["required_docs"]),
                json.dumps(c["pending_docs"]),
                ts,
                ts,
            ),
        )
        for req_idx, req_label in enumerate(c["required_docs"], start=1):
            req_status = "MISSING" if req_label in c["pending_docs"] else "PARSED"
            cur.execute(
                """
                INSERT INTO document_requirements (
                    id, client_id, period, category, label, required, status, matched_document_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, 1, ?, NULL, ?)
                """,
                (f"req-{c['id']}-{req_idx}", c["id"], c["financial_period"], "SUPPORTING_DOCUMENT", req_label, req_status, ts),
            )

    cur.execute("INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)", ("active_client_id", "c1"))

    seeded_docs = [
        {
            "id": "doc-c1-pr",
            "client_id": "c1",
            "filename": "purchase_register_nov2026.csv",
            "doc_type": "purchase_register",
            "document_category": "PURCHASE_REGISTER",
            "financial_year": "2026-27",
            "period": "Nov 2026",
            "file_hash": "seed-pr-nov2026",
            "file_size_bytes": 324,
            "extracted_json": json.dumps(
                {
                    "row_count": 3,
                    "total_taxable_value": 23000.0,
                    "invoices": ["INV-001", "INV-002", "INV-003"],
                    "period": "Nov 2026",
                }
            ),
            "flags_json": json.dumps(
                [{"severity": "success", "code": "READY", "message": "3 invoice records extracted cleanly for Nov 2026."}]
            ),
            "status": "Verified",
            "uploaded_at": ts,
        },
        {
            "id": "doc-c1-2b",
            "client_id": "c1",
            "filename": "gstr2b_export_nov2026.csv",
            "doc_type": "gstr2b_export",
            "document_category": "GSTR_2B",
            "financial_year": "2026-27",
            "period": "Nov 2026",
            "file_hash": "seed-2b-nov2026",
            "file_size_bytes": 248,
            "extracted_json": json.dumps(
                {
                    "row_count": 2,
                    "total_taxable_value": 17500.0,
                    "invoices": ["INV-001", "INV-002"],
                    "period": "Nov 2026",
                }
            ),
            "flags_json": json.dumps(
                [{"severity": "warning", "code": "INCOMPLETE_2B", "message": "Only 2 supplier records found in GSTR-2B vs 3 in Purchase Register."}]
            ),
            "status": "Exceptions Flagged",
            "uploaded_at": ts,
        },
    ]

    for d in seeded_docs:
        cur.execute(
            """
            INSERT INTO documents (
                id, client_id, filename, storage_path, doc_type, document_category,
                financial_year, period, file_hash, file_size_bytes, page_count,
                extracted_text, parse_error, extracted_json, flags_json, status, uploaded_at
            ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 0, '', NULL, ?, ?, ?, ?)
            """,
            (
                d["id"],
                d["client_id"],
                d["filename"],
                d["doc_type"],
                d["document_category"],
                d["financial_year"],
                d["period"],
                d["file_hash"],
                d["file_size_bytes"],
                d["extracted_json"],
                d["flags_json"],
                d["status"],
                d["uploaded_at"],
            ),
        )

    demo_rows = [
        {"invoice_no": "INV-001", "supplier": "Vanguard Yarns Pvt Ltd", "books": 10000.0, "gstr_2b": 10000.0, "difference": 0.0, "status": "Matched", "severity": "success"},
        {"invoice_no": "INV-002", "supplier": "Lakshmi Dyeing Works", "books": 8000.0, "gstr_2b": 7500.0, "difference": 500.0, "status": "₹500 difference", "severity": "warning"},
        {"invoice_no": "INV-003", "supplier": "Southern Logistics LLP", "books": 5000.0, "gstr_2b": None, "difference": 5000.0, "status": "Missing in 2B", "severity": "error"},
    ]

    cur.execute(
        """
        INSERT INTO reconciliation_runs (
            id, client_id, financial_year, period, purchase_document_id, gstr2b_document_id,
            total_records, matched_count, exception_count, books_total, gstr2b_total,
            variance, rows_json, summary_json, draft_action, created_at
        ) VALUES (?, ?, '2026-27', ?, 'doc-c1-pr', 'doc-c1-2b', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "rec-demo-c1",
            "c1",
            "Nov 2026",
            3,
            1,
            2,
            23000.0,
            17500.0,
            5500.0,
            json.dumps(demo_rows),
            json.dumps({"purchase_total": "23000.00", "gstr2b_total": "17500.00", "matched": 1, "mismatched": 1, "missing_in_2b": 1, "total_exceptions": 2, "difference": "5500.00"}),
            "Request missing invoice evidence (INV-003) and review the ₹500 difference (INV-002) before CA approval.",
            ts,
        ),
    )

    seeded_findings = [
        ("f-seed-1", "c1", "rec-demo-c1", "doc-c1-pr", "Nov 2026", "VALUE_MISMATCH", "MEDIUM", "INV-002", "Books value 8000.00 vs GSTR-2B 7500.00 (difference 500.00).", "doc-c1-pr", 3, "8000.00", "7500.00", "Verify supplier tax invoice for INV-002 before ITC claim."),
        ("f-seed-2", "c1", "rec-demo-c1", "doc-c1-pr", "Nov 2026", "MISSING_IN_2B", "HIGH", "INV-003", "Invoice INV-003 (5000.00) present in Purchase Register but missing in GSTR-2B.", "doc-c1-pr", 4, "5000.00", None, "Request supplier GSTR-1 filing confirmation for INV-003."),
    ]
    for fid, cid, rid, did, per, cat, sev, inv, exp, sdoc, srow, ov, cv, rec_act in seeded_findings:
        cur.execute(
            """
            INSERT INTO findings (
                id, client_id, reconciliation_run_id, document_id, period, category, severity,
                invoice_id, explanation, source_document_id, source_row_number,
                original_value, compared_value, recommended_action, review_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
            """,
            (fid, cid, rid, did, per, cat, sev, inv, exp, sdoc, srow, ov, cv, rec_act, ts),
        )

    approvals = [
        {
            "id": "ap1",
            "client_id": "c1",
            "client_name": "Sri Murugan Textiles Pvt Ltd",
            "action_type": "GST Exception Follow-Up & Missing Evidence Request",
            "priority": "High",
            "channel": "WhatsApp / Email",
            "source_agent": "Workflow & Report Agent",
            "draft_content": (
                "Dear Sri Murugan Textiles Team, during Nov 2026 GSTR-2B reconciliation we detected 2 exceptions: "
                "(1) INV-003 (₹5,000, Southern Logistics LLP) is missing in GSTR-2B, and "
                "(2) INV-002 (Lakshmi Dyeing Works) shows a ₹500 taxable value difference (Books ₹8,000 vs 2B ₹7,500). "
                "Please share invoice evidence and HSN-wise summary before 18 Dec 2026 for CA review."
            ),
            "evidence_ref": "rec-demo-c1 • Nov 2026 • Sec 16(2)(aa) CGST Act",
            "status": "Pending CA Approval",
            "dedup_key": "seed:ap1:c1:nov 2026",
        },
        {
            "id": "ap2",
            "client_id": "c3",
            "client_name": "Apex MedTech Solutions LLP",
            "action_type": "Urgent Compliance Escalation",
            "priority": "Critical",
            "channel": "Email",
            "source_agent": "Workflow & Report Agent",
            "draft_content": (
                "Urgent: Apex MedTech's Belated ITR under Sec 139(4) is due 31 Dec 2026. "
                "Pending items: Q3 HDFC Bank Statement, Form 26AS & AIS Reconciliation, and TDS Challan 281. "
                "Please upload these records today to avoid late fee escalation."
            ),
            "evidence_ref": "Income-tax Act, 1961 Sec 139(4) • Due 2026-12-31",
            "status": "Pending CA Approval",
            "dedup_key": "seed:ap2:c3:fy 2025-26",
        },
    ]

    for a in approvals:
        cur.execute(
            """
            INSERT INTO approval_queue (
                id, client_id, client_name, action_type, priority, channel,
                source_agent, draft_content, evidence_ref, status, dedup_key, reviewed_by, reviewed_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
            """,
            (
                a["id"],
                a["client_id"],
                a["client_name"],
                a["action_type"],
                a["priority"],
                a["channel"],
                a["source_agent"],
                a["draft_content"],
                a["evidence_ref"],
                a["status"],
                a["dedup_key"],
                ts,
            ),
        )

    cur.execute(
        """
        INSERT INTO reviews (
            id, client_id, finding_id, period, category, evidence, proposed_action,
            draft_content, reviewer_comment, status, updated_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', 'PENDING_REVIEW', NULL, ?, ?)
        """,
        (
            "rev-1",
            "c1",
            "f-seed-1",
            "Nov 2026",
            "GST Reconciliation Exception",
            approvals[0]["evidence_ref"],
            "Request missing INV-003 and clarify INV-002 ₹500 difference",
            approvals[0]["draft_content"],
            ts,
            ts,
        ),
    )

    tasks = [
        {
            "id": "t1",
            "client_id": "c1",
            "title": "Verify ₹500 difference on INV-002 (Lakshmi Dyeing Works)",
            "description": "Compare supplier tax invoice against purchase register entry.",
            "assignee": "Audit Article — Priya S",
            "due_date": "2026-12-18",
            "priority": "High",
            "status": "Open",
            "source_agent": "Finance & Readiness Agent",
            "related_finding_id": "f-seed-1",
        },
        {
            "id": "t2",
            "client_id": "c1",
            "title": "Collect missing GSTR-2B supplier proof for INV-003 (₹5,000)",
            "description": "Follow up with Southern Logistics LLP on GSTR-1 filing.",
            "assignee": "Client Coordinator — Karthik R",
            "due_date": "2026-12-18",
            "priority": "High",
            "status": "Awaiting Approval",
            "source_agent": "Workflow & Report Agent",
            "related_finding_id": "f-seed-2",
        },
        {
            "id": "t3",
            "client_id": "c3",
            "title": "Reconcile Form 26AS & AIS before 31 Dec belated ITR deadline",
            "description": "Verify Form 26AS and AIS credits prior to filing.",
            "assignee": "Senior Tax Associate — Meena V",
            "due_date": "2026-12-24",
            "priority": "Critical",
            "status": "Open",
            "source_agent": "Regulatory Research Agent",
            "related_finding_id": None,
        },
    ]

    for t in tasks:
        dedup = f"{t['client_id']}|{t['title'].strip().lower()}|{t['due_date']}"
        cur.execute(
            """
            INSERT INTO tasks (
                id, client_id, title, description, assignee, due_date, priority, status,
                source_agent, related_finding_id, related_document_id, dedup_key, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?)
            """,
            (
                t["id"],
                t["client_id"],
                t["title"],
                t["description"],
                t["assignee"],
                t["due_date"],
                t["priority"],
                t["status"],
                t["source_agent"],
                t["related_finding_id"],
                dedup,
                ts,
                ts,
            ),
        )

    audit_entries = [
        ("c1", "CA360 Orchestrator", "Loaded shared client context (Sri Murugan Textiles Pvt Ltd, Nov 2026)", "PASSED (Client-Isolated)", "Scoped access to c1 records only"),
        ("c1", "Document Intelligence Agent", "Extracted 3 purchase register rows & 2 GSTR-2B rows", "PASSED (Read-Only)", "Client GSTIN verified against master profile"),
        ("c1", "Finance & Readiness Agent", "Flagged 2 exceptions (INV-002 diff, INV-003 Missing in 2B)", "PASSED (Deterministic)", "Matched 1 of 3 invoices; 2 exceptions queued"),
        ("c1", "Workflow & Report Agent", "Drafted client follow-up & queued for CA approval", "BLOCKED_AUTO_SEND -> QUEUED", "Human-in-the-loop required before external messaging"),
    ]
    for cid, agent, act, perm, det in audit_entries:
        cur.execute(
            "INSERT INTO audit_logs (client_id, agent_name, action, permission_check, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (cid, agent, act, perm, det, ts),
        )
        cur.execute(
            "INSERT INTO activity_logs (event_id, timestamp, actor_identifier, client_id, action, related_record_id, outcome) VALUES (?, ?, ?, ?, ?, '', ?)",
            (f"evt-{uuid.uuid4().hex[:8]}", ts, agent, cid, act, perm),
        )

    _seed_regulatory_sources_cur(cur)


def _row_to_client(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "client_id": row["id"],
        "name": row["name"],
        "business_name": row["name"],
        "business_type": row["business_type"],
        "state": row["state"],
        "gstin": row["gstin"],
        "synthetic_gst_identifier": row["gstin"],
        "pan": row["pan"],
        "entity_type": row["entity_type"],
        "engagement_type": row["engagement_type"],
        "staff": row["staff"],
        "assigned_staff": row["staff"],
        "financial_period": row["financial_period"],
        "tax_year": row["tax_year"],
        "financial_year": row["financial_year"],
        "readiness_score": row["readiness_score"],
        "next_deadline": row["next_deadline"],
        "filing_type": row["filing_type"],
        "status": row["status"],
        "contact_email": row["contact_email"],
        "required_docs": json.loads(row["required_docs_json"]),
        "pending_docs": json.loads(row["pending_docs_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "archived_at": row["archived_at"],
    }


def list_clients(
    q: Optional[str] = None,
    status: Optional[str] = None,
    include_archived: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        rows = c.execute("SELECT * FROM clients ORDER BY id").fetchall()
        clients = [_row_to_client(r) for r in rows]
    if not include_archived:
        clients = [cl for cl in clients if (cl["status"] or "").upper() != "ARCHIVED" and not cl["archived_at"]]
    if status:
        st_l = status.strip().lower()
        clients = [cl for cl in clients if (cl["status"] or "").lower() == st_l]
    if q:
        q_l = q.strip().lower()
        clients = [
            cl
            for cl in clients
            if q_l in cl["id"].lower()
            or q_l in cl["name"].lower()
            or q_l in cl["gstin"].lower()
            or q_l in cl["staff"].lower()
        ]
    return clients


def get_client(client_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        return _row_to_client(row) if row else None


def create_client(data: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    ts = now_str()
    cid = data.get("id") or data.get("client_id") or f"C-{uuid.uuid4().hex[:6].upper()}"
    name = data.get("business_name") or data.get("name") or ""
    gstin = data.get("synthetic_gst_identifier") or data.get("gstin") or "DEMO-33NEW0000"
    req_docs = data.get("required_docs") or [
        "Purchase Register",
        "Sales Register",
        "GSTR-2B",
        "Bank Statement",
        "Supporting Invoices",
    ]
    pending_docs = data.get("pending_docs") if data.get("pending_docs") is not None else list(req_docs)
    fy = data.get("financial_year") or "2026-27"
    period = data.get("financial_period") or "2026-11"

    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT INTO clients (
                id, name, business_type, state, gstin, pan, entity_type, engagement_type,
                staff, financial_period, tax_year, financial_year, readiness_score,
                next_deadline, filing_type, status, contact_email,
                required_docs_json, pending_docs_json, created_at, updated_at, archived_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                cid,
                name,
                data.get("business_type", ""),
                data.get("state", "Tamil Nadu"),
                gstin,
                data.get("pan", ""),
                data.get("entity_type", "Private Limited"),
                data.get("engagement_type", "GST Compliance"),
                data.get("assigned_staff") or data.get("staff") or "Priya Raghavan",
                period,
                data.get("tax_year") or f"TY {fy}",
                fy,
                int(data.get("readiness_score", 20 if pending_docs else 100)),
                data.get("next_deadline", "2026-12-20"),
                data.get("filing_type", "GSTR-3B"),
                data.get("status", "Active"),
                data.get("contact_email", ""),
                json.dumps(req_docs),
                json.dumps(pending_docs),
                ts,
                ts,
            ),
        )
        for idx, label in enumerate(req_docs, start=1):
            c.execute(
                """
                INSERT OR REPLACE INTO document_requirements (
                    id, client_id, period, category, label, required, status, matched_document_id, updated_at
                ) VALUES (?, ?, ?, 'SUPPORTING_DOCUMENT', ?, 1, ?, NULL, ?)
                """,
                (f"req-{cid}-{idx}", cid, period, label, "MISSING" if label in pending_docs else "PARSED", ts),
            )
        return get_client(cid, conn=c)  # type: ignore[return-value]


def update_client(client_id: str, patch: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        existing = get_client(client_id, conn=c)
        if not existing:
            return None
        name = patch.get("business_name") or patch.get("name") or existing["name"]
        btype = patch.get("business_type", existing["business_type"])
        state = patch.get("state", existing["state"])
        gstin = patch.get("synthetic_gst_identifier") or patch.get("gstin") or existing["gstin"]
        eng = patch.get("engagement_type", existing["engagement_type"])
        staff = patch.get("assigned_staff") or patch.get("staff") or existing["staff"]
        fy = patch.get("financial_year", existing["financial_year"])
        email = patch.get("contact_email", existing["contact_email"])
        status = patch.get("status", existing["status"])
        c.execute(
            """
            UPDATE clients
            SET name=?, business_type=?, state=?, gstin=?, engagement_type=?, staff=?,
                financial_year=?, contact_email=?, status=?, updated_at=?
            WHERE id=?
            """,
            (name, btype, state, gstin, eng, staff, fy, email, status, now_str(), client_id),
        )
        return get_client(client_id, conn=c)


def archive_client(client_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    ts = now_str()
    with _use_conn(conn) as c:
        if not get_client(client_id, conn=c):
            return None
        c.execute("UPDATE clients SET status='Archived', archived_at=?, updated_at=? WHERE id=?", (ts, ts, client_id))
        return get_client(client_id, conn=c)


def restore_client(client_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    ts = now_str()
    with _use_conn(conn) as c:
        if not get_client(client_id, conn=c):
            return None
        c.execute("UPDATE clients SET status='Active', archived_at=NULL, updated_at=? WHERE id=?", (ts, client_id))
        return get_client(client_id, conn=c)


def get_active_client_id(conn: Optional[sqlite3.Connection] = None) -> str:
    with _use_conn(conn) as c:
        row = c.execute("SELECT value FROM app_state WHERE key = 'active_client_id'").fetchone()
        return row["value"] if row else "c1"


def set_active_client_id(client_id: str, conn: Optional[sqlite3.Connection] = None) -> bool:
    with _use_conn(conn) as c:
        if not get_client(client_id, conn=c):
            return False
        c.execute("INSERT OR REPLACE INTO app_state (key, value) VALUES ('active_client_id', ?)", (client_id,))
    return True


def _row_to_document(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": r["id"],
        "client_id": r["client_id"],
        "filename": r["filename"],
        "storage_path": r["storage_path"],
        "doc_type": r["doc_type"],
        "document_category": r["document_category"],
        "financial_year": r["financial_year"],
        "period": r["period"],
        "file_hash": r["file_hash"],
        "file_size_bytes": r["file_size_bytes"],
        "page_count": r["page_count"],
        "extracted_text": r["extracted_text"],
        "parse_error": r["parse_error"],
        "extracted": json.loads(r["extracted_json"]),
        "flags": json.loads(r["flags_json"]),
        "status": r["status"],
        "uploaded_at": r["uploaded_at"],
    }


def list_documents(
    client_id: Optional[str] = None,
    period: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        clauses: List[str] = []
        params: List[Any] = []
        if client_id:
            clauses.append("client_id = ?")
            params.append(client_id)
        if period:
            aliases = _document_period_aliases(period)
            clauses.append(f"LOWER(TRIM(period)) IN ({','.join('?' for _ in aliases)})")
            params.extend(aliases)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = c.execute(f"SELECT * FROM documents {where} ORDER BY uploaded_at DESC, rowid DESC", params).fetchall()
        return [_row_to_document(r) for r in rows]


def get_document(doc_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return _row_to_document(row) if row else None


def delete_document(doc_id: str, conn: Optional[sqlite3.Connection] = None) -> bool:
    with _use_conn(conn) as c:
        cur = c.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        return cur.rowcount > 0


def save_document(doc: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    uploaded_at = doc.get("uploaded_at", now_str())
    saved = {**doc, "uploaded_at": uploaded_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO documents (
                id, client_id, filename, storage_path, doc_type, document_category,
                financial_year, period, file_hash, file_size_bytes, page_count,
                extracted_text, parse_error, extracted_json, flags_json, status, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved["filename"],
                saved.get("storage_path"),
                saved["doc_type"],
                saved.get("document_category", "SUPPORTING_DOCUMENT"),
                saved.get("financial_year", "2026-27"),
                saved["period"],
                saved["file_hash"],
                saved["file_size_bytes"],
                saved.get("page_count", 0),
                saved.get("extracted_text", ""),
                saved.get("parse_error"),
                json.dumps(saved["extracted"]),
                json.dumps(saved["flags"]),
                saved["status"],
                uploaded_at,
            ),
        )
    return saved


def find_document_by_hash(
    client_id: str,
    file_hash: str,
    period: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if period:
            row = c.execute(
                """
                SELECT * FROM documents
                WHERE client_id = ? AND file_hash = ? AND LOWER(TRIM(period)) = ?
                ORDER BY uploaded_at DESC, rowid DESC LIMIT 1
                """,
                (client_id, file_hash, _norm_period(period)),
            ).fetchone()
        else:
            row = c.execute(
                """
                SELECT * FROM documents
                WHERE client_id = ? AND file_hash = ?
                ORDER BY uploaded_at DESC, rowid DESC LIMIT 1
                """,
                (client_id, file_hash),
            ).fetchone()
        return _row_to_document(row) if row else None


def save_invoices(
    document_id: str,
    client_id: str,
    financial_year: str,
    period: str,
    source_filename: str,
    rows: List[Dict[str, Any]],
    invoice_type: str = "PURCHASE",
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    ts = now_str()
    saved_rows: List[Dict[str, Any]] = []
    with _use_conn(conn) as c:
        c.execute("DELETE FROM invoices WHERE document_id = ?", (document_id,))
        for idx, r in enumerate(rows, start=1):
            inv_id = f"inv-{uuid.uuid4().hex[:8]}"
            orig_inv = (r.get("original_invoice_id") or r.get("invoice_no") or "").strip()
            norm_inv = orig_inv.upper()
            row_num = int(r.get("source_row_number") or idx + 1)
            taxable_paise = int(r.get("taxable_value_paise") if r.get("taxable_value_paise") is not None else round(float(r.get("taxable_value") or 0) * 100))
            cgst_paise = int(r.get("cgst_paise") or 0)
            sgst_paise = int(r.get("sgst_paise") or 0)
            igst_paise = int(r.get("igst_paise") or 0)
            total_paise = int(r.get("total_amount_paise") or (taxable_paise + cgst_paise + sgst_paise + igst_paise))
            errs = []
            if r.get("value_error"):
                errs.append(r["value_error"])
            if not orig_inv:
                errs.append("missing invoice_id")
            supplier_id = (r.get("supplier_id") or r.get("supplier_gstin") or r.get("supplier_name") or "").strip().upper()
            rec = {
                "id": inv_id,
                "document_id": document_id,
                "client_id": client_id,
                "financial_year": financial_year,
                "period": period,
                "source_filename": source_filename,
                "worksheet_name": r.get("worksheet_name"),
                "source_row_number": row_num,
                "original_invoice_id": orig_inv,
                "normalized_invoice_id": norm_inv,
                "supplier_id": supplier_id,
                "supplier_name": r.get("supplier_name", ""),
                "supplier_gstin": r.get("supplier_gstin", ""),
                "invoice_date": r.get("invoice_date", ""),
                "taxable_value_paise": taxable_paise,
                "cgst_paise": cgst_paise,
                "sgst_paise": sgst_paise,
                "igst_paise": igst_paise,
                "total_amount_paise": total_paise,
                "invoice_type": invoice_type,
                "validation_errors": errs,
                "created_at": ts,
            }
            c.execute(
                """
                INSERT INTO invoices (
                    id, document_id, client_id, financial_year, period, source_filename,
                    worksheet_name, source_row_number, original_invoice_id, normalized_invoice_id,
                    supplier_id, supplier_name, supplier_gstin, invoice_date,
                    taxable_value_paise, cgst_paise, sgst_paise, igst_paise, total_amount_paise,
                    invoice_type, validation_errors_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    inv_id,
                    document_id,
                    client_id,
                    financial_year,
                    period,
                    source_filename,
                    rec["worksheet_name"],
                    row_num,
                    orig_inv,
                    norm_inv,
                    supplier_id,
                    rec["supplier_name"],
                    rec["supplier_gstin"],
                    rec["invoice_date"],
                    taxable_paise,
                    cgst_paise,
                    sgst_paise,
                    igst_paise,
                    total_paise,
                    invoice_type,
                    json.dumps(errs),
                    ts,
                ),
            )
            saved_rows.append(rec)
    return saved_rows


def list_invoices_for_document(document_id: str, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        rows = c.execute(
            "SELECT * FROM invoices WHERE document_id = ? ORDER BY source_row_number ASC",
            (document_id,),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "document_id": r["document_id"],
                "client_id": r["client_id"],
                "financial_year": r["financial_year"],
                "period": r["period"],
                "source_filename": r["source_filename"],
                "worksheet_name": r["worksheet_name"],
                "source_row_number": r["source_row_number"],
                "invoice_no": r["original_invoice_id"],
                "original_invoice_id": r["original_invoice_id"],
                "normalized_invoice_id": r["normalized_invoice_id"],
                "supplier_id": r["supplier_id"],
                "supplier_name": r["supplier_name"],
                "supplier_gstin": r["supplier_gstin"],
                "invoice_date": r["invoice_date"],
                "taxable_value_paise": r["taxable_value_paise"],
                "taxable_value": r["taxable_value_paise"] / 100.0,
                "taxable_value_str": f"{r['taxable_value_paise'] / 100:.2f}",
                "cgst_paise": int(r["cgst_paise"] or 0),
                "sgst_paise": int(r["sgst_paise"] or 0),
                "igst_paise": int(r["igst_paise"] or 0),
                "total_amount_paise": int(r["total_amount_paise"] or r["taxable_value_paise"]),
                "invoice_type": r["invoice_type"] or "PURCHASE",
                "validation_errors": json.loads(r["validation_errors_json"]),
            }
            for r in rows
        ]


def save_reconciliation_run(run: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    created_at = run.get("created_at", now_str())
    saved = {**run, "created_at": created_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO reconciliation_runs (
                id, client_id, financial_year, period, purchase_document_id, gstr2b_document_id,
                total_records, matched_count, exception_count, books_total, gstr2b_total,
                variance, rows_json, summary_json, draft_action, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved.get("financial_year", "2026-27"),
                saved["period"],
                saved.get("purchase_document_id"),
                saved.get("gstr2b_document_id"),
                saved["total_records"],
                saved["matched_count"],
                saved["exception_count"],
                saved["books_total"],
                saved["gstr2b_total"],
                saved["variance"],
                json.dumps(saved["rows"]),
                json.dumps(saved.get("summary", {})),
                saved["draft_action"],
                created_at,
            ),
        )
    return saved


def _row_to_recon(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": r["id"],
        "run_id": r["id"],
        "client_id": r["client_id"],
        "financial_year": r["financial_year"],
        "period": r["period"],
        "purchase_document_id": r["purchase_document_id"],
        "gstr2b_document_id": r["gstr2b_document_id"],
        "total_records": r["total_records"],
        "matched_count": r["matched_count"],
        "exception_count": r["exception_count"],
        "books_total": r["books_total"],
        "gstr2b_total": r["gstr2b_total"],
        "variance": r["variance"],
        "rows": json.loads(r["rows_json"]),
        "summary": json.loads(r["summary_json"] or "{}"),
        "draft_action": r["draft_action"],
        "created_at": r["created_at"],
    }


def get_reconciliation_run(run_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM reconciliation_runs WHERE id = ?", (run_id,)).fetchone()
        return _row_to_recon(row) if row else None


def list_reconciliation_runs(
    client_id: Optional[str] = None,
    period: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        clauses: List[str] = []
        params: List[Any] = []
        if client_id:
            clauses.append("client_id = ?")
            params.append(client_id)
        if period:
            clauses.append("LOWER(TRIM(period)) = ?")
            params.append(_norm_period(period))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = c.execute(f"SELECT * FROM reconciliation_runs {where} ORDER BY created_at DESC, rowid DESC", params).fetchall()
        return [_row_to_recon(r) for r in rows]


def save_findings(findings: List[Dict[str, Any]], conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    ts = now_str()
    saved: List[Dict[str, Any]] = []
    with _use_conn(conn) as c:
        for f in findings:
            fid = f.get("id") or f.get("finding_id") or f"F-{uuid.uuid4().hex[:8].upper()}"
            created = f.get("created_at") or ts
            row = {**f, "id": fid, "finding_id": fid, "created_at": created}
            c.execute(
                """
                INSERT OR REPLACE INTO findings (
                    id, client_id, reconciliation_run_id, document_id, period, category, severity,
                    invoice_id, explanation, source_document_id, source_row_number,
                    original_value, compared_value, recommended_action, review_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fid,
                    row["client_id"],
                    row.get("reconciliation_run_id"),
                    row.get("document_id"),
                    row["period"],
                    row["category"],
                    row.get("severity", "MEDIUM"),
                    row.get("invoice_id", ""),
                    row["explanation"],
                    row.get("source_document_id"),
                    row.get("source_row_number"),
                    row.get("original_value"),
                    row.get("compared_value"),
                    row.get("recommended_action", "Review supporting source evidence."),
                    row.get("review_status", "OPEN"),
                    created,
                ),
            )
            saved.append(row)
    return saved


def _row_to_finding(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": r["id"],
        "finding_id": r["id"],
        "client_id": r["client_id"],
        "reconciliation_run_id": r["reconciliation_run_id"],
        "document_id": r["document_id"],
        "period": r["period"],
        "category": r["category"],
        "severity": r["severity"],
        "invoice_id": r["invoice_id"],
        "explanation": r["explanation"],
        "source_document_id": r["source_document_id"],
        "source_row_number": r["source_row_number"],
        "original_value": r["original_value"],
        "compared_value": r["compared_value"],
        "recommended_action": r["recommended_action"],
        "review_status": r["review_status"],
        "created_at": r["created_at"],
    }


def list_findings(
    client_id: Optional[str] = None,
    period: Optional[str] = None,
    run_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        clauses: List[str] = []
        params: List[Any] = []
        if client_id:
            clauses.append("client_id = ?")
            params.append(client_id)
        if period:
            clauses.append("LOWER(TRIM(period)) = ?")
            params.append(_norm_period(period))
        if run_id:
            clauses.append("reconciliation_run_id = ?")
            params.append(run_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = c.execute(f"SELECT * FROM findings {where} ORDER BY created_at DESC, rowid DESC", params).fetchall()
        return [_row_to_finding(r) for r in rows]


def get_finding(finding_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM findings WHERE id = ?", (finding_id,)).fetchone()
        return _row_to_finding(row) if row else None


def list_approvals(client_id: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute(
                "SELECT * FROM approval_queue WHERE client_id = ? ORDER BY created_at DESC, rowid DESC",
                (client_id,),
            ).fetchall()
        else:
            rows = c.execute("SELECT * FROM approval_queue ORDER BY created_at DESC, rowid DESC").fetchall()
        return [dict(r) for r in rows]


def create_approval(item: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    created_at = item.get("created_at", now_str())
    saved = {**item, "created_at": created_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO approval_queue (
                id, client_id, client_name, action_type, priority, channel,
                source_agent, draft_content, evidence_ref, status, dedup_key, reviewed_by, reviewed_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved["client_name"],
                saved["action_type"],
                saved.get("priority", "High"),
                saved.get("channel", "Email / WhatsApp"),
                saved.get("source_agent", "Workflow & Report Agent"),
                saved["draft_content"],
                saved.get("evidence_ref", "CA360 Agent Verification"),
                saved.get("status", "Pending CA Approval"),
                saved.get("dedup_key"),
                created_at,
            ),
        )
    return saved


def create_or_reuse_pending_approval(
    item: Dict[str, Any],
    dedup_signature: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Dict[str, Any], bool]:
    sig = dedup_signature or f"{item['client_id']}|{item['action_type']}|{item['draft_content'].strip()}"
    with _use_conn(conn) as c:
        existing = c.execute(
            """
            SELECT * FROM approval_queue
            WHERE client_id = ? AND status = 'Pending CA Approval' AND dedup_key = ?
            ORDER BY created_at DESC, rowid DESC LIMIT 1
            """,
            (item["client_id"], sig),
        ).fetchone()
        if existing:
            return dict(existing), False
        created = create_approval({**item, "dedup_key": sig}, conn=c)
        return created, True


def resolve_stale_reconciliation_approvals(
    client_id: str,
    period: str,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    ts = now_str()
    norm_p = _norm_period(period)
    with _use_conn(conn) as c:
        pending = c.execute(
            "SELECT id, action_type, evidence_ref FROM approval_queue WHERE client_id = ? AND status = 'Pending CA Approval'",
            (client_id,),
        ).fetchall()
        updated = 0
        for row in pending:
            action_l = (row["action_type"] or "").lower()
            ev_l = (row["evidence_ref"] or "").lower()
            if ("reconciliation" in action_l or "gst exception" in action_l) and (norm_p in ev_l or "rec-" in ev_l):
                c.execute(
                    """
                    UPDATE approval_queue
                    SET status = 'Resolved (Matched)', reviewed_by = 'System (0 Exceptions Verified)', reviewed_at = ?
                    WHERE id = ?
                    """,
                    (ts, row["id"]),
                )
                updated += 1
        return updated


def update_approval_decision(
    approval_id: str,
    decision: str,
    edited_content: Optional[str] = None,
    reviewer: str = "Partner CA",
    conn: Optional[sqlite3.Connection] = None,
    reviewer_comment: str = "",
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM approval_queue WHERE id = ?", (approval_id,)).fetchone()
        if not row:
            return None
        new_content = edited_content if edited_content is not None else row["draft_content"]
        if decision == "approved":
            new_status = "Approved"
        elif decision == "return_for_correction":
            new_status = "Returned"
        elif decision == "request_evidence":
            new_status = "Evidence Requested"
        else:
            new_status = "Rejected"
        ts = now_str()
        c.execute(
            "UPDATE approval_queue SET draft_content = ?, status = ?, reviewed_by = ?, reviewed_at = ?, reviewer_comment = ? WHERE id = ?",
            (new_content, new_status, reviewer, ts, reviewer_comment, approval_id),
        )
        updated = c.execute("SELECT * FROM approval_queue WHERE id = ?", (approval_id,)).fetchone()
        return dict(updated)


def list_reviews(client_id: Optional[str] = None, status: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        clauses: List[str] = []
        params: List[Any] = []
        if client_id:
            clauses.append("client_id = ?")
            params.append(client_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = c.execute(f"SELECT * FROM reviews {where} ORDER BY updated_at DESC, rowid DESC", params).fetchall()
        return [dict(r) for r in rows]


def get_review(review_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM reviews WHERE id = ?", (review_id,)).fetchone()
        return dict(row) if row else None


def create_review(data: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    ts = now_str()
    rid = data.get("id") or f"rev-{uuid.uuid4().hex[:8]}"
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT INTO reviews (
                id, client_id, finding_id, period, category, evidence, proposed_action,
                draft_content, reviewer_comment, status, updated_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING_REVIEW', ?, ?, ?)
            """,
            (
                rid,
                data["client_id"],
                data.get("finding_id"),
                data.get("period", "2026-11"),
                data.get("category", "GST Reconciliation"),
                data.get("evidence", ""),
                data.get("proposed_action", ""),
                data.get("draft_content", ""),
                data.get("reviewer_comment", ""),
                data.get("updated_by"),
                ts,
                ts,
            ),
        )
        return get_review(rid, conn=c)  # type: ignore[return-value]


_REVIEW_ACTION_TO_STATUS = {
    "APPROVE_DRAFT": "APPROVED",
    "REJECT": "REJECTED",
    "REQUEST_MORE_EVIDENCE": "MORE_EVIDENCE_REQUESTED",
    "RETURN_FOR_CORRECTION": "RETURNED_FOR_CORRECTION",
}


def apply_review_decision(
    review_id: str,
    action: str,
    reviewer: str,
    comment: str = "",
    edited_draft: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    new_status = _REVIEW_ACTION_TO_STATUS.get(action)
    if not new_status:
        return None, "Invalid review action."
    if action == "REJECT" and not (comment or "").strip():
        return None, "Reviewer comment is required when rejecting a review."
    ts = now_str()
    with _use_conn(conn) as c:
        existing = get_review(review_id, conn=c)
        if not existing:
            return None, "NOT_FOUND"
        prev_status = existing["status"]
        if prev_status in ("APPROVED", "REJECTED"):
            return None, f"Cannot transition review from final status '{prev_status}'."
        draft = edited_draft if edited_draft is not None else existing["draft_content"]
        c.execute(
            """
            UPDATE reviews
            SET status=?, reviewer_comment=?, draft_content=?, updated_by=?, updated_at=?
            WHERE id=?
            """,
            (new_status, comment.strip(), draft, reviewer, ts, review_id),
        )
        c.execute(
            """
            INSERT INTO review_decisions (
                id, review_id, action, previous_status, new_status, reviewer, comment, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (f"dec-{uuid.uuid4().hex[:8]}", review_id, action, prev_status, new_status, reviewer, comment.strip(), ts),
        )
        return get_review(review_id, conn=c), None


def list_review_decisions(review_id: str, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        rows = c.execute(
            "SELECT * FROM review_decisions WHERE review_id = ? ORDER BY created_at DESC, rowid DESC",
            (review_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_tasks(
    client_id: Optional[str] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    q: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute(
                "SELECT * FROM tasks WHERE client_id = ? ORDER BY created_at DESC, rowid DESC",
                (client_id,),
            ).fetchall()
        else:
            rows = c.execute("SELECT * FROM tasks ORDER BY created_at DESC, rowid DESC").fetchall()
        items = [dict(r) for r in rows]
    if status:
        st_l = status.strip().lower()
        items = [t for t in items if (t["status"] or "").lower() == st_l]
    if priority:
        pr_l = priority.strip().lower()
        items = [t for t in items if (t["priority"] or "").lower() == pr_l]
    if q:
        ql = q.strip().lower()
        items = [t for t in items if ql in t["title"].lower() or ql in (t.get("description") or "").lower()]
    return items


def get_task(task_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None


def create_task(task: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    created_at = task.get("created_at", now_str())
    finding_part = task.get("related_finding_id") or ""
    dedup_key = task.get("dedup_key") or (
        f"{task['client_id']}|finding:{finding_part}"
        if finding_part
        else f"{task['client_id']}|{task['title'].strip().lower()}|{task.get('due_date', '2026-12-20')}"
    )
    saved = {**task, "dedup_key": dedup_key, "created_at": created_at, "updated_at": created_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO tasks (
                id, client_id, title, description, assignee, due_date, priority, status,
                source_agent, related_finding_id, related_document_id, dedup_key, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved["title"],
                saved.get("description", ""),
                saved.get("assignee", "Audit Staff"),
                saved.get("due_date", "2026-12-20"),
                saved.get("priority", "High"),
                saved.get("status", "Open"),
                saved.get("source_agent", "Workflow & Report Agent"),
                saved.get("related_finding_id"),
                saved.get("related_document_id"),
                dedup_key,
                created_at,
                created_at,
            ),
        )
    return saved


def create_task_idempotent(
    task: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Dict[str, Any], bool]:
    finding_part = task.get("related_finding_id") or ""
    dedup_key = (
        f"{task['client_id']}|finding:{finding_part}"
        if finding_part
        else f"{task['client_id']}|{task['title'].strip().lower()}|{task.get('due_date', '2026-12-20')}"
    )
    with _use_conn(conn) as c:
        existing = c.execute(
            """
            SELECT * FROM tasks
            WHERE client_id = ? AND dedup_key = ? AND UPPER(status) NOT IN ('COMPLETED')
            ORDER BY created_at DESC, rowid DESC LIMIT 1
            """,
            (task["client_id"], dedup_key),
        ).fetchone()
        if existing:
            return dict(existing), False
        created = create_task({**task, "dedup_key": dedup_key}, conn=c)
        return created, True


def update_task_status(
    task_id: str,
    status: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    return update_task(task_id, {"status": status}, conn=conn)


def update_task(
    task_id: str,
    patch: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        existing = dict(row)
        c.execute(
            """
            UPDATE tasks
            SET title=?, description=?, assignee=?, due_date=?, priority=?, status=?, updated_at=?
            WHERE id=?
            """,
            (
                patch.get("title", existing["title"]),
                patch.get("description", existing["description"]),
                patch.get("assignee", existing["assignee"]),
                patch.get("due_date", existing["due_date"]),
                patch.get("priority", existing["priority"]),
                patch.get("status", existing["status"]),
                now_str(),
                task_id,
            ),
        )
        updated = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(updated)


def delete_task(task_id: str, conn: Optional[sqlite3.Connection] = None) -> bool:
    with _use_conn(conn) as c:
        cur = c.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cur.rowcount > 0


def add_audit_log(
    client_id: str,
    agent_name: str,
    action: str,
    permission_check: str = "PASSED (Client-Isolated)",
    detail: str = "",
    related_record_id: str = "",
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    ts = now_str()
    with _use_conn(conn) as c:
        c.execute(
            "INSERT INTO audit_logs (client_id, agent_name, action, permission_check, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (client_id, agent_name, action, permission_check, detail, ts),
        )
        c.execute(
            "INSERT INTO activity_logs (event_id, timestamp, actor_identifier, client_id, action, related_record_id, outcome) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (f"evt-{uuid.uuid4().hex[:8]}", ts, agent_name, client_id, action, related_record_id, permission_check),
        )


def list_audit_logs(
    client_id: Optional[str] = None,
    limit: int = 30,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute("SELECT * FROM audit_logs WHERE client_id = ? ORDER BY id DESC LIMIT ?", (client_id, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def list_activity_logs(
    client_id: Optional[str] = None,
    limit: int = 50,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute("SELECT * FROM activity_logs WHERE client_id = ? ORDER BY id DESC LIMIT ?", (client_id, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def list_regulatory_sources(source_filter: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        rows = c.execute("SELECT * FROM regulatory_sources ORDER BY id").fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        item = {
            "id": r["id"],
            "source_id": r["id"],
            "source": r["source"],
            "issuing_authority": r["issuing_authority"],
            "document_type": r["document_type"],
            "title": r["title"],
            "reference_number": r["reference_number"],
            "jurisdiction": r["jurisdiction"],
            "tax_year": r["tax_year"],
            "aliases_tax_year": json.loads(r["aliases_tax_year_json"]),
            "issue_date": r["publication_date"],
            "publication_date": r["publication_date"],
            "effective_from": r["effective_date"],
            "effective_date": r["effective_date"],
            "effective_to": r["effective_to"],
            "applicable_period": r["applicable_period"],
            "verification_status": r["verification_status"],
            "document_version": r["document_version"],
            "affected_workflow": r["affected_workflow"],
            "impacted_clients": r["impacted_clients"],
            "provision": r["provision"],
            "keywords": json.loads(r["keywords_json"]),
            "passage": r["passage"],
            "caveat": r["caveat"],
            "url": r["url"],
            "official_url": r["url"],
        }
        if source_filter and source_filter.lower() not in item["source"].lower():
            continue
        out.append(item)
    return out


def upsert_regulatory_source(item: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO regulatory_sources (
                id, source, issuing_authority, document_type, title, reference_number,
                jurisdiction, tax_year, aliases_tax_year_json, publication_date, effective_date,
                effective_to, applicable_period, verification_status, document_version,
                affected_workflow, impacted_clients, provision, keywords_json, passage, caveat, url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["id"],
                item["source"],
                item.get("issuing_authority", item["source"]),
                item["document_type"],
                item["title"],
                item.get("reference_number", item["document_type"]),
                item.get("jurisdiction", "India"),
                item["tax_year"],
                json.dumps(item.get("aliases_tax_year", [item["tax_year"]])),
                item.get("issue_date") or item.get("publication_date", "2026-04-01"),
                item.get("effective_from") or item.get("effective_date", "2026-04-01"),
                item.get("effective_to"),
                item.get("applicable_period", item["tax_year"]),
                item.get("verification_status", "VERIFIED_OFFICIAL_SOURCE"),
                item.get("document_version", "1.0"),
                item.get("affected_workflow", "General Compliance"),
                int(item.get("impacted_clients", 1)),
                item.get("provision", ""),
                json.dumps(item.get("keywords", [])),
                item["passage"],
                item.get("caveat", ""),
                item.get("url", "https://taxinformation.cbic.gov.in/"),
            ),
        )
    return item


def save_report_record(rec: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    ts = rec.get("created_at", now_str())
    rid = rec.get("id") or f"rep-{uuid.uuid4().hex[:8]}"
    saved = {**rec, "id": rid, "created_at": ts}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO report_records (
                id, client_id, report_type, period, format, file_path, payload_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                saved["client_id"],
                saved["report_type"],
                saved["period"],
                saved["format"],
                saved.get("file_path"),
                json.dumps(saved.get("payload", {})),
                ts,
            ),
        )
    return saved


def list_report_records(client_id: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute("SELECT * FROM report_records WHERE client_id = ? ORDER BY created_at DESC, rowid DESC", (client_id,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM report_records ORDER BY created_at DESC, rowid DESC").fetchall()
        return [
            {
                "id": r["id"],
                "client_id": r["client_id"],
                "report_type": r["report_type"],
                "period": r["period"],
                "format": r["format"],
                "file_path": r["file_path"],
                "payload": json.loads(r["payload_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def get_report_record(report_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        r = c.execute("SELECT * FROM report_records WHERE id = ?", (report_id,)).fetchone()
        if not r:
            return None
        return {
            "id": r["id"],
            "client_id": r["client_id"],
            "report_type": r["report_type"],
            "period": r["period"],
            "format": r["format"],
            "file_path": r["file_path"],
            "payload": json.loads(r["payload_json"]),
            "created_at": r["created_at"],
        }


def update_client_readiness(
    client_id: str,
    readiness_score: int,
    status: str,
    pending_docs: List[str],
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        c.execute(
            "UPDATE clients SET readiness_score = ?, status = ?, pending_docs_json = ?, updated_at = ? WHERE id = ?",
            (readiness_score, status, json.dumps(pending_docs), now_str(), client_id),
        )
        return get_client(client_id, conn=c)


def _doc_satisfies_requirement(req: str, docs: List[Dict[str, Any]], latest_rec: Optional[Dict[str, Any]]) -> bool:
    req_l = req.lower()
    valid_docs = [d for d in docs if d["status"] not in ("Error", "INVALID", "DUPLICATE")]
    if "purchase register" in req_l:
        return any(d["doc_type"] == "purchase_register" or d.get("document_category") == "PURCHASE_REGISTER" for d in valid_docs)
    if "sales register" in req_l:
        return any(
            d.get("document_category") == "SALES_REGISTER"
            or ("sales" in d["filename"].lower() and "register" in d["filename"].lower())
            for d in valid_docs
        )
    if "gstr-2b" in req_l or "gstr 2b" in req_l or "gstr2b" in req_l:
        return any(d["doc_type"] == "gstr2b_export" or d.get("document_category") == "GSTR_2B" for d in valid_docs)
    if "gstr-1" in req_l or "gstr 1" in req_l or "gstr1" in req_l:
        return any(
            d.get("document_category") == "GSTR_1"
            or "gstr1" in d["filename"].lower()
            or "gstr-1" in d["filename"].lower()
            for d in valid_docs
        )
    if "bank statement" in req_l:
        return any(d["doc_type"] == "bank_statement" or d.get("document_category") == "BANK_STATEMENT" for d in valid_docs)
    if "supporting invoice" in req_l or "supporting document" in req_l:
        return any(
            d["doc_type"] in ("gst_invoice", "financial_record")
            or d.get("document_category") in ("PURCHASE_INVOICE", "SALES_INVOICE", "SUPPORTING_DOCUMENT")
            for d in valid_docs
        )
    if "missing invoice evidence" in req_l or "inv-" in req_l:
        if latest_rec and latest_rec.get("exception_count", 1) == 0:
            return True
        inv_match = re.search(r"inv[-_]?\d+", req_l)
        if inv_match:
            token = re.sub(r"[\s\-_/]", "", inv_match.group(0).upper())
            for d in valid_docs:
                invs = [re.sub(r"[\s\-_/]", "", i.upper()) for i in d.get("extracted", {}).get("invoices", [])]
                if token in invs and d["doc_type"] in ("gst_invoice", "gstr2b_export", "financial_record"):
                    return True
        return False

    keywords = [
        w
        for w in re.findall(r"[a-z0-9]+", req_l)
        if len(w) >= 3 and w not in ("nov", "dec", "2026", "2025", "the", "and", "wise", "for")
    ]
    for d in valid_docs:
        haystack = f"{d['filename']} {d['doc_type']} {d.get('document_category', '')}".lower()
        hits = sum(1 for k in keywords if k in haystack)
        if keywords and hits >= min(len(keywords), 2):
            return True
    return False


def get_missing_documents_summary(
    client_id: str,
    period: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    with _use_conn(conn) as c:
        client = get_client(client_id, conn=c)
        if not client:
            return {"configured": False, "missing_documents": []}
        target_period = period or client["financial_period"]
        docs = list_documents(client_id=client_id, period=target_period, conn=c)
        recs = list_reconciliation_runs(client_id=client_id, period=target_period, conn=c)
        latest_rec = recs[0] if recs else None
        required = client["required_docs"]
        if not required:
            return {
                "configured": False,
                "status": "NOT_CONFIGURED",
                "client_id": client_id,
                "period": target_period,
                "total_required": 0,
                "received_count": len({d["doc_type"] for d in docs}),
                "missing_documents": [],
                "parsed_count": sum(1 for d in docs if d["status"] in ("Verified", "PARSED", "Exceptions Flagged")),
                "needs_review_count": sum(1 for d in docs if d["status"] in ("Needs Review", "NEEDS_REVIEW", "Exceptions Flagged", "Error")),
            }
        missing = [req for req in required if not _doc_satisfies_requirement(req, docs, latest_rec)]
        received = len(required) - len(missing)
        return {
            "configured": True,
            "status": "COMPLETE" if not missing else "MISSING_ITEMS",
            "client_id": client_id,
            "period": target_period,
            "total_required": len(required),
            "received_count": received,
            "missing_documents": missing,
            "parsed_count": sum(1 for d in docs if d["status"] in ("Verified", "PARSED", "Exceptions Flagged")),
            "needs_review_count": sum(1 for d in docs if d["status"] in ("Needs Review", "NEEDS_REVIEW", "Exceptions Flagged", "Error")),
            "readiness_pct": round((received / len(required)) * 100),
        }


def recompute_client_status(
    client_id: str,
    period: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        client = get_client(client_id, conn=c)
        if not client:
            return None
        if period and _norm_period(period) != _norm_period(client["financial_period"]):
            return client
        target_period = client["financial_period"]
        summary = get_missing_documents_summary(client_id, period=target_period, conn=c)
        recs = list_reconciliation_runs(client_id=client_id, period=target_period, conn=c)
        latest_rec = recs[0] if recs else None
        pending = summary["missing_documents"]
        required = client["required_docs"]

        req_count = max(len(required), 1)
        satisfied_count = len(required) - len(pending)
        doc_score = round((satisfied_count / req_count) * 60)

        if latest_rec:
            total = max(latest_rec["total_records"], 1)
            matched_ratio = latest_rec["matched_count"] / total
            rec_score = round(matched_ratio * 40)
            exceptions = latest_rec["exception_count"]
        else:
            rec_score = 40 if not pending else 20
            exceptions = 0

        score = max(15, min(100, doc_score + rec_score))
        if exceptions > 0:
            new_status = "Action Needed"
        elif pending:
            new_status = "Critical Delay" if client["status"] == "Critical Delay" and score < 60 else "In Progress"
        else:
            new_status = "Ready for CA Review"

        return update_client_readiness(client_id, score, new_status, pending, conn=c)


def _row_to_jarvis_knowledge(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        kws = json.loads(row["keywords_json"] or "[]")
    except Exception:
        kws = []
    return {
        "id": row["id"],
        "scope": row["scope"],
        "client_id": row["client_id"],
        "category": row["category"],
        "title": row["title"],
        "keywords": kws if isinstance(kws, list) else [],
        "content": row["content"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def add_jarvis_knowledge(
    title: str,
    content: str,
    category: str = "sop",
    keywords: Optional[List[str]] = None,
    scope: str = "firm",
    client_id: Optional[str] = None,
    created_by: str = "Partner CA",
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Persist a custom CA firm SOP, GST rule, or client note for Ask CA360 Jarvis."""
    clean_scope = "client" if scope == "client" and client_id else "firm"
    clean_client_id = client_id if clean_scope == "client" else None
    clean_kws = [k.strip().lower() for k in (keywords or []) if str(k).strip()]
    entry_id = f"JK-{uuid.uuid4().hex[:8].upper()}"
    ts = now_str()
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT INTO jarvis_knowledge (
                id, scope, client_id, category, title, keywords_json, content, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                clean_scope,
                clean_client_id,
                (category or "sop").strip().lower(),
                title.strip(),
                json.dumps(clean_kws),
                content.strip(),
                (created_by or "Partner CA").strip(),
                ts,
            ),
        )
        add_audit_log(
            client_id=clean_client_id or "global",
            agent_name=created_by,
            action="JARVIS_KNOWLEDGE_ADDED",
            permission_check="SAVED",
            detail=f"Trained Jarvis ({clean_scope}): {title.strip()}",
            related_record_id=entry_id,
            conn=c,
        )
        row = c.execute("SELECT * FROM jarvis_knowledge WHERE id = ?", (entry_id,)).fetchone()
        return _row_to_jarvis_knowledge(row)


def list_jarvis_knowledge(
    client_id: Optional[str] = None,
    include_firm: bool = True,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Return firm-wide trained entries and/or entries strictly scoped to client_id."""
    with _use_conn(conn) as c:
        if client_id and include_firm:
            rows = c.execute(
                """
                SELECT * FROM jarvis_knowledge
                WHERE scope = 'firm' OR (scope = 'client' AND client_id = ?)
                ORDER BY created_at DESC
                """,
                (client_id,),
            ).fetchall()
        elif client_id:
            rows = c.execute(
                "SELECT * FROM jarvis_knowledge WHERE scope = 'client' AND client_id = ? ORDER BY created_at DESC",
                (client_id,),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM jarvis_knowledge ORDER BY created_at DESC",
            ).fetchall()
        return [_row_to_jarvis_knowledge(r) for r in rows]


def delete_jarvis_knowledge(
    knowledge_id: str,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Delete a custom Jarvis training entry by ID."""
    with _use_conn(conn) as c:
        row = c.execute("SELECT id, client_id, title FROM jarvis_knowledge WHERE id = ?", (knowledge_id,)).fetchone()
        if not row:
            return False
        c.execute("DELETE FROM jarvis_knowledge WHERE id = ?", (knowledge_id,))
        add_audit_log(
            client_id=row["client_id"] or "global",
            agent_name="Partner CA",
            action="JARVIS_KNOWLEDGE_DELETED",
            permission_check="DELETED",
            detail=f"Removed Jarvis entry: {row['title']}",
            related_record_id=knowledge_id,
            conn=c,
        )
        return True


def get_jarvis_live_stats(conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Return real-time firm-wide counts powering the CA360 Jarvis briefing & brain modal."""
    from datetime import datetime, timedelta, timezone

    try:
        from zoneinfo import ZoneInfo

        ist_tz = ZoneInfo("Asia/Kolkata")
    except Exception:
        ist_tz = timezone(timedelta(hours=5, minutes=30), name="IST")

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    now_ist = now_utc.astimezone(ist_tz).strftime("%d %b %Y, %I:%M %p IST")
    today_iso = now_utc.strftime("%Y-%m-%d")
    with _use_conn(conn) as c:
        active_clients = int(
            c.execute("SELECT COUNT(*) AS cnt FROM clients WHERE status != 'Archived' AND archived_at IS NULL").fetchone()["cnt"]
        )
        documents = int(c.execute("SELECT COUNT(*) AS cnt FROM documents").fetchone()["cnt"])
        recon_runs = int(c.execute("SELECT COUNT(*) AS cnt FROM reconciliation_runs").fetchone()["cnt"])
        open_findings = int(
            c.execute("SELECT COUNT(*) AS cnt FROM findings WHERE UPPER(COALESCE(review_status, '')) NOT IN ('RESOLVED', 'CLOSED')").fetchone()["cnt"]
        )
        open_tasks = int(
            c.execute("SELECT COUNT(*) AS cnt FROM tasks WHERE UPPER(COALESCE(status, '')) != 'COMPLETED'").fetchone()["cnt"]
        )
        overdue_tasks = int(
            c.execute(
                "SELECT COUNT(*) AS cnt FROM tasks WHERE UPPER(COALESCE(status, '')) != 'COMPLETED' AND due_date < ? AND due_date != ''",
                (today_iso,),
            ).fetchone()["cnt"]
        )
        pending_reviews = int(
            c.execute("SELECT COUNT(*) AS cnt FROM reviews WHERE UPPER(COALESCE(status, '')) = 'PENDING_REVIEW'").fetchone()["cnt"]
        ) + int(
            c.execute("SELECT COUNT(*) AS cnt FROM approval_queue WHERE status = 'Pending CA Approval'").fetchone()["cnt"]
        )
        activity_events = int(c.execute("SELECT COUNT(*) AS cnt FROM activity_logs").fetchone()["cnt"])
        trained_rules = int(c.execute("SELECT COUNT(*) AS cnt FROM jarvis_knowledge").fetchone()["cnt"])
        return {
            "active_clients": active_clients,
            "documents": documents,
            "reconciliation_runs": recon_runs,
            "open_findings": open_findings,
            "open_tasks": open_tasks,
            "overdue_tasks": overdue_tasks,
            "pending_reviews": pending_reviews,
            "activity_events": activity_events,
            "trained_rules": trained_rules,
            "server_time_utc": now_iso,
            "server_time_ist": now_ist,
            "server_date": today_iso,
        }
