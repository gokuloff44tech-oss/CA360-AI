import type {
  AuditFinding, CalendarEvent, ChatMessage, Client, Conversation, DocCategory,
  PurchaseRecord, Gstr2bRecord, ReconException, ReconResult, Task,
} from '@/types';

/** Integer paise helpers — avoid floating point comparisons entirely. */
export const toPaise = (rupees: number | string): number => {
  const s = String(rupees).replace(/[₹,\s]/g, '');
  const neg = s.startsWith('-');
  const [r, p = ''] = s.replace('-', '').split('.');
  const paise = Number(r || 0) * 100 + Number((p + '00').slice(0, 2) || 0);
  return neg ? -paise : paise;
};

export const fmtRupees = (paise: number): string =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(paise / 100);

export const fmtRupeesShort = (paise: number): string =>
  new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(paise / 100);

export const normInvoice = (s: string): string =>
  String(s || '').toUpperCase().replace(/[\s\-_/\\.]/g, '');

export const normSupplier = (s: string): string => String(s || '').trim().toUpperCase();

const INVOICE_KEYS = ['invoice', 'invoice_id', 'invoice_no', 'invoiceno', 'invoice_number', 'bill_no', 'billno', 'invoiceid'];
const SUPPLIER_KEYS = ['supplier', 'supplier_name', 'party', 'party_name', 'vendor', 'vendor_name', 'suppliername'];
const VALUE_KEYS = ['taxable_value', 'taxablevalue', 'taxable', 'value', 'amount', 'taxable_amount'];
const GSTIN_KEYS = ['gstin', 'supplier_gstin', 'suppliergstin', 'party_gstin'];

export interface ParsedReconRow {
  invoiceId: string;
  supplier: string;
  supplierGstin: string;
  taxable: number;
  sourceRow: number;
  errors: string[];
}

export function parseReconCsv(rows: Record<string, string>[]): { records: ParsedReconRow[]; parseErrors: string[] } {
  const records: ParsedReconRow[] = [];
  const parseErrors: string[] = [];
  if (!rows.length) return { records, parseErrors };
  const keys = Object.keys(rows[0]).map(k => k.trim());
  const lower = keys.map(k => k.toLowerCase().replace(/\s+/g, '_'));
  const pick = (wanted: string[]) => {
    for (const w of wanted) {
      const i = lower.indexOf(w);
      if (i >= 0) return keys[i];
    }
    return null;
  };
  const invKey = pick(INVOICE_KEYS);
  const supKey = pick(SUPPLIER_KEYS);
  const valKey = pick(VALUE_KEYS);
  const gstKey = pick(GSTIN_KEYS);
  const missing = [
    !invKey && 'invoice number', !supKey && 'supplier', !valKey && 'taxable value',
  ].filter(Boolean);
  if (missing.length) {
    parseErrors.push(`Missing required column(s): ${missing.join(', ')}. Expected columns like: Invoice ID, Supplier, Taxable Value.`);
    return { records, parseErrors };
  }
  rows.forEach((raw, idx) => {
    const errors: string[] = [];
    const invoiceId = String(raw[invKey!] ?? '').trim();
    const supplier = String(raw[supKey!] ?? '').trim();
    const rawVal = String(raw[valKey!] ?? '').trim();
    if (!invoiceId) errors.push('Missing invoice number');
    if (!supplier) errors.push('Missing supplier name');
    let taxable = 0;
    if (!/^-?\d+(\.\d+)?$/.test(rawVal.replace(/[₹,]/g, ''))) {
      errors.push(`Invalid taxable value "${rawVal}"`);
    } else {
      taxable = toPaise(rawVal);
      if (taxable < 0) errors.push('Taxable value is negative');
    }
    records.push({
      invoiceId, supplier, supplierGstin: gstKey ? String(raw[gstKey] ?? '').trim() : '',
      taxable, sourceRow: idx + 2, errors,
    });
  });
  return { records, parseErrors };
}

export interface ReconInput {
  books: ParsedReconRow[];
  b2b: ParsedReconRow[];
  sourceBooks?: string;
  source2b?: string;
}

