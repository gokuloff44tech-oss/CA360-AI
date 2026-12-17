import type {
  AuditFinding, CalendarEvent, Client, PurchaseRecord, Gstr2bRecord, Task,
} from '@/types';

export const STAFF = ['Priya Raghavan', 'Arun Mehta', 'Divya Krishnan', 'Rahul Iyer'];

export const seedClients: Client[] = [
  {
    id: 'c1',
    name: 'Kovai Precision Components Pvt Ltd',
    businessType: 'Precision engineering (manufacturing)',
    gstin: 'DEMO-29KCAA0001',
    engagementType: 'GST + Audit',
    staff: 'Priya Raghavan',
    status: 'Active',
    contactEmail: 'accounts•••@kovaiprecision.demo',
    contactPhone: '+91 9•• ••• 21',
    city: 'Coimbatore',
    createdAt: '2026-01-12',
  },
  {
    id: 'c2',
    name: 'Sri Venkateswara Textiles',
    businessType: 'Textile trading',
    gstin: 'DEMO-33SVT0002',
    engagementType: 'GST filing',
    staff: 'Arun Mehta',
    status: 'Active',
    contactEmail: 'accounts•••@svtextiles.demo',
    contactPhone: '+91 9•• ••• 44',
    city: 'Tiruppur',
    createdAt: '2026-01-20',
  },
  {
    id: 'c3',
    name: 'GreenLeaf Foods',
    businessType: 'Packaged foods (FMCG)',
    gstin: 'DEMO-33GLF0003',
    engagementType: 'GST + TDS',
    staff: 'Divya Krishnan',
    status: 'Active',
    contactEmail: 'finance•••@greenleaf.demo',
    contactPhone: '+91 9•• ••• 87',
    city: 'Chennai',
    createdAt: '2026-02-03',
  },
  {
    id: 'c4',
    name: 'Chennai Digital Solutions',
    businessType: 'IT services & consulting',
    gstin: 'DEMO-33CDS0004',
    engagementType: 'GST filing',
    staff: 'Rahul Iyer',
    status: 'Onboarding',
    contactEmail: 'ops•••@chennaidigital.demo',
    contactPhone: '+91 9•• ••• 02',
    city: 'Chennai',
    createdAt: '2026-02-18',
  },
  {
    id: 'c5',
    name: 'Nilgiri Engineering Works',
    businessType: 'Heavy engineering (works contracts)',
    gstin: 'DEMO-33NEW0005',
    engagementType: 'Audit',
    staff: 'Priya Raghavan',
    status: 'Active',
    contactEmail: 'accounts•••@nilgiriengg.demo',
    contactPhone: '+91 9•• ••• 60',
    city: 'Coimbatore',
    createdAt: '2026-03-01',
  },
];

export const engagementChecklist = [
  'Purchase Register',
  'Sales Register',
  'GSTR-2B Export',
  'GSTR-1',
  'Bank Statements',
  'Purchase Invoices',
] as const;

export const acceptanceStub = 'PapaParse handles header detection, quoted fields and blank-line skipping locally.';

/** Primary hackathon demo case — exact values from the spec. Values in rupees here; store converts to paise. */
export const demoPurchaseRegister: PurchaseRecord[] = [
  { invoiceId: 'INV-001', supplier: 'Supplier A', supplierGstin: 'DEMO-29AAAAA1111', taxable: 1000000, source: 'purchase_register.csv', sourceRow: 2 },
  { invoiceId: 'INV-002', supplier: 'Supplier B', supplierGstin: 'DEMO-29BBBBB2222', taxable: 800000, source: 'purchase_register.csv', sourceRow: 3 },
  { invoiceId: 'INV-003', supplier: 'Supplier C', supplierGstin: 'DEMO-29CCCCC3333', taxable: 500000, source: 'purchase_register.csv', sourceRow: 4 },
];

export const demoGstr2b: Gstr2bRecord[] = [
  { invoiceId: 'INV-001', supplier: 'Supplier A', supplierGstin: 'DEMO-29AAAAA1111', taxable: 1000000, source: 'gstr2b_nov2026.csv', sourceRow: 2 },
  { invoiceId: 'INV-002', supplier: 'Supplier B', supplierGstin: 'DEMO-29BBBBB2222', taxable: 750000, source: 'gstr2b_nov2026.csv', sourceRow: 3 },
];

/** Secondary synthetic audit dataset — includes one duplicate and one incomplete record. Values in rupees. */
export const auditDatasetRupees = [12850, 12850, 6423, 2150, 9974, 5823];

