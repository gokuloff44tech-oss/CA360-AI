import type {
  ActivityEvent,
  AuditFinding,
  Client,
  DocCategory,
  DocStatus,
  ReconException,
  ReconResult,
  ReconStatus,
  RegulatoryRecord,
  ReviewItem,
  ReviewStatus,
  Task,
  TaskPriority,
  TaskStatus,
  UploadedDoc,
} from '@/types';
import { API_BASE, apiCall, isDemoMode } from '@/lib/service';
import { readReview, type ReviewData } from '@/lib/reviewData';

const MONTH_TO_NUM: Record<string, string> = {
  january: '01',
  february: '02',
  march: '03',
  april: '04',
  may: '05',
  june: '06',
  july: '07',
  august: '08',
  september: '09',
  october: '10',
  november: '11',
  december: '12',
};

function dbTime(value: unknown) {
  const t = String(value ?? new Date().toISOString());
  return /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(t) ? t.replace(' ', 'T') + 'Z' : t;
}

export function displayPeriod(value: string) {
  if (!/^\d{4}-\d{2}$/.test(value)) return value;
  const [year, month] = value.split('-').map(Number);
  const fy = month < 4 ? year - 1 : year;
  const name = new Date(year, month - 1, 1).toLocaleDateString('en-IN', {month:'long'});
  return `${name} ${year} (FY ${fy}-${String(fy + 1).slice(-2)})`;
}

export function toBackendPeriod(monthName: string, financialYear: string): string {
  const m = MONTH_TO_NUM[monthName.trim().toLowerCase()];
  if (!m) return `${monthName} ${financialYear}`;
  const startYear = Number.parseInt((financialYear || '2026-27').slice(0, 4), 10) || 2026;
  const calYear = ['01', '02', '03'].includes(m) ? startYear + 1 : startYear;
  return `${calYear}-${m}`;
}

export const CATEGORY_TO_BACKEND: Record<DocCategory, string> = {
  'Purchase Register': 'PURCHASE_REGISTER',
  'Sales Register': 'SALES_REGISTER',
  'GSTR-2B Export': 'GSTR_2B',
  'GSTR-1': 'GSTR_1',
  'Bank Statements': 'BANK_STATEMENT',
  'Purchase Invoices': 'PURCHASE_INVOICE',
  'Sales Invoices': 'SALES_INVOICE',
  'Other Supporting Documents': 'SUPPORTING_DOCUMENT',
};

const BACKEND_CATEGORY_TO_FRONTEND: Record<string, DocCategory> = {
  PURCHASE_REGISTER: 'Purchase Register',
  purchase_register: 'Purchase Register',
  SALES_REGISTER: 'Sales Register',
  GSTR_2B: 'GSTR-2B Export',
  gstr2b_export: 'GSTR-2B Export',
  GSTR_1: 'GSTR-1',
  BANK_STATEMENT: 'Bank Statements',
  bank_statement: 'Bank Statements',
  PURCHASE_INVOICE: 'Purchase Invoices',
  gst_invoice: 'Purchase Invoices',
  SALES_INVOICE: 'Sales Invoices',
  SUPPORTING_DOCUMENT: 'Other Supporting Documents',
  financial_record: 'Other Supporting Documents',
};

export const TASK_STATUS_TO_BACKEND: Record<TaskStatus, string> = {
  'To Do': 'Open',
  'In Progress': 'In Progress',
  'Awaiting Client': 'AWAITING_CLIENT',
  'CA Review': 'Awaiting Approval',
  Completed: 'Completed',
};

export function mapTaskStatusFromBackend(raw?: string): TaskStatus {
  const s = (raw ?? '').trim().toUpperCase();
  if (s === 'COMPLETED') return 'Completed';
  if (s === 'IN PROGRESS' || s === 'IN_PROGRESS') return 'In Progress';
  if (s === 'AWAITING CLIENT' || s === 'AWAITING_CLIENT') return 'Awaiting Client';
  if (s === 'AWAITING APPROVAL' || s === 'CA REVIEW' || s === 'CA_REVIEW') return 'CA Review';
  return 'To Do';
}

export function mapDocStatusFromBackend(raw?: string, canonical?: string): DocStatus {
  const c = (canonical ?? raw ?? '').toUpperCase();
  if (c === 'DUPLICATE' || c === 'DUPLICATE_FILE') return 'Duplicate';
  if (c === 'PROCESSING_UNAVAILABLE' || c === 'OCR_REQUIRED') return 'Processing Unavailable';
  if (c === 'NEEDS_REVIEW' || c === 'EXCEPTIONS FLAGGED' || c === 'INVALID' || c === 'ERROR') return 'Needs Review';
  if (c === 'PARSED' || c === 'VERIFIED') return 'Parsed';
  return 'Received';
}