export function runReconciliation(input: ReconInput): ReconResult {
  const { books, b2b } = input;
  const exceptions: ReconException[] = [];
  const totals = {
    booksTotal: 0, gstr2bTotal: 0, matched: 0, mismatches: 0,
    missingIn2b: 0, missingInBooks: 0, duplicates: 0, invalid: 0,
  };

  // Detect duplicates in each dataset (same normalized invoice + supplier).
  const dupKey = (r: ParsedReconRow) => `${normInvoice(r.invoiceId)}|${normSupplier(r.supplier)}`;
  const countBy = (arr: ParsedReconRow[]) => {
    const m = new Map<string, number>();
    arr.forEach(r => m.set(dupKey(r), (m.get(dupKey(r)) ?? 0) + 1));
    return m;
  };
  const booksDup = countBy(books);
  const b2bDup = countBy(b2b);

  const b2bIndex = new Map<string, ParsedReconRow[]>();
  b2b.forEach(r => {
    const k = dupKey(r);
    if (!b2bIndex.has(k)) b2bIndex.set(k, []);
    b2bIndex.get(k)!.push(r);
  });

  totals.booksTotal = books.filter(r => !r.errors.length).reduce((a, r) => a + r.taxable, 0);
  totals.gstr2bTotal = b2b.filter(r => !r.errors.length).reduce((a, r) => a + r.taxable, 0);

  const consumed2b = new Set<string>();

  books.forEach((r, i) => {
    if (r.errors.length) {
      totals.invalid += 1;
      exceptions.push({
        id: `exc-b${i}`, invoiceId: r.invoiceId || '(blank)', supplier: r.supplier, supplierGstin: r.supplierGstin,
        booksValue: r.errors.some(e => e.startsWith('Invalid') || e.startsWith('Taxable')) ? r.taxable : r.taxable,
        gstr2bValue: null, difference: 0, status: 'Invalid Record',
        reason: r.errors.join('; '),
        recommendedAction: 'Correct the record in the source file and re-run reconciliation.',
        sourceBooks: input.sourceBooks, sourceRowBooks: r.sourceRow,
      });
      return;
    }
    const k = dupKey(r);
    if ((booksDup.get(k) ?? 0) > 1) {
      totals.duplicates += 1;
      exceptions.push({
        id: `exc-dup${i}`, invoiceId: r.invoiceId, supplier: r.supplier, supplierGstin: r.supplierGstin,
        booksValue: r.taxable, gstr2bValue: null, difference: 0, status: 'Duplicate',
        reason: 'This invoice appears more than once in the purchase register.',
        recommendedAction: 'Verify whether this is a double posting and keep a single entry before matching.',
        sourceBooks: input.sourceBooks, sourceRowBooks: r.sourceRow,
      });
      return;
    }
    const matches = b2bIndex.get(k) ?? [];
    const pick = matches.find(m => !consumed2b.has(`${m.sourceRow}|${m.invoiceId}`) && !m.errors.length);
    if (pick) {
      consumed2b.add(`${pick.sourceRow}|${pick.invoiceId}`);
      const diff = r.taxable - pick.taxable;
      if (diff === 0) {
        totals.matched += 1;
        exceptions.push({
          id: `exc-m${i}`, invoiceId: r.invoiceId, supplier: r.supplier, supplierGstin: r.supplierGstin,
          booksValue: r.taxable, gstr2bValue: pick.taxable, difference: 0, status: 'Matched',
          reason: 'Taxable values agree within integer paise.',
          recommendedAction: 'No action required. Retain the match as part of the working papers.',
          sourceBooks: input.sourceBooks, sourceRowBooks: r.sourceRow,
          source2b: input.source2b, sourceRow2b: pick.sourceRow,
        });
      } else {
        totals.mismatches += 1;
        exceptions.push({
          id: `exc-mm${i}`, invoiceId: r.invoiceId, supplier: r.supplier, supplierGstin: r.supplierGstin,
          booksValue: r.taxable, gstr2bValue: pick.taxable, difference: diff, status: 'Value Mismatch',
          reason: `Taxable value differs by ₹${(Math.abs(diff) / 100).toLocaleString('en-IN')} between the purchase register and GSTR-2B.`,
          recommendedAction: 'Verify the supplier tax invoice and confirm which value is correct before any adjustment.',
          sourceBooks: input.sourceBooks, sourceRowBooks: r.sourceRow,
          source2b: input.source2b, sourceRow2b: pick.sourceRow,
        });
      }
    } else {
      totals.missingIn2b += 1;
      exceptions.push({
        id: `exc-mi${i}`, invoiceId: r.invoiceId, supplier: r.supplier, supplierGstin: r.supplierGstin,
        booksValue: r.taxable, gstr2bValue: null, difference: r.taxable, status: 'Missing in GSTR-2B',
        reason: 'This invoice appears in the purchase register but is absent from the supplied GSTR-2B records for the period.',
        recommendedAction: 'Request supporting evidence (supplier tax invoice) and confirm the supplier reported the supply.',
        sourceBooks: input.sourceBooks, sourceRowBooks: r.sourceRow,
      });
    }
  });

  b2b.forEach((r, i) => {
    if (r.errors.length) {
      totals.invalid += 1;
      exceptions.push({
        id: `exc-b2b${i}`, invoiceId: r.invoiceId || '(blank)', supplier: r.supplier, supplierGstin: r.supplierGstin,
        booksValue: null, gstr2bValue: r.taxable, difference: 0, status: 'Invalid Record',
        reason: r.errors.join('; '),
        recommendedAction: 'Correct the record in the GSTR-2B export and re-run reconciliation.',
        source2b: input.source2b, sourceRow2b: r.sourceRow,
      });
      return;
    }
    const k = dupKey(r);
    if ((b2bDup.get(k) ?? 0) > 1) {
      totals.duplicates += 1;
      exceptions.push({
        id: `exc-dup2b${i}`, invoiceId: r.invoiceId, supplier: r.supplier, supplierGstin: r.supplierGstin,
        booksValue: null, gstr2bValue: r.taxable, difference: 0, status: 'Duplicate',
        reason: 'This invoice appears more than once in the GSTR-2B records.',
        recommendedAction: 'Check the GSTR-2B export for duplicate rows and re-run reconciliation.',
        source2b: input.source2b, sourceRow2b: r.sourceRow,
      });
      return;
    }
    if (!consumed2b.has(`${r.sourceRow}|${r.invoiceId}`)) {
      totals.missingInBooks += 1;
      exceptions.push({
        id: `exc-mb${i}`, invoiceId: r.invoiceId, supplier: r.supplier, supplierGstin: r.supplierGstin,
        booksValue: null, gstr2bValue: r.taxable, difference: -r.taxable, status: 'Missing in Purchase Register',
        reason: 'This invoice appears in GSTR-2B but is absent from the purchase register for the period.',
        recommendedAction: 'Check whether the purchase was recorded in a different period or book.',
        source2b: input.source2b, sourceRow2b: r.sourceRow,
      });
    }
  });

  return {
    clientId: '', period: '', ranAt: new Date().toISOString(),
    rows: exceptions, totals,
  };
}

