import type { ReviewData } from '@/lib/reviewData';

export type DocStatus =
  | 'Received'
  | 'Parsed'
  | 'Missing'
  | 'Duplicate'
  | 'Needs Review'
  | 'Processing Unavailable';

export type DocCategory =
  | 'Purchase Register'
  | 'Sales Register'
  | 'GSTR-2B Export'
  | 'GSTR-1'
  | 'Bank Statements'
  | 'Purchase Invoices'
  | 'Sales Invoices'
  | 'Other Supporting Documents';

export const DOC_CATEGORIES: DocCategory[] = [
  'Purchase Register',
  'Sales Register',
  'GSTR-2B Export',
  'GSTR-1',
  'Bank Statements',
  'Purchase Invoices',
  'Sales Invoices',
  'Other Supporting Documents',
];

export interface Client {
  id: string;
  name: string;
  businessType: string;
  gstin: string;
  engagementType: string;
  staff: string;
  status: 'Active' | 'Onboarding' | 'Archived';
  contactEmail: string;
  contactPhone: string;
  city: string;
  createdAt: string;
}

export interface UploadedDoc {
  id: string;
  clientId: string;
  period: string;
  category: DocCategory;
  fileName: string;
  fileSize: number;
  status: DocStatus;
  hash?: string;
  addedAt: string;
  note?: string;
  parsedRows?: number;
}

export interface PurchaseRecord {
  invoiceId: string;
  supplier: string;
  supplierGstin: string;
  taxable: number; // paise
  source?: string;
  sourceRow?: number;
}

export interface Gstr2bRecord {
  invoiceId: string;
  supplier: string;
  supplierGstin: string;
  taxable: number; // paise
  source?: string;
  sourceRow?: number;
}

export type ReconStatus =
  | 'Matched'
  | 'Value Mismatch'
  | 'Missing in GSTR-2B'
  | 'Missing in Purchase Register'
  | 'Duplicate'
  | 'Invalid Record';

export interface ReconException {
  id: string;
  invoiceId: string;
  supplier: string;
  supplierGstin: string;
  booksValue: number | null; // paise
  gstr2bValue: number | null; // paise
  difference: number; // paise (books - 2b)
  status: ReconStatus;
  reason: string;
  recommendedAction: string;
  sourceBooks?: string;
  sourceRowsBooks?: number[];
  sourceRows2b?: number[];
  findingId?: string;
  sourceRowBooks?: number;
  source2b?: string;
  sourceRow2b?: number;
}

export interface ReconResult {
  runId?: string;
  reviewData?: ReviewData;
  clientId: string;
  period: string;
  ranAt: string;
  rows: ReconException[];
  totals: {
    booksTotal: number;
    gstr2bTotal: number;
    matched: number;
    mismatches: number;
    missingIn2b: number;
    missingInBooks: number;
    duplicates: number;
    invalid: number;
  };
}

export type AuditSeverity = 'High' | 'Medium' | 'Low';

export interface AuditFinding {
  id: string;
  check: string;
  severity: AuditSeverity;
  sourceRecord: string;
  explanation: string;
  evidence: string;
  recommendedAction: string;
  reviewStatus: 'Open' | 'Approved' | 'Rejected' | 'Investigating';
}

export type TaskStatus = 'To Do' | 'In Progress' | 'Awaiting Client' | 'CA Review' | 'Completed';
export type TaskPriority = 'High' | 'Medium' | 'Low';

export interface Task {
  id: string;
  title: string;
  clientId: string | null;
  description: string;
  priority: TaskPriority;
  assignee: string;
  dueDate: string;
  status: TaskStatus;
  findingKey?: string;
  createdAt: string;
}

export type ReviewStatus = 'Pending' | 'Approved' | 'Rejected' | 'More Evidence Requested' | 'Returned';

export interface ReviewItem {
  id: string;
  clientId: string;
  finding: string;
  evidence: string;
  recommendation: string;
  proposedAction: string;
  status: ReviewStatus;
  reviewerComment: string;
  updatedAt: string;
  findingKey?: string;
}

export interface ActivityEvent {
  id: string;
  at: string;
  kind: 'upload' | 'check' | 'approval' | 'task' | 'client' | 'note';
  message: string;
  clientId?: string | null;
}

export interface CalendarEvent {
  id: string;
  date: string; // yyyy-MM-dd
  title: string;
  clientId: string | null;
  kind: 'Internal Deadline' | 'Task Due';
  reminder: 'None' | '1 day before' | '3 days before' | '1 week before';
  taskId?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  at: string;
  evidence?: { label: string; kind: 'gst' | 'audit' | 'doc' | 'task'; refId?: string }[];
  citations?: { source: string; document_type?: string; provision?: string; url?: string }[];
  source?: string;
}

export interface Conversation {
  id: string;
  title: string;
  clientId: string | null;
  period: string;
  mode: 'Client Records' | 'Regulatory Research' | 'Document Analysis' | 'General CA Assistance';
  messages: ChatMessage[];
  createdAt: string;
}

export const FINANCIAL_YEARS = ['2025-26', '2026-27'];
export const TAX_PERIODS = [
  'April', 'May', 'June', 'July', 'August', 'September',
  'October', 'November', 'December', 'January', 'February', 'March',
];

export interface RegulatoryRecord {
  id: string;
  source: string;
  issuingAuthority: string;
  documentType: string;
  title: string;
  referenceNumber: string;
  taxYear: string;
  publicationDate: string;
  effectiveDate: string;
  verificationStatus: string;
  url: string;
  provision: string;
  passage: string;
  caveat?: string;
}