export function mapClientFromBackend(raw: Record<string, unknown>): Client {
  const rawStatus = String(raw.status ?? 'Active');
  const status: Client['status'] =
    rawStatus === 'Archived' || rawStatus.toUpperCase() === 'ARCHIVED'
      ? 'Archived'
      : rawStatus === 'Active'
        ? 'Active'
        : 'Onboarding';
  return {
    id: String(raw.id ?? raw.client_id ?? ''),
    name: String(raw.name ?? raw.business_name ?? 'Client'),
    businessType: String(raw.business_type ?? ''),
    gstin: String(raw.gstin ?? raw.synthetic_gst_identifier ?? ''),
    engagementType: String(raw.engagement_type ?? 'GST filing'),
    staff: String(raw.staff ?? raw.assigned_staff ?? 'Priya Raghavan'),
    status,
    contactEmail: String(raw.contact_email ?? ''),
    contactPhone: '',
    city: String(raw.state ?? ''),
    createdAt: String(raw.created_at ?? '').slice(0, 10) || new Date().toISOString().slice(0, 10),
  };
}

export function mapDocFromBackend(raw: Record<string, unknown>, financialYear = '2026-27'): UploadedDoc {
  const docCat = String(raw.document_category ?? raw.doc_type ?? '');
  const extracted = (raw.extracted as Record<string, unknown> | undefined) ?? {};
  const flags = (raw.flags as Array<{ message?: string }> | undefined) ?? [];
  return {
    id: String(raw.id ?? ''),
    clientId: String(raw.client_id ?? 'c1'),
    period: String(raw.financial_year ?? raw.period ?? financialYear),
    category: BACKEND_CATEGORY_TO_FRONTEND[docCat] ?? 'Other Supporting Documents',
    fileName: String(raw.filename ?? 'document'),
    fileSize: Number(raw.file_size_bytes ?? 0),
    status: mapDocStatusFromBackend(String(raw.status ?? ''), raw.canonical_status ? String(raw.canonical_status) : undefined),
    hash: raw.file_hash ? String(raw.file_hash) : undefined,
    addedAt: String(raw.uploaded_at ?? new Date().toISOString()),
    note: flags[0]?.message,
    parsedRows: typeof extracted.row_count === 'number' ? extracted.row_count : undefined,
  };
}

export function mapTaskFromBackend(raw: Record<string, unknown>): Task {
  const prioRaw = String(raw.priority ?? 'Medium').toLowerCase();
  const priority: TaskPriority = prioRaw === 'high' || prioRaw === 'critical' ? 'High' : prioRaw === 'low' ? 'Low' : 'Medium';
  return {
    id: String(raw.id ?? ''),
    title: (String(raw.related_finding_id ?? '').startsWith('f-seed-') ? '[Seed example] ' : '') + String(raw.title ?? ''),
    clientId: raw.client_id ? String(raw.client_id) : null,
    description: String(raw.description ?? ''),
    priority,
    assignee: String(raw.assignee ?? raw.assigned_person ?? 'Priya Raghavan'),
    dueDate: String(raw.due_date ?? '').slice(0, 10),
    status: mapTaskStatusFromBackend(String(raw.status ?? 'Open')),
    findingKey: raw.related_finding_id ? String(raw.related_finding_id) : undefined,
    createdAt: String(raw.created_at ?? new Date().toISOString()),
  };
}

function mapReviewStatusFromBackend(raw?: string): ReviewStatus {
  const s = (raw ?? '').toUpperCase();
  if (s.includes('APPROVED')) return 'Approved';
  if (s.includes('REJECTED')) return 'Rejected';
  if (s.includes('EVIDENCE')) return 'More Evidence Requested';
  if (s.includes('RETURN')) return 'Returned';
  return 'Pending';
}

export function mapReviewFromBackend(raw: Record<string, unknown>): ReviewItem {
  return {
    id: String(raw.id ?? ''),
    clientId: String(raw.client_id ?? 'c1'),
    finding: (raw.id === 'rev-1' ? '[Seed example] ' : '') + String(raw.proposed_action ?? raw.action_type ?? raw.category ?? 'CA Review Item'),
    evidence: String(raw.evidence ?? raw.evidence_ref ?? ''),
    recommendation: String(raw.draft_content ?? ''),
    proposedAction: String(raw.proposed_action ?? raw.action_type ?? ''),
    status: mapReviewStatusFromBackend(String(raw.status ?? '')),
    reviewerComment: String(raw.reviewer_comment ?? raw.reviewer_comments ?? (raw.reviewed_by ? `Reviewed by ${raw.reviewed_by}` : '')),
    updatedAt: dbTime(raw.updated_at ?? raw.reviewed_at ?? raw.created_at ?? new Date().toISOString()),
    findingKey: raw.finding_id ? String(raw.finding_id) : undefined,
  };
}