/** Rule-based audit verification over the synthetic audit dataset. */
export function runAuditChecks(records: PurchaseRecord[]): AuditFinding[] {
  const findings: AuditFinding[] = [];
  const seen = new Map<string, number>();
  records.forEach((r, i) => {
    const key = `${normInvoice(r.invoiceId)}|${normSupplier(r.supplier)}`;
    if (r.invoiceId && normInvoice(r.invoiceId) !== '') {
      const first = seen.get(key);
      if (first !== undefined) {
        findings.push({
          id: `aud-dup-${i}`, check: 'Duplicate invoice detection', severity: 'High',
          sourceRecord: `${r.invoiceId || '(blank)'} — ${r.supplier} (rows ${first + 2}, ${i + 2})`,
          explanation: `Invoice ${r.invoiceId} from ${r.supplier} appears twice with an identical taxable value of ₹${(r.taxable / 100).toLocaleString('en-IN')}.`,
          evidence: `Both rows share the same supplier GSTIN and invoice number (${r.supplierGstin}).`,
          recommendedAction: 'Confirm with the client whether this is a double posting and retain one entry.',
          reviewStatus: 'Open',
        });
      } else {
        seen.set(key, i);
      }
    }
    if (!r.invoiceId.trim()) {
      findings.push({
        id: `aud-inv-${i}`, check: 'Missing invoice numbers', severity: 'High',
        sourceRecord: `${r.supplier} (row ${i + 2})`,
        explanation: 'A purchase record has no invoice number, which prevents supplier-level matching and GST reconciliation.',
        evidence: `Supplier ${r.supplier}, GSTIN ${r.supplierGstin}, taxable ₹${(r.taxable / 100).toLocaleString('en-IN')} — invoice number blank.`,
        recommendedAction: 'Request the tax invoice copy and update the register.',
        reviewStatus: 'Open',
      });
    }
    if (!r.supplier.trim()) {
      findings.push({
        id: `aud-sup-${i}`, check: 'Missing mandatory fields', severity: 'Medium',
        sourceRecord: `Row ${i + 2}`,
        explanation: 'The supplier name is missing from a purchase record.',
        evidence: `Row ${i + 2} — supplier field blank.`,
        recommendedAction: 'Identify the supplier and complete the record.',
        reviewStatus: 'Open',
      });
    }
    if (!(r.taxable > 0)) {
      findings.push({
        id: `aud-val-${i}`, check: 'Invalid numeric values', severity: 'Medium',
        sourceRecord: `${r.invoiceId || r.supplier || `Row ${i + 2}`}`,
        explanation: 'Taxable value is zero or negative for a purchase record.',
        evidence: `Row ${i + 2} — taxable value recorded as ₹${(r.taxable / 100).toFixed(2)}.`,
        recommendedAction: 'Verify the invoice value and correct the register.',
        reviewStatus: 'Open',
      });
    }
  });
  // Potential arithmetic discrepancies: same supplier, consecutive invoices differing by round amounts.
  const bySupplier = new Map<string, PurchaseRecord[]>();
  records.forEach(r => {
    const s = normSupplier(r.supplier);
    if (!bySupplier.has(s)) bySupplier.set(s, []);
    bySupplier.get(s)!.push(r);
  });
  bySupplier.forEach(rows => {
    if (rows.length >= 2) {
      const [a, b] = rows;
      const diff = Math.abs(a.taxable - b.taxable);
      if (diff > 0 && diff % 60000 === 0) {
        findings.push({
          id: `aud-ari-${a.invoiceId}`, check: 'Potential arithmetic discrepancies', severity: 'Low',
          sourceRecord: `${a.invoiceId || 'row ' + (records.indexOf(a) + 2)} vs ${b.invoiceId || 'row ' + (records.indexOf(b) + 2)} — ${a.supplier}`,
          explanation: `Two invoices from the same supplier differ by exactly ₹${(diff / 100).toLocaleString('en-IN')}; verify this is not a posting or rounding error.`,
          evidence: `₹${(a.taxable / 100).toLocaleString('en-IN')} vs ₹${(b.taxable / 100).toLocaleString('en-IN')}.`,
          recommendedAction: 'Trace both values to the supplier tax invoices.',
          reviewStatus: 'Open',
        });
      }
    }
  });
  return findings;
}