export const auditDataset: PurchaseRecord[] = [
  { invoiceId: 'APL-1041', supplier: 'Aparna Polymers LLP', supplierGstin: 'DEMO-29APLL0007', taxable: 1285000, source: 'audit_dataset.csv', sourceRow: 2 },
  { invoiceId: 'APL-1041', supplier: 'Aparna Polymers LLP', supplierGstin: 'DEMO-29APLL0007', taxable: 1285000, source: 'audit_dataset.csv', sourceRow: 3 },
  { invoiceId: 'SSM-0872', supplier: 'Sri Sai Metals', supplierGstin: 'DEMO-29SSME0009', taxable: 642300, source: 'audit_dataset.csv', sourceRow: 4 },
  { invoiceId: '', supplier: 'Veejay Fasteners', supplierGstin: 'DEMO-29VJFA0012', taxable: 215000, source: 'audit_dataset.csv', sourceRow: 5 },
  { invoiceId: 'RTN-3301', supplier: 'Rathi Toolings', supplierGstin: 'DEMO-29RTOL0014', taxable: 997400, source: 'audit_dataset.csv', sourceRow: 6 },
  { invoiceId: 'SSM-0873', supplier: 'Sri Sai Metals', supplierGstin: 'DEMO-29SSME0009', taxable: 582300, source: 'audit_dataset.csv', sourceRow: 7 },
];

export const seedTasks: Task[] = [
  {
    id: 't1',
    title: 'Collect November purchase invoices',
    clientId: 'c1',
    description: 'Purchase invoices for INV-001 to INV-003 evidence pack.',
    priority: 'High',
    assignee: 'Priya Raghavan',
    dueDate: '2026-12-20',
    status: 'To Do',
    createdAt: '2026-12-10',
  },
  {
    id: 't2',
    title: 'Upload GSTR-1 for November',
    clientId: 'c2',
    description: 'Awaiting client portal export.',
    priority: 'Medium',
    assignee: 'Arun Mehta',
    dueDate: '2026-12-22',
    status: 'Awaiting Client',
    createdAt: '2026-12-08',
  },
  {
    id: 't3',
    title: 'Verify TDS challan mapping',
    clientId: 'c3',
    description: 'Map Q3 challans to deductee rows.',
    priority: 'Medium',
    assignee: 'Divya Krishnan',
    dueDate: '2026-12-28',
    status: 'In Progress',
    createdAt: '2026-12-05',
  },
  {
    id: 't4',
    title: 'Finalise audit working papers',
    clientId: 'c5',
    description: 'Compile verification checklist for FY review.',
    priority: 'Low',
    assignee: 'Priya Raghavan',
    dueDate: '2027-01-10',
    status: 'CA Review',
    createdAt: '2026-11-28',
  },
  {
    id: 't5',
    title: 'Reconcile bank statement — November',
    clientId: 'c4',
    description: 'Onboarding: first bank reconciliation.',
    priority: 'Low',
    assignee: 'Rahul Iyer',
    dueDate: '2026-12-15',
    status: 'Completed',
    createdAt: '2026-11-30',
  },
];

export const seedCalendar: CalendarEvent[] = [
  { id: 'cal1', date: '2026-12-20', title: 'Internal: evidence pack for Kovai GST review', clientId: 'c1', kind: 'Internal Deadline', reminder: '1 day before' },
  { id: 'cal2', date: '2026-12-22', title: 'Internal: client document follow-up (SV Textiles)', clientId: 'c2', kind: 'Internal Deadline', reminder: '3 days before' },
  { id: 'cal3', date: '2027-01-10', title: 'Internal: audit working papers checkpoint', clientId: 'c5', kind: 'Internal Deadline', reminder: '1 week before' },
];

export function buildSeedAuditFindings(): AuditFinding[] {
  return [
    {
      id: 'af1',
      check: 'Duplicate invoice detection',
      severity: 'High',
      sourceRecord: 'APL-1041 — Aparna Polymers LLP (rows 2, 3)',
      explanation: 'The same supplier invoice number appears twice in the audit dataset with an identical taxable value of ₹12,850.00 each.',
      evidence: 'audit_dataset.csv rows 2 and 3 — identical supplier GSTIN and invoice number.',
      recommendedAction: 'Confirm with the client whether the entry is a double posting; retain one entry after confirmation.',
      reviewStatus: 'Open',
    },
    {
      id: 'af2',
      check: 'Missing invoice numbers',
      severity: 'High',
      sourceRecord: 'Veejay Fasteners (row 5)',
      explanation: 'An invoice record has no invoice number, which prevents supplier-level matching and GST reconciliation.',
      evidence: 'audit_dataset.csv row 5 — invoice number field is blank.',
      recommendedAction: 'Request the tax invoice copy from the client and update the record.',
      reviewStatus: 'Open',
    },
    {
      id: 'af3',
      check: 'Potential arithmetic discrepancies',
      severity: 'Low',
      sourceRecord: 'SSM-0872 vs SSM-0873 — Sri Sai Metals',
      explanation: 'Two consecutive invoices from the same supplier differ by exactly ₹600.00; verify this is not a discount or rounding posting error.',
      evidence: 'audit_dataset.csv rows 4 and 7.',
      recommendedAction: 'Trace both values to supplier tax invoices.',
      reviewStatus: 'Open',
    },
  ];
}