export function mapActivityFromBackend(raw: Record<string, unknown>): ActivityEvent {
  const action = String(raw.action ?? '');
  const l = action.toLowerCase();
  const kind: ActivityEvent['kind'] = l.includes('upload') || l.includes('document') || l.includes('processed')
    ? 'upload'
    : l.includes('task')
      ? 'task'
      : l.includes('review') || l.includes('approv')
        ? 'approval'
        : l.includes('client')
          ? 'client'
          : 'check';
  return {
    id: String(raw.event_id ?? raw.id ?? Math.random()),
    at: dbTime(raw.timestamp ?? raw.created_at ?? new Date().toISOString()),
    kind,
    message: action,
    clientId: raw.client_id ? String(raw.client_id) : null,
  };
}

export function mapReconFromBackend(
  rec: Record<string, unknown>,
  sourceBooks = 'purchase_register.csv',
  source2b = 'gstr2b.csv',
): ReconResult {
  const rawRows = (rec.rows as Array<Record<string, unknown>> | undefined) ?? [];
  const rawFindings = (rec.findings as Array<Record<string, unknown>> | undefined) ?? [];
  const summary = (rec.summary as Record<string, unknown> | undefined) ?? {};
  const findingByInv = new Map<string, Record<string, unknown>>();
  for (const f of rawFindings) {
    if (f.invoice_id) findingByInv.set(String(f.invoice_id), f);
  }

  let mismatches = 0;
  let missingIn2b = 0;
  let missingInBooks = 0;
  let duplicates = 0;
  let invalid = 0;

  const rows: ReconException[] = rawRows.map((r, idx) => {
    const inv = String(r.invoice_no ?? '');
    const stRaw = String(r.status ?? '');
    let status: ReconStatus = 'Matched';
    if (stRaw.includes('Missing in 2B')) {
      status = 'Missing in GSTR-2B';
      missingIn2b += 1;
    } else if (stRaw.includes('Missing in Books')) {
      status = 'Missing in Purchase Register';
      missingInBooks += 1;
    } else if (stRaw.includes('Duplicate')) {
      status = 'Duplicate';
      duplicates += 1;
    } else if (stRaw.toLowerCase().includes('invalid')) {
      status = 'Invalid Record';
      invalid += 1;
    } else if (stRaw !== 'Matched') {
      status = 'Value Mismatch';
      mismatches += 1;
    }
    const fMatch = r.finding_id
      ? rawFindings.find(f => f.finding_id === r.finding_id)
      : r.finding_id === undefined ? findingByInv.get(inv) : undefined;
    const rowsFor = (value: unknown) => Array.isArray(value) ? value.filter(n => Number.isInteger(n) && n > 0) : [];
    const booksPaise = r.books === null || r.books === undefined ? null : Math.round(Number(r.books) * 100);
    const g2bPaise = r.gstr_2b === null || r.gstr_2b === undefined ? null : Math.round(Number(r.gstr_2b) * 100);
    const diffPaise = Math.round(Number(r.difference ?? 0) * 100);

    return {
      id: String(r.finding_id ?? `${rec.id}-${idx}`),
      findingId: r.finding_id ? String(r.finding_id) : undefined,
      sourceRowsBooks: rowsFor(r.books_rows),
      sourceRows2b: rowsFor(r.gstr2b_rows),
      invoiceId: inv,
      supplier: String(r.supplier ?? ''),
      supplierGstin: String(r.supplier_id ?? ''),
      booksValue: booksPaise,
      gstr2bValue: g2bPaise,
      difference: diffPaise,
      status,
      reason: String(fMatch?.explanation ?? (status === 'Matched' ? 'Books and GSTR-2B match.' : stRaw)),
      recommendedAction: String(
        fMatch?.recommended_action ?? (status === 'Matched' ? 'No action required.' : 'Verify invoice and submit for CA review.'),
      ),
      sourceBooks: String(r.books_file ?? sourceBooks),
      source2b: String(r.gstr2b_file ?? source2b),
    };
  });

  const matched = Number(summary.matched ?? rec.matched_count ?? rows.filter(x => x.status === 'Matched').length);
  const booksTotal = Math.round(Number(summary.purchase_total ?? rec.books_total ?? 0) * 100);
  const gstr2bTotal = Math.round(Number(summary.gstr2b_total ?? rec.gstr2b_total ?? 0) * 100);

  // Old database snapshots may lack canonical findings. Keep the legacy display for them.
  let reviewData: ReviewData | undefined;
  if (typeof rec.client_id === 'string' && typeof rec.period === 'string') {
    try { reviewData = readReview(rec, rec.client_id, rec.period); } catch { /* legacy snapshot */ }
  }
  return {
    runId: typeof (rec.run_id ?? rec.id) === 'string' ? String(rec.run_id ?? rec.id) : undefined,
    reviewData,
    ranAt: String(rec.created_at ?? new Date().toISOString()),
    clientId: String(rec.client_id ?? 'c1'),
    period: displayPeriod(String(rec.period ?? '')),
    rows,
    totals: {
      booksTotal,
      gstr2bTotal,
      matched,
      mismatches: Number(summary.mismatched ?? mismatches),
      missingIn2b: Number(summary.missing_in_2b ?? missingIn2b),
      missingInBooks: Number(summary.missing_in_books ?? missingInBooks),
      duplicates: Number(summary.duplicate_rows ?? duplicates),
      invalid,
    },
  };
}

