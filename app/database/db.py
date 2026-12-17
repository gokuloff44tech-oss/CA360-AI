"""SQLite database layer for CA360 AI with strict client/period isolation and atomic transactions."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.config import get_database_url

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = BASE_DIR / "ca360.db"


def get_db_path() -> Path:
    """Resolve SQLite path dynamically from DATABASE_URL or default ca360.db."""
    db_url = get_database_url()
    if db_url.startswith("sqlite:///"):
        raw = db_url.replace("sqlite:///", "", 1)
        p = Path(raw)
        return p if p.is_absolute() else (BASE_DIR / p)
    return DEFAULT_DB_PATH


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
    """Return microsecond-precision UTC timestamp string so sorting is deterministic."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def _norm_period(period: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (period or "").strip().lower())


def _ensure_column(cur: sqlite3.Cursor, table: str, column: str, col_def: str) -> None:
    cols = {row["name"] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db(force_seed: bool = False) -> None:
    """Initialize schema tables, lightweight migrations, and demo seed rows."""
    with get_conn() as conn:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS clients (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                gstin TEXT NOT NULL,
                pan TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                engagement_type TEXT NOT NULL,
                financial_period TEXT NOT NULL,
                tax_year TEXT NOT NULL,
                readiness_score INTEGER NOT NULL,
                next_deadline TEXT NOT NULL,
                filing_type TEXT NOT NULL,
                status TEXT NOT NULL,
                required_docs_json TEXT NOT NULL,
                pending_docs_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                period TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                file_size_bytes INTEGER NOT NULL,
                extracted_json TEXT NOT NULL,
                flags_json TEXT NOT NULL,
                status TEXT NOT NULL,
                uploaded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reconciliation_runs (
                id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                period TEXT NOT NULL,
                total_records INTEGER NOT NULL,
                matched_count INTEGER NOT NULL,
                exception_count INTEGER NOT NULL,
                books_total REAL NOT NULL,
                gstr2b_total REAL NOT NULL,
                variance REAL NOT NULL,
                rows_json TEXT NOT NULL,
                draft_action TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS approval_queue (
                id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                client_name TEXT NOT NULL,
                action_type TEXT NOT NULL,
                priority TEXT NOT NULL,
                channel TEXT NOT NULL,
                source_agent TEXT NOT NULL,
                draft_content TEXT NOT NULL,
                evidence_ref TEXT NOT NULL,
                status TEXT NOT NULL,
                dedup_key TEXT,
                reviewed_by TEXT,
                reviewed_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                assignee TEXT NOT NULL,
                due_date TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                source_agent TEXT NOT NULL,
                dedup_key TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id TEXT NOT NULL,
                agent_name TEXT NOT NULL,
                action TEXT NOT NULL,
                permission_check TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        _ensure_column(cur, "approval_queue", "dedup_key", "TEXT")
        _ensure_column(cur, "tasks", "dedup_key", "TEXT")

        existing = cur.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        if existing == 0 or force_seed:
            if force_seed:
                for tbl in ("documents", "reconciliation_runs", "approval_queue", "tasks", "audit_logs", "app_state", "clients"):
                    cur.execute(f"DELETE FROM {tbl}")
            _seed_initial_data(cur)


def ensure_initialized() -> None:
    """Fast initialization check that ensures tables and seed data exist."""
    db_path = get_db_path()
    if not db_path.exists():
        init_db()
        return
    with get_conn() as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='clients'"
        ).fetchone()
        if not row:
            init_db()
            return
        count = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        if count == 0:
            init_db()


def _seed_initial_data(cur: sqlite3.Cursor) -> None:
    ts = now_str()
    clients = [
        {
            "id": "c1",
            "name": "Sri Murugan Textiles Pvt Ltd",
            "gstin": "33AABCS1429B1Z5",
            "pan": "AABCS1429B",
            "entity_type": "Private Limited",
            "engagement_type": "GST Monthly Compliance",
            "financial_period": "Nov 2026",
            "tax_year": "TY 2026-27",
            "readiness_score": 72,
            "next_deadline": "2026-12-20",
            "filing_type": "GSTR-3B (Nov 2026)",
            "status": "Action Needed",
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
            "gstin": "33AAACR5055K1Z2",
            "pan": "AAACR5055K",
            "entity_type": "Partnership Firm",
            "engagement_type": "GST & TDS Retainer",
            "financial_period": "Nov 2026",
            "tax_year": "TY 2026-27",
            "readiness_score": 96,
            "next_deadline": "2026-12-20",
            "filing_type": "GSTR-3B (Nov 2026)",
            "status": "Ready for CA Review",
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
            "gstin": "29AADFA8812M1Z9",
            "pan": "AADFA8812M",
            "entity_type": "LLP",
            "engagement_type": "Income Tax & Audit",
            "financial_period": "FY 2025-26",
            "tax_year": "FY 2025-26",
            "readiness_score": 58,
            "next_deadline": "2026-12-31",
            "filing_type": "Belated ITR / Audit",
            "status": "Critical Delay",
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
            "gstin": "33AABCG9921L1Z1",
            "pan": "AABCG9921L",
            "entity_type": "Proprietorship",
            "engagement_type": "TDS & Export GST",
            "financial_period": "Dec 2026",
            "tax_year": "TY 2026-27",
            "readiness_score": 81,
            "next_deadline": "2027-01-07",
            "filing_type": "TDS Payment (Dec 2026)",
            "status": "In Progress",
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
                id, name, gstin, pan, entity_type, engagement_type,
                financial_period, tax_year, readiness_score, next_deadline,
                filing_type, status, required_docs_json, pending_docs_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                c["id"],
                c["name"],
                c["gstin"],
                c["pan"],
                c["entity_type"],
                c["engagement_type"],
                c["financial_period"],
                c["tax_year"],
                c["readiness_score"],
                c["next_deadline"],
                c["filing_type"],
                c["status"],
                json.dumps(c["required_docs"]),
                json.dumps(c["pending_docs"]),
                ts,
            ),
        )

    cur.execute("INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)", ("active_client_id", "c1"))

    seeded_docs = [
        {
            "id": "doc-c1-pr",
            "client_id": "c1",
            "filename": "purchase_register_nov2026.csv",
            "doc_type": "purchase_register",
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
                id, client_id, filename, doc_type, period, file_hash,
                file_size_bytes, extracted_json, flags_json, status, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d["id"],
                d["client_id"],
                d["filename"],
                d["doc_type"],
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
            id, client_id, period, total_records, matched_count, exception_count,
            books_total, gstr2b_total, variance, rows_json, draft_action, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            "Request missing invoice evidence (INV-003) and review the ₹500 difference (INV-002) before CA approval.",
            ts,
        ),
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

    tasks = [
        {
            "id": "t1",
            "client_id": "c1",
            "title": "Verify ₹500 difference on INV-002 (Lakshmi Dyeing Works)",
            "assignee": "Audit Article — Priya S",
            "due_date": "2026-12-18",
            "priority": "High",
            "status": "Open",
            "source_agent": "Finance & Readiness Agent",
        },
        {
            "id": "t2",
            "client_id": "c1",
            "title": "Collect missing GSTR-2B supplier proof for INV-003 (₹5,000)",
            "assignee": "Client Coordinator — Karthik R",
            "due_date": "2026-12-18",
            "priority": "High",
            "status": "Awaiting Approval",
            "source_agent": "Workflow & Report Agent",
        },
        {
            "id": "t3",
            "client_id": "c3",
            "title": "Reconcile Form 26AS & AIS before 31 Dec belated ITR deadline",
            "assignee": "Senior Tax Associate — Meena V",
            "due_date": "2026-12-24",
            "priority": "Critical",
            "status": "Open",
            "source_agent": "Regulatory Research Agent",
        },
    ]

    for t in tasks:
        dedup = f"{t['client_id']}|{t['title'].strip().lower()}|{t['due_date']}"
        cur.execute(
            """
            INSERT INTO tasks (
                id, client_id, title, assignee, due_date, priority, status, source_agent, dedup_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                t["id"],
                t["client_id"],
                t["title"],
                t["assignee"],
                t["due_date"],
                t["priority"],
                t["status"],
                t["source_agent"],
                dedup,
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
            """
            INSERT INTO audit_logs (client_id, agent_name, action, permission_check, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (cid, agent, act, perm, det, ts),
        )


def _row_to_client(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "gstin": row["gstin"],
        "pan": row["pan"],
        "entity_type": row["entity_type"],
        "engagement_type": row["engagement_type"],
        "financial_period": row["financial_period"],
        "tax_year": row["tax_year"],
        "readiness_score": row["readiness_score"],
        "next_deadline": row["next_deadline"],
        "filing_type": row["filing_type"],
        "status": row["status"],
        "required_docs": json.loads(row["required_docs_json"]),
        "pending_docs": json.loads(row["pending_docs_json"]),
        "updated_at": row["updated_at"],
    }


def list_clients(conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        rows = c.execute("SELECT * FROM clients ORDER BY id").fetchall()
        return [_row_to_client(r) for r in rows]


def get_client(client_id: str, conn: Optional[sqlite3.Connection] = None) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
        return _row_to_client(row) if row else None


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
            clauses.append("LOWER(TRIM(period)) = ?")
            params.append(_norm_period(period))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = c.execute(f"SELECT * FROM documents {where} ORDER BY uploaded_at DESC, rowid DESC", params).fetchall()
        return [
            {
                "id": r["id"],
                "client_id": r["client_id"],
                "filename": r["filename"],
                "doc_type": r["doc_type"],
                "period": r["period"],
                "file_hash": r["file_hash"],
                "file_size_bytes": r["file_size_bytes"],
                "extracted": json.loads(r["extracted_json"]),
                "flags": json.loads(r["flags_json"]),
                "status": r["status"],
                "uploaded_at": r["uploaded_at"],
            }
            for r in rows
        ]


def save_document(doc: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    uploaded_at = doc.get("uploaded_at", now_str())
    saved = {**doc, "uploaded_at": uploaded_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO documents (
                id, client_id, filename, doc_type, period, file_hash,
                file_size_bytes, extracted_json, flags_json, status, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved["filename"],
                saved["doc_type"],
                saved["period"],
                saved["file_hash"],
                saved["file_size_bytes"],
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
        if not row:
            return None
        return {
            "id": row["id"],
            "client_id": row["client_id"],
            "filename": row["filename"],
            "doc_type": row["doc_type"],
            "period": row["period"],
            "file_hash": row["file_hash"],
            "file_size_bytes": row["file_size_bytes"],
            "extracted": json.loads(row["extracted_json"]),
            "flags": json.loads(row["flags_json"]),
            "status": row["status"],
            "uploaded_at": row["uploaded_at"],
        }


def save_reconciliation_run(run: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    created_at = run.get("created_at", now_str())
    saved = {**run, "created_at": created_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO reconciliation_runs (
                id, client_id, period, total_records, matched_count, exception_count,
                books_total, gstr2b_total, variance, rows_json, draft_action, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved["period"],
                saved["total_records"],
                saved["matched_count"],
                saved["exception_count"],
                saved["books_total"],
                saved["gstr2b_total"],
                saved["variance"],
                json.dumps(saved["rows"]),
                saved["draft_action"],
                created_at,
            ),
        )
    return saved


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
        return [
            {
                "id": r["id"],
                "client_id": r["client_id"],
                "period": r["period"],
                "total_records": r["total_records"],
                "matched_count": r["matched_count"],
                "exception_count": r["exception_count"],
                "books_total": r["books_total"],
                "gstr2b_total": r["gstr2b_total"],
                "variance": r["variance"],
                "rows": json.loads(r["rows_json"]),
                "draft_action": r["draft_action"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]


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
    """Create a Pending CA Approval item or reuse an identical active pending item."""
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
    """Resolve prior pending GST reconciliation approvals when 0 exceptions remain."""
    ts = now_str()
    norm_p = _norm_period(period)
    with _use_conn(conn) as c:
        pending = c.execute(
            """
            SELECT id, action_type, evidence_ref FROM approval_queue
            WHERE client_id = ? AND status = 'Pending CA Approval'
            """,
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
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM approval_queue WHERE id = ?", (approval_id,)).fetchone()
        if not row:
            return None
        new_content = edited_content if edited_content is not None else row["draft_content"]
        if decision == "approved":
            new_status = "Approved & Sent"
        elif decision == "request_evidence":
            new_status = "Evidence Requested"
        else:
            new_status = "Rejected"
        ts = now_str()
        c.execute(
            """
            UPDATE approval_queue
            SET draft_content = ?, status = ?, reviewed_by = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (new_content, new_status, reviewer, ts, approval_id),
        )
        updated = c.execute("SELECT * FROM approval_queue WHERE id = ?", (approval_id,)).fetchone()
        return dict(updated)


def list_tasks(client_id: Optional[str] = None, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute(
                "SELECT * FROM tasks WHERE client_id = ? ORDER BY created_at DESC, rowid DESC",
                (client_id,),
            ).fetchall()
        else:
            rows = c.execute("SELECT * FROM tasks ORDER BY created_at DESC, rowid DESC").fetchall()
        return [dict(r) for r in rows]


def create_task(task: Dict[str, Any], conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    created_at = task.get("created_at", now_str())
    dedup_key = task.get("dedup_key") or f"{task['client_id']}|{task['title'].strip().lower()}|{task.get('due_date', '2026-12-20')}"
    saved = {**task, "dedup_key": dedup_key, "created_at": created_at}
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT OR REPLACE INTO tasks (
                id, client_id, title, assignee, due_date, priority, status, source_agent, dedup_key, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                saved["id"],
                saved["client_id"],
                saved["title"],
                saved.get("assignee", "Audit Staff"),
                saved.get("due_date", "2026-12-20"),
                saved.get("priority", "High"),
                saved.get("status", "Open"),
                saved.get("source_agent", "Workflow & Report Agent"),
                dedup_key,
                created_at,
            ),
        )
    return saved


def create_task_idempotent(
    task: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Create a task or return existing open task with the same client, title, and due_date."""
    dedup_key = f"{task['client_id']}|{task['title'].strip().lower()}|{task.get('due_date', '2026-12-20')}"
    with _use_conn(conn) as c:
        existing = c.execute(
            """
            SELECT * FROM tasks
            WHERE client_id = ? AND dedup_key = ? AND status != 'Completed'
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
    with _use_conn(conn) as c:
        row = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            return None
        c.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
        updated = c.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(updated)


def add_audit_log(
    client_id: str,
    agent_name: str,
    action: str,
    permission_check: str = "PASSED (Client-Isolated)",
    detail: str = "",
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    with _use_conn(conn) as c:
        c.execute(
            """
            INSERT INTO audit_logs (client_id, agent_name, action, permission_check, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (client_id, agent_name, action, permission_check, detail, now_str()),
        )


def list_audit_logs(
    client_id: Optional[str] = None,
    limit: int = 30,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    with _use_conn(conn) as c:
        if client_id:
            rows = c.execute(
                "SELECT * FROM audit_logs WHERE client_id = ? ORDER BY id DESC LIMIT ?",
                (client_id, limit),
            ).fetchall()
        else:
            rows = c.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def update_client_readiness(
    client_id: str,
    readiness_score: int,
    status: str,
    pending_docs: List[str],
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    with _use_conn(conn) as c:
        c.execute(
            """
            UPDATE clients
            SET readiness_score = ?, status = ?, pending_docs_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (readiness_score, status, json.dumps(pending_docs), now_str(), client_id),
        )
        return get_client(client_id, conn=c)


def _doc_satisfies_requirement(req: str, docs: List[Dict[str, Any]], latest_rec: Optional[Dict[str, Any]]) -> bool:
    req_l = req.lower()
    if "purchase register" in req_l and any(d["doc_type"] == "purchase_register" and d["status"] != "Error" for d in docs):
        return True
    if "gstr-2b" in req_l and any(d["doc_type"] == "gstr2b_export" and d["status"] != "Error" for d in docs):
        return True
    if "missing invoice evidence" in req_l or "inv-" in req_l:
        if latest_rec and latest_rec.get("exception_count", 1) == 0:
            return True
        inv_match = re.search(r"inv[-_]?\d+", req_l)
        if inv_match:
            token = inv_match.group(0).replace("-", "").upper()
            for d in docs:
                invs = [re.sub(r"[\s\-_/]", "", i.upper()) for i in d.get("extracted", {}).get("invoices", [])]
                if token in invs and d["doc_type"] in ("gst_invoice", "gstr2b_export", "financial_record"):
                    return True
        return False

    keywords = [w for w in re.findall(r"[a-z0-9]+", req_l) if len(w) >= 3 and w not in ("nov", "dec", "2026", "2025", "the", "and")]
    for d in docs:
        if d["status"] == "Error":
            continue
        haystack = f"{d['filename']} {d['doc_type']} {d.get('extracted', {}).get('raw_preview', '')}".lower()
        if keywords and any(k in haystack for k in keywords):
            return True
    return False


def recompute_client_status(
    client_id: str,
    period: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Recalculate pending_docs, readiness_score, and client status for the client's active period."""
    with _use_conn(conn) as c:
        client = get_client(client_id, conn=c)
        if not client:
            return None
        if period and _norm_period(period) != _norm_period(client["financial_period"]):
            return client
        target_period = client["financial_period"]
        docs = list_documents(client_id=client_id, period=target_period, conn=c)
        recs = list_reconciliation_runs(client_id=client_id, period=target_period, conn=c)
        latest_rec = recs[0] if recs else None

        required = client["required_docs"]
        pending = [req for req in required if not _doc_satisfies_requirement(req, docs, latest_rec)]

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