/** Deterministic chat engine grounded strictly in local state. */
export function answerQuestion(
  q: string,
  ctx: {
    client: Client | null;
    recon: ReconResult | null;
    docs: { category: string; status: string; fileName: string }[];
    missingDocs: string[];
    tasks: Task[];
    audit: AuditFinding[];
  },
): { text: string; evidence: ChatMessage['evidence']; source?: string } {
  const ql = q.toLowerCase();
  const { client, recon, missingDocs, tasks, audit, docs } = ctx;
  const noData = "I do not have sufficient verified information to answer this question. Please connect a verified knowledge source or request professional review.";

  if (/which invoices require my attention|invoice.*attention|pending invoice/.test(ql)) {
    if (!recon) {
      return {
        text: `No GST reconciliation has been run for ${client?.name ?? 'this client'} yet. Please run reconciliation first (GST Reconciliation → Load Sample Data → Run Reconciliation), then ask me again.`,
        evidence: [],
        source: 'Local workspace state',
      };
    }
    const exceptions = recon.rows.filter(r => r.status !== 'Matched' && r.status !== 'Invalid Record');
    if (!exceptions.length) {
      return {
        text: `No invoice exceptions require attention for ${client?.name ?? 'this client'} for ${recon.period}. All reconciled invoices matched.`,
        evidence: [], source: 'GST reconciliation result',
      };
    }
    const lines: string[] = [];
    const mismatches = exceptions.filter(e => e.status === 'Value Mismatch');
    const missing = exceptions.filter(e => e.status === 'Missing in GSTR-2B');
    if (mismatches.length) {
      lines.push(`${mismatches.length === 1 ? 'One invoice exception requires' : `${mismatches.length} invoice exceptions require`} review.`);
    }
    mismatches.forEach(m => {
      lines.push(`${m.invoiceId} has a taxable value difference of ₹${(Math.abs(m.difference) / 100).toLocaleString('en-IN')} between the purchase register and GSTR-2B.`);
    });
    missing.forEach(m => {
      lines.push(`${m.invoiceId} appears in the purchase register but is absent from the supplied GSTR-2B records.`);
    });
    lines.push('Recommended actions:');
    let n = 1;
    mismatches.forEach(m => lines.push(`${n++}. Verify the supporting invoice for ${m.invoiceId}.`));
    missing.forEach(m => lines.push(`${n++}. Request supporting evidence for ${m.invoiceId}.`));
    lines.push(`${n}. Submit ${exceptions.length === 1 ? 'the finding' : 'both findings'} for CA review.`);
    return {
      text: lines.join('\n\n'),
      evidence: exceptions.map(e => ({ label: `${e.invoiceId} — ${e.status}`, kind: 'gst' as const, refId: e.id })),
      source: 'GST reconciliation result (local demo data)',
    };
  }

  if (/₹500|500 discrepancy|discrepancy|difference.*inv-002|inv-002/.test(ql) && recon) {
    const m = recon.rows.find(r => r.invoiceId === 'INV-002' && r.status === 'Value Mismatch');
    if (m) {
      return {
        text: `INV-002 from ${m.supplier} is recorded at ₹${((m.booksValue ?? 0) / 100).toLocaleString('en-IN')} in the purchase register but ₹${((m.gstr2bValue ?? 0) / 100).toLocaleString('en-IN')} in GSTR-2B — a difference of ₹${(Math.abs(m.difference) / 100).toLocaleString('en-IN')} in taxable value.\n\nVerify the supplier tax invoice to confirm which value is correct. This difference has not been treated as any tax loss or credit impact.`,
        evidence: [{ label: 'INV-002 — Value Mismatch', kind: 'gst', refId: m.id }],
        source: 'GST reconciliation result (local demo data)',
      };
    }
  }

  if (/missing document|which documents are missing|documents.*missing/.test(ql)) {
    if (missingDocs.length) {
      return {
        text: `The following documents are missing from the checklist for ${client?.name ?? 'this client'}:\n\n${missingDocs.map(d => `- ${d}`).join('\n')}\n\nYou can generate a follow-up draft in the Document Hub.`,
        evidence: missingDocs.map(d => ({ label: `Missing — ${d}`, kind: 'doc' as const })),
        source: 'Document checklist (local demo data)',
      };
    }
    return { text: `No documents are currently marked missing for ${client?.name ?? 'this client'}.`, evidence: [], source: 'Document checklist (local demo data)' };
  }

  if (/follow[- ]up|draft.*message|prepare a client/.test(ql)) {
    if (missingDocs.length) {
      return {
        text: `Here is a draft follow-up message:\n\n"Dear ${client?.name ?? 'Client'},\n\nTo proceed with the compliance work for the selected period, we request the following documents: ${missingDocs.join(', ')}. Kindly share them at your earliest convenience so we can complete verification.\n\nRegards,\nYour engagement team"`,
        evidence: missingDocs.map(d => ({ label: `Missing — ${d}`, kind: 'doc' as const })),
        source: 'Document checklist (local demo data)',
      };
    }
    return { text: 'There are no missing documents for the selected client, so no follow-up draft is needed.', evidence: [], source: 'Document checklist (local demo data)' };
  }

  if (/summarise|summarize.*reconciliation|gst reconciliation/.test(ql)) {
    if (!recon) {
      return { text: `No reconciliation has been run yet for ${client?.name ?? 'this client'}. Please run reconciliation first.`, evidence: [], source: 'Local workspace state' };
    }
    const t = recon.totals;
    return {
      text: `GST reconciliation summary for ${client?.name} — ${recon.period}:\n\n- Total purchase invoices: ${booksCount(t)}\n- Matched: ${t.matched}\n- Value mismatches: ${t.mismatches}\n- Missing in GSTR-2B: ${t.missingIn2b}\n- Missing in purchase register: ${t.missingInBooks}\n- Purchase register total: ${fmtRupeesShort(t.booksTotal)}\n- GSTR-2B total: ${fmtRupeesShort(t.gstr2bTotal)}\n- Taxable value difference: ${fmtRupeesShort(t.booksTotal - t.gstr2bTotal)}\n\nOpen the GST Reconciliation page to inspect supporting evidence for each exception.`,
      evidence: recon.rows.filter(r => r.status !== 'Matched').map(e => ({ label: `${e.invoiceId} — ${e.status}`, kind: 'gst' as const, refId: e.id })),
      source: 'GST reconciliation result (local demo data)',
    };
  }

  if (/evidence|what evidence should/.test(ql)) {
    if (!recon) return { text: 'Please run the GST reconciliation first so I can point you to the relevant evidence.', evidence: [], source: 'Local workspace state' };
    const open = recon.rows.filter(r => r.status !== 'Matched' && r.status !== 'Invalid Record');
    if (!open.length) return { text: 'There are no open exceptions requiring evidence for the selected client and period.', evidence: [], source: 'GST reconciliation result' };
    return {
      text: `Review the following evidence:\n\n${open.map(o => `- ${o.invoiceId}: ${o.reason} ${o.sourceRowBooks ? `(purchase register row ${o.sourceRowBooks})` : ''}${o.sourceRow2b ? ` (GSTR-2B row ${o.sourceRow2b})` : ''}`).join('\n')}`,
      evidence: open.map(e => ({ label: `${e.invoiceId} — ${e.status}`, kind: 'gst' as const, refId: e.id })),
      source: 'GST reconciliation result (local demo data)',
    };
  }

  if (/pending task|my tasks|show.*task/.test(ql)) {
    const open = tasks.filter(t => t.status !== 'Completed');
    if (!open.length) return { text: 'You have no open tasks. Everything is completed.', evidence: [], source: 'Task list (local demo data)' };
    return {
      text: `You have ${open.length} open task${open.length === 1 ? '' : 's'}:\n\n${open.map(t => `- [${t.priority}] ${t.title} — due ${t.dueDate} (${t.status})`).join('\n')}`,
      evidence: open.map(t => ({ label: t.title, kind: 'task' as const, refId: t.id })),
      source: 'Task list (local demo data)',
    };
  }

  if (/audit|verification|duplicate/.test(ql)) {
    if (!audit.length) return { text: 'No audit verification findings are available yet. Run verification in the Audit & Verification page.', evidence: [], source: 'Local workspace state' };
    return {
      text: `Current audit verification findings (${audit.length}):\n\n${audit.map(f => `- [${f.severity}] ${f.check}: ${f.sourceRecord}`).join('\n')}\n\nNote: these rule-based checks do not constitute a statutory audit or certified audit opinion.`,
      evidence: audit.map(f => ({ label: f.check, kind: 'audit' as const, refId: f.id })),
      source: 'Audit verification result (local demo data)',
    };
  }

  if (/document|upload|parsed/.test(ql)) {
    if (!docs.length) return { text: 'No documents are uploaded for the selected client yet.', evidence: [], source: 'Document hub (local demo data)' };
    return {
      text: `Documents on file for ${client?.name ?? 'this client'}:\n\n${docs.map(d => `- ${d.category}: ${d.fileName} (${d.status})`).join('\n')}`,
      evidence: [], source: 'Document hub (local demo data)',
    };
  }

  return { text: noData, evidence: [], source: undefined };
}