export function mapAuditFindingFromBackend(raw: Record<string, unknown>, idx: number): AuditFinding {
  const sev = String(raw.severity ?? 'MEDIUM').toUpperCase();
  const rev = String(raw.review_status ?? 'OPEN').toUpperCase();
  return {
    id: String(raw.id ?? raw.finding_id ?? `vf-${idx}`),
    check: String(raw.category ?? 'VERIFICATION_CHECK'),
    severity: sev === 'HIGH' ? 'High' : sev === 'LOW' ? 'Low' : 'Medium',
    sourceRecord: `${raw.invoice_id || 'Row'} (Row ${raw.source_row_number ?? '?'})`,
    explanation: String(raw.explanation ?? ''),
    evidence: raw.original_value ? `Recorded value: ${raw.original_value}` : 'Parsed from uploaded ledger',
    recommendedAction: String(raw.recommended_action ?? 'Review record manually.'),
    reviewStatus: rev === 'APPROVED' ? 'Approved' : rev === 'REJECTED' ? 'Rejected' : 'Open',
  };
}

export function mapRegulationFromBackend(raw: Record<string, unknown>): RegulatoryRecord {
  return {
    id: String(raw.id ?? raw.source_id ?? ''),
    source: String(raw.source ?? ''),
    issuingAuthority: String(raw.issuing_authority ?? raw.source ?? ''),
    documentType: String(raw.document_type ?? ''),
    title: String(raw.title ?? ''),
    referenceNumber: String(raw.reference_number ?? raw.document_type ?? ''),
    taxYear: String(raw.tax_year ?? 'TY 2026-27'),
    publicationDate: String(raw.publication_date ?? raw.issue_date ?? ''),
    effectiveDate: String(raw.effective_date ?? raw.effective_from ?? ''),
    verificationStatus: String(raw.verification_status ?? 'Verified'),
    url: String(raw.official_url ?? raw.url ?? 'https://cbic-gst.gov.in'),
    provision: String(raw.provision ?? ''),
    passage: String(raw.passage ?? ''),
    caveat: raw.caveat ? String(raw.caveat) : undefined,
  };
}

export async function checkBackendHealth(): Promise<boolean> {
  if (isDemoMode()) return false;
  const ctrl = new AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), 20000);
  try {
    const res = await fetch(`${API_BASE}/api/health`, { signal: ctrl.signal });
    return res.ok && res.headers.get('content-type')?.includes('application/json') === true
      && (await res.json()).status === 'ok';
  } catch {
    return false;
  } finally {
    window.clearTimeout(timer);
  }
}

export async function fetchWorkspaceSnapshot() {
  const [dash, clientsResp, docsResp, regResp, statusResp] = await Promise.all([
    apiCall<Record<string, unknown>>('/api/dashboard'),
    apiCall<{ clients?: Array<Record<string, unknown>> }>('/api/clients?include_archived=true'),
    apiCall<{ documents?: Array<Record<string, unknown>> }>('/api/documents'),
    apiCall<{ regulations?: Array<Record<string, unknown>> }>('/api/regulations'),
    apiCall<Record<string, unknown>>('/api/system/status').catch(() => null),
  ]);
  return { dash, clientsResp, docsResp, regResp, statusResp };
}

