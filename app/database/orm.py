"""SQLAlchemy 2.x ORM schema defining all 12 core CA360 AI tables plus legacy compatibility tables."""

from __future__ import annotations

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ClientORM(Base):
    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    business_type: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    state: Mapped[str] = mapped_column(String(128), nullable=False, default="Tamil Nadu")
    gstin: Mapped[str] = mapped_column(String(64), nullable=False)
    pan: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    entity_type: Mapped[str] = mapped_column(String(128), nullable=False, default="Private Limited")
    engagement_type: Mapped[str] = mapped_column(String(128), nullable=False, default="GST Compliance")
    staff: Mapped[str] = mapped_column(String(128), nullable=False, default="Priya Raghavan")
    financial_period: Mapped[str] = mapped_column(String(64), nullable=False, default="2026-11")
    tax_year: Mapped[str] = mapped_column(String(64), nullable=False, default="TY 2026-27")
    financial_year: Mapped[str] = mapped_column(String(64), nullable=False, default="2026-27")
    readiness_score: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    next_deadline: Mapped[str] = mapped_column(String(64), nullable=False, default="2026-12-20")
    filing_type: Mapped[str] = mapped_column(String(128), nullable=False, default="GSTR-3B")
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="Active")
    contact_email: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    required_docs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    pending_docs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)
    archived_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class DocumentORM(Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_client_period", "client_id", "period"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    doc_type: Mapped[str] = mapped_column(String(64), nullable=False)
    document_category: Mapped[str] = mapped_column(String(64), nullable=False, default="SUPPORTING_DOCUMENT")
    financial_year: Mapped[str] = mapped_column(String(64), nullable=False, default="2026-27")
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    parse_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_json: Mapped[str] = mapped_column(Text, nullable=False)
    flags_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_at: Mapped[str] = mapped_column(String(64), nullable=False)


class InvoiceORM(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_client_period", "client_id", "period"),
        Index("ix_invoices_matching", "client_id", "period", "supplier_id", "normalized_invoice_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(64), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(64), nullable=False, default="2026-27")
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    worksheet_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    original_invoice_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    normalized_invoice_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    supplier_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    supplier_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    supplier_gstin: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    invoice_date: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    taxable_value_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cgst_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sgst_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    igst_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_amount_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    invoice_type: Mapped[str] = mapped_column(String(64), nullable=False, default="PURCHASE")
    validation_errors_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ReconciliationRunORM(Base):
    __tablename__ = "reconciliation_runs"
    __table_args__ = (Index("ix_recon_client_period", "client_id", "period"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(64), nullable=False, default="2026-27")
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    purchase_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gstr2b_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_records: Mapped[int] = mapped_column(Integer, nullable=False)
    matched_count: Mapped[int] = mapped_column(Integer, nullable=False)
    exception_count: Mapped[int] = mapped_column(Integer, nullable=False)
    books_total: Mapped[float] = mapped_column(Float, nullable=False)
    gstr2b_total: Mapped[float] = mapped_column(Float, nullable=False)
    variance: Mapped[float] = mapped_column(Float, nullable=False)
    rows_json: Mapped[str] = mapped_column(Text, nullable=False)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    draft_action: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class FindingORM(Base):
    __tablename__ = "findings"
    __table_args__ = (Index("ix_findings_client_period", "client_id", "period"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    reconciliation_run_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("reconciliation_runs.id", ondelete="CASCADE"), nullable=True
    )
    document_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    invoice_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    source_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_value: Mapped[str | None] = mapped_column(String(128), nullable=True)
    compared_value: Mapped[str | None] = mapped_column(String(128), nullable=True)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    review_status: Mapped[str] = mapped_column(String(64), nullable=False, default="OPEN")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class DocumentRequirementORM(Base):
    __tablename__ = "document_requirements"
    __table_args__ = (Index("ix_docreq_client_period", "client_id", "period"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="MISSING")
    matched_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class TaskORM(Base):
    __tablename__ = "tasks"
    __table_args__ = (Index("ix_tasks_client", "client_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    assignee: Mapped[str] = mapped_column(String(128), nullable=False)
    due_date: Mapped[str] = mapped_column(String(64), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    source_agent: Mapped[str] = mapped_column(String(128), nullable=False)
    related_finding_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    related_document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dedup_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False, default="")


class ReviewORM(Base):
    __tablename__ = "reviews"
    __table_args__ = (Index("ix_reviews_client_period", "client_id", "period"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    finding_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(128), nullable=False)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_action: Mapped[str] = mapped_column(Text, nullable=False)
    draft_content: Mapped[str] = mapped_column(Text, nullable=False)
    reviewer_comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="PENDING_REVIEW")
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ReviewDecisionORM(Base):
    __tablename__ = "review_decisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    review_id: Mapped[str] = mapped_column(String(64), ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(64), nullable=False)
    new_status: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(128), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ActivityLogORM(Base):
    __tablename__ = "activity_logs"
    __table_args__ = (Index("ix_activity_client", "client_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_identifier: Mapped[str] = mapped_column(String(128), nullable=False)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(255), nullable=False)
    related_record_id: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    outcome: Mapped[str] = mapped_column(String(128), nullable=False, default="SUCCESS")


class RegulatorySourceORM(Base):
    __tablename__ = "regulatory_sources"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    document_type: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    reference_number: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    jurisdiction: Mapped[str] = mapped_column(String(128), nullable=False, default="India")
    tax_year: Mapped[str] = mapped_column(String(64), nullable=False)
    aliases_tax_year_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    publication_date: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_date: Mapped[str] = mapped_column(String(64), nullable=False)
    effective_to: Mapped[str | None] = mapped_column(String(64), nullable=True)
    applicable_period: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    verification_status: Mapped[str] = mapped_column(String(64), nullable=False, default="VERIFIED_OFFICIAL_SOURCE")
    document_version: Mapped[str] = mapped_column(String(64), nullable=False, default="1.0")
    affected_workflow: Mapped[str] = mapped_column(String(255), nullable=False, default="General Compliance")
    impacted_clients: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    provision: Mapped[str] = mapped_column(String(255), nullable=False)
    keywords_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    passage: Mapped[str] = mapped_column(Text, nullable=False)
    caveat: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str] = mapped_column(String(500), nullable=False)


class ReportRecordORM(Base):
    __tablename__ = "report_records"
    __table_args__ = (Index("ix_reports_client_period", "client_id", "period"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    report_type: Mapped[str] = mapped_column(String(64), nullable=False)
    period: Mapped[str] = mapped_column(String(64), nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    file_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class ApprovalQueueORM(Base):
    __tablename__ = "approval_queue"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    client_name: Mapped[str] = mapped_column(String(255), nullable=False)
    action_type: Mapped[str] = mapped_column(String(128), nullable=False)
    priority: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(64), nullable=False)
    source_agent: Mapped[str] = mapped_column(String(128), nullable=False)
    draft_content: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    dedup_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AuditLogORM(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_name: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(255), nullable=False)
    permission_check: Mapped[str] = mapped_column(String(128), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)


class AppStateORM(Base):
    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class JarvisKnowledgeORM(Base):
    __tablename__ = "jarvis_knowledge"
    __table_args__ = (Index("ix_jarvis_knowledge_scope_client", "scope", "client_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="firm")
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="sop")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    keywords_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="Partner CA")
    created_at: Mapped[str] = mapped_column(String(64), nullable=False)