const booksCount = (t: ReconResult['totals']) =>
  t.matched + t.mismatches + t.missingIn2b + t.duplicates;

export const samplePurchaseCsv = `Invoice ID,Supplier,Supplier GSTIN,Taxable Value
INV-001,Supplier A,DEMO-29AAAAA1111,10000
INV-002,Supplier B,DEMO-29BBBBB2222,8000
INV-003,Supplier C,DEMO-29CCCCC3333,5000
`;

export const sampleGstr2bCsv = `Invoice ID,Supplier,Supplier GSTIN,Taxable Value
INV-001,Supplier A,DEMO-29AAAAA1111,10000
INV-002,Supplier B,DEMO-29BBBBB2222,7500
`;

export const sampleAuditCsv = `Invoice ID,Supplier,Supplier GSTIN,Taxable Value
APL-1041,Aparna Polymers LLP,DEMO-29APLL0007,12850
APL-1041,Aparna Polymers LLP,DEMO-29APLL0007,12850
SSM-0872,Sri Sai Metals,DEMO-29SSME0009,6423
,Veejay Fasteners,DEMO-29VJFA0012,2150
RTN-3301,Rathi Toolings,DEMO-29RTOL0014,9974
SSM-0873,Sri Sai Metals,DEMO-29SSME0009,5823
`;

export function seedConversations(): Conversation[] {
  return [
    {
      id: 'conv1', title: 'November GST follow-up', clientId: 'c1', period: '2026-27',
      mode: 'Client Records', createdAt: '2026-12-12T10:00:00Z',
      messages: [],
    },
  ];
}
