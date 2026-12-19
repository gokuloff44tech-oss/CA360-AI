import {
  AlertTriangle, CheckCircle2, Download, Play, RefreshCw, RotateCcw,
  Scale, Upload, FileSpreadsheet, ArrowRight,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, Drawer, EmptyState } from '@/components/ui';
import { TAX_PERIODS, type ReconException } from '@/types';
import {
  answerQuestion, fmtRupees, fmtRupeesShort, parseReconCsv, runReconciliation,
  sampleGstr2bCsv, samplePurchaseCsv,
} from '@/lib/recon';
import { displayPeriod, mapReconFromBackend, toBackendPeriod } from '@/lib/backendSync';
import { apiCall, apiUpload, downloadCsv, exportRows, parseCsvText } from '@/lib/service';
import { draftKey, useStore } from '@/store/useStore';
import { readReview } from '@/lib/reviewData';
import ReviewPanel from '@/components/gst/ReviewPanel';
import { formatInr } from '@/components/gst/formatInr';

const STEPS = ['Validating records', 'Matching invoices', 'Checking differences', 'Preparing findings'];

export default function GstReconciliation() {
  const scope = useStore(s => [s.selectedClientId, s.financialYear, s.taxMonth].join('|'));
  return <ScopedReconciliation key={scope} />;
}

function ScopedReconciliation() {
  const s = useStore();
  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;
  const period = s.taxMonth;
  const setPeriod = s.setTaxMonth;
  const [running, setRunning] = useState(false);
  const [stepIdx, setStepIdx] = useState(-1);
  const [selected, setSelected] = useState<ReconException | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState('');
  const [reviewerNote, setReviewerNote] = useState('');
  const [csvError, setCsvError] = useState('');
  const [customBooks, setCustomBooks] = useState<string | null>(null);
  const [custom2b, setCustom2b] = useState<string | null>(null);
  const [booksFile, setBooksFile] = useState('');
  const [file2b, setFile2b] = useState('');

  const key = draftKey(s.selectedClientId, toBackendPeriod(s.taxMonth, s.financialYear));
  const result = s.reconResults[key] ?? null;
  const hasDraft = !!s.reconDrafts[key];

  const exceptions = useMemo(() => result?.rows ?? [], [result]);
  const reviewData = result?.reviewData ?? null;
  const reviewFinding = selected?.findingId ? reviewData?.findings.find(f => f.id === selected.findingId) : undefined;
  const selectFinding = (findingId: string) => {
    const match = exceptions.find(r => r.findingId === findingId);
    if (!match) {
      setCsvError('The finding has no corresponding review record. Run reconciliation again.');
      return;
    }
    setNotice(''); setReviewerNote(''); setSelected(match);
  };

  const loadSample = () => {
    setCustomBooks(null);
    setCustom2b(null);
    setBooksFile('');
    setFile2b('');
    setCsvError('');
    s.setReconDraft(key, { books: [], b2b: [], sourceBooks: 'purchase_register.csv', source2b: 'gstr2b_nov2026.csv' });
    s.logActivity('check', `GST sample data loaded for ${client?.name ?? 'client'} — ${period} ${s.financialYear}.`, s.selectedClientId);
  };

  const handleCsv = (which: 'books' | '2b') => (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.csv')) { setCsvError('Only CSV files are supported for reconciliation upload in the demo.'); return; }
    file.text().then(text => {
      try {
        const rows = parseCsvText(text);
        if (which === 'books') { setCustomBooks(text); setBooksFile(file.name); }
        else { setCustom2b(text); setFile2b(file.name); }
        setCsvError('');
        // Pre-validate so bad columns fail fast
        const { parseErrors } = checkColumns(rows);
        if (parseErrors) setCsvError(`${file.name}: ${parseErrors}`);
      } catch (err) {
        setCsvError(`${file.name}: ${(err as Error).message}`);
      }
    });
  };

  const run = async () => {
    if ((customBooks === null) !== (custom2b === null)) {
      setCsvError('Choose both CSV files to avoid mixing your upload with demo records.');
      return;
    }
    const booksText = customBooks ?? samplePurchaseCsv;
    const b2bText = custom2b ?? sampleGstr2bCsv;
    setRunning(true); setCsvError(''); setSelected(null);

    if (s.backendOnline) {
      try {
        for (let i = 0; i < 2; i += 1) {
          setStepIdx(i);
          await new Promise(r => setTimeout(r, 140));
        }
        const form = new FormData();
        form.append('client_id', s.selectedClientId);
        form.append('period', toBackendPeriod(period, s.financialYear));
        form.append('purchase_register', new Blob([booksText], { type: 'text/csv' }), booksFile || 'purchase_register.csv');
        form.append('gstr_2b', new Blob([b2bText], { type: 'text/csv' }), file2b || 'gstr2b.csv');
        setStepIdx(2);
        const resp = await apiUpload<{ reconciliation?: Record<string, unknown> }>('/api/reconciliation/run', form);
        if (resp?.reconciliation) {
          setStepIdx(3);
          const validated = readReview(resp, s.selectedClientId, toBackendPeriod(period, s.financialYear));
          const mapped = mapReconFromBackend(resp.reconciliation, booksFile || 'purchase_register.csv', file2b || 'gstr2b.csv');
          mapped.runId = validated.runId;
          mapped.reviewData = validated;
          mapped.clientId = s.selectedClientId;
          mapped.period = displayPeriod(toBackendPeriod(period, s.financialYear));
          s.setReconResult(key, mapped);
          await s.syncWorkspace();
          setRunning(false);
          setStepIdx(-1);
          return;
        }
        throw new Error('No reconciliation result returned. Check the API.');
      } catch (err) {
        setCsvError((err as Error).message);
        setRunning(false);
        setStepIdx(-1);
        return;
      }
    }

    const booksParsed = parseCsvText(booksText);
    const b2bParsed = parseCsvText(b2bText);
    const { records: books, parseErrors: e1 } = checkColumns(booksParsed);
    const { records: b2b, parseErrors: e2 } = checkColumns(b2bParsed);
    if (e1 || e2) {
      setCsvError(e1 || e2 || '');
      setRunning(false);
      return;
    }
    for (let i = 0; i < STEPS.length; i++) {
      setStepIdx(i);
      await new Promise(r => setTimeout(r, 340));
    }
    const res = runReconciliation({ books, b2b, sourceBooks: booksFile || 'purchase_register.csv', source2b: file2b || 'gstr2b_nov2026.csv' });
    res.clientId = s.selectedClientId;
    res.period = displayPeriod(toBackendPeriod(period, s.financialYear));
    s.setReconResult(key, res);
    s.logActivity('check', `GST reconciliation completed for ${client?.name ?? 'client'} — ${period} ${s.financialYear}: ${res.totals.matched} matched, ${res.totals.mismatches} mismatches, ${res.totals.missingIn2b} missing in GSTR-2B.`, s.selectedClientId);
    setRunning(false);
    setStepIdx(-1);
  };

  const exportResults = () => {
    if (!result) return;
    const rows = result.rows.map(r => {
      const finding = reviewData?.findings.find(f => f.id === r.findingId);
      return [
        result.clientId, result.period, r.invoiceId, r.supplier, r.supplierGstin,
        finding ? finding.booksValue ?? '' : r.booksValue === null ? '' : r.booksValue / 100,
        finding ? finding.twoBValue ?? '' : r.gstr2bValue === null ? '' : r.gstr2bValue / 100,
        finding ? finding.difference ?? '' : r.difference / 100, r.status, finding?.explanation ?? r.reason, r.findingId ?? '',
        r.sourceBooks ?? '', r.sourceRowsBooks?.join(', ') || r.sourceRowBooks || '',
        r.source2b ?? '', r.sourceRows2b?.join(', ') || r.sourceRow2b || '',
      ];
    });
    downloadCsv(`gst_reconciliation_${client?.name ?? 'client'}_${period}.csv`, exportRows([
      ['Client ID','Period','Invoice','Supplier','Supplier ID','Books Value','GSTR-2B Value',
       'Difference','Status','Reason','Finding ID','Books file','Books rows','2B file','2B rows'],
      ...rows,
    ]));
  };

  const t = result?.totals;
  const summary = result ? answerQuestion('Which invoices require my attention?', {
    client, recon: result, docs: [], missingDocs: [], tasks: [], audit: [],
  }).text : '';

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="GST Reconciliation"
        subtitle="Compare purchase records with GSTR-2B and investigate exceptions before professional review."
      />

      <div className="card p-4">
        <div className="flex flex-wrap items-end gap-2.5">
          <div>
            <label className="label">Client</label>
            <select value={s.selectedClientId} onChange={e => s.setClient(e.target.value)} className="input !w-56">
              {s.clients.filter(c => c.status !== 'Archived').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Financial year</label>
            <select value={s.financialYear} onChange={e => s.setYear(e.target.value)} className="input !w-32">
              <option value="2026-27">FY 2026–27</option>
              <option value="2025-26">FY 2025–26</option>
            </select>
          </div>
          <div>
            <label className="label">Tax period</label>
            <select value={period} onChange={e => setPeriod(e.target.value)} className="input !w-36">
              {TAX_PERIODS.map(p => <option key={p}>{p}</option>)}
            </select>
          </div>
          <div className="flex-1 text-xs" role="status">
            {s.backendOnline ? 'Backend connected' : 'Local demo'} • {customBooks === null && custom2b === null ? 'Synthetic sample' : 'CSV upload'}
          </div>
          <label className="btn-secondary cursor-pointer">
            <Upload size={15} /> Purchase register (CSV)
            <input type="file" accept=".csv" hidden disabled={running || saving} onChange={handleCsv('books')} />
          </label>
          <label className="btn-secondary cursor-pointer">
            <Upload size={15} /> GSTR-2B (CSV)
            <input type="file" accept=".csv" hidden disabled={running || saving} onChange={handleCsv('2b')} />
          </label>
          <button className="btn-secondary" disabled={running || saving} onClick={loadSample}><FileSpreadsheet size={15} /> Load Sample Data</button>
          <button className="btn-primary" disabled={running || saving} onClick={run}><Play size={15} /> {running ? 'Running…' : 'Run Reconciliation'}</button>
          <button className="btn-secondary" disabled={running || saving} onClick={() => { s.resetRecon(key); setSelected(null); setCsvError(''); setCustomBooks(null); setCustom2b(null); setBooksFile(''); setFile2b(''); }}><RotateCcw size={15} /> Reset</button>
          <button className="btn-secondary" disabled={!result || running || !!csvError} onClick={exportResults}><Download size={15} /> Export Results</button>
        </div>
        {(booksFile || file2b) && (
          <p className="mt-2 text-[11.5px] text-ink-500">
            Loaded files — Books: {booksFile || 'default sample'} • GSTR-2B: {file2b || 'default sample'}
          </p>
        )}
        {csvError && (
          <p className="mt-2 text-[12px] text-red-600 flex items-center gap-1.5"><AlertTriangle size={13} /> {csvError}</p>
        )}
      </div>

      {running && (
        <div className="card p-5 mt-4">
          <div className="flex items-center gap-2 text-[13px] font-semibold text-ink-900 dark:text-white">
            <RefreshCw size={15} className="animate-spin text-primary-500" /> Running reconciliation…
          </div>
          <ul className="mt-3 space-y-1.5">
            {STEPS.map((st, i) => (
              <li key={st} className={`flex items-center gap-2 text-[13px] ${i <= stepIdx ? 'text-ink-900 dark:text-white' : 'text-ink-400'}`}>
                {i < stepIdx ? <CheckCircle2 size={14} className="text-emerald-600" /> : <span className={`h-1.5 w-1.5 rounded-full ${i === stepIdx ? 'bg-primary-500 animate-pulse' : 'bg-ink-300'}`} />}
                {st}
              </li>
            ))}
          </ul>
        </div>
      )}

      {!result && !running && (
        <div className="card mt-4">
          <EmptyState
            icon={<Scale size={24} />}
            title={hasDraft ? 'Sample data ready' : 'No reconciliation for this period yet'}
            body={hasDraft
              ? 'The demo dataset (3 purchase invoices, 2 GSTR-2B records) is loaded. Press "Run Reconciliation" to compare records and surface exceptions.'
              : 'Load the sample data or upload your own CSV files, then run the reconciliation. Both files must belong to the selected client and period.'}
            action={
              <div className="flex gap-2">
                {!hasDraft && <button className="btn-secondary" disabled={running || saving} onClick={loadSample}><FileSpreadsheet size={15} /> Load Sample Data</button>}
                <button className="btn-primary" onClick={run}><Play size={15} /> Run Reconciliation</button>
              </div>
            }
          />
          <div className="px-6 pb-6 grid sm:grid-cols-2 gap-3">
            <button className="btn-secondary !justify-start" onClick={() => downloadCsv('template_purchase_register.csv', 'Invoice ID,Supplier,Supplier GSTIN,Taxable Value\nINV-101,Supplier X,DEMO-29XXXX0001,5000\n')}>
              <Download size={15} /> Download purchase register template
            </button>
            <button className="btn-secondary !justify-start" onClick={() => downloadCsv('template_gstr2b.csv', 'Invoice ID,Supplier,Supplier GSTIN,Taxable Value\nINV-101,Supplier X,DEMO-29XXXX0001,5000\n')}>
              <Download size={15} /> Download GSTR-2B template
            </button>
          </div>
        </div>
      )}

      {reviewData && !running && !csvError && <ReviewPanel data={reviewData} loading={false} error={null} onSelect={selectFinding} />}
      {result && t && !running && !csvError && (

        <>
          {!reviewData && <>
          <p className="mt-4 text-xs text-ink-500">{s.backendOnline ? 'Saved comparison — rerun to load the full evidence review.' : 'Local demo comparison'}</p>
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mt-4">
            {[
              { label: 'Purchase invoices', value: String(t.matched + t.mismatches + t.missingIn2b + t.duplicates), tone: 'blue' },
              { label: 'Matched', value: String(t.matched), tone: 'green' },
              { label: 'Value mismatches', value: String(t.mismatches), tone: 'amber' },
              { label: 'Missing in GSTR-2B', value: String(t.missingIn2b), tone: 'red' },
              { label: 'Books total', value: fmtRupeesShort(t.booksTotal), tone: 'plain' },
              { label: 'GSTR-2B total', value: fmtRupeesShort(t.gstr2bTotal), tone: 'plain' },
            ].map(c => (
              <div key={c.label} className="card p-4">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-ink-500">{c.label}</div>
                <div className={`mt-1.5 text-[19px] font-bold tabular ${c.tone === 'green' ? 'text-emerald-600' : c.tone === 'amber' ? 'text-amber-600' : c.tone === 'red' ? 'text-red-600' : 'text-ink-900 dark:text-white'}`}>{c.value}</div>
              </div>
            ))}
          </div>

          <div className="card p-4 mt-4 flex flex-wrap items-center gap-3">
            <Badge tone={t.booksTotal - t.gstr2bTotal === 0 ? 'green' : 'amber'}>
              Total taxable value difference: {fmtRupees(t.booksTotal - t.gstr2bTotal)}
            </Badge>
            <span className="text-[12px] text-ink-500">
              Period: {result.period} • Client: {client?.name}
            </span>
            <span className="text-[11px] text-ink-400 ml-auto max-w-md">
              Differences reflect a comparison of records only — not a determination of tax loss or input tax credit eligibility.
            </span>
          </div>

          <div className="card p-4 mt-4">
            <h3 className="text-[13px] font-semibold text-ink-900 dark:text-white">AI Workspace Summary <span className="font-normal text-ink-400">(rule-based demo summary)</span></h3>
            <p className="mt-1.5 text-[13px] text-ink-600 dark:text-ink-300 whitespace-pre-line leading-relaxed">{summary}</p>
          </div>

          </>}
          <details open={!reviewData} className="mt-4">
          <summary className="cursor-pointer font-semibold text-sm">All invoice records</summary>
          <div className="card mt-2 overflow-x-auto">
            <table className="w-full min-w-[860px]">
              <thead className="border-b border-ink-200 dark:border-navy-600">
                <tr>
                  <th className="th">Invoice</th><th className="th">Supplier</th>
                  <th className="th text-right">Books Value</th><th className="th text-right">GSTR-2B Value</th>
                  <th className="th text-right">Difference</th><th className="th">Status</th>
                  <th className="th">Review state</th><th className="th" />
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
                {exceptions.map(r => {
                  const state = s.gstExceptionStatus[r.id];
                  const finding = reviewData?.findings.find(f => f.id === r.findingId);
                  return (
                    <tr key={r.id} className="row-hover cursor-pointer" onClick={() => { setNotice(''); setSelected(r); setReviewerNote(''); }}>
                      <td className="td font-semibold tabular text-ink-900 dark:text-white">{r.invoiceId}</td>
                      <td className="td text-ink-600 dark:text-ink-300">{r.supplier}</td>
                      <td className="td tabular text-right">{finding ? formatInr(finding.booksValue) : r.booksValue !== null ? fmtRupees(r.booksValue) : '—'}</td>
                      <td className="td tabular text-right">{finding ? formatInr(finding.twoBValue) : r.gstr2bValue !== null ? fmtRupees(r.gstr2bValue) : 'Missing'}</td>
                      <td className={`td tabular text-right font-semibold ${r.difference > 0 ? 'text-red-600' : r.difference < 0 ? 'text-amber-600' : 'text-ink-500'}`}>
                        {finding ? formatInr(finding.difference) : r.difference ? `${r.difference > 0 ? '+' : ''}${fmtRupees(r.difference)}` : '—'}
                      </td>
                      <td className="td">
                        <Badge tone={r.status === 'Matched' ? 'green' : r.status === 'Value Mismatch' ? 'amber' : r.status === 'Duplicate' ? 'gray' : 'red'}>{r.status}</Badge>
                      </td>
                      <td className="td">{state ? <Badge tone={state === 'Sent for Review' ? 'blue' : 'teal'}>{state}</Badge> : <span className="text-ink-400 text-[12px]">—</span>}</td>
                      <td className="td text-right"><button type="button" aria-label={`Open record ${r.invoiceId}`} className="btn-secondary !p-1" onClick={e => { e.stopPropagation(); setNotice(''); setSelected(r); setReviewerNote(''); }}><ArrowRight size={14} /></button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          </details>
        </>
      )}

      <Drawer
        open={!!selected} onClose={() => { if (!saving) setSelected(null); }}
        title={selected ? `Exception — ${selected.invoiceId}` : ''}
        subtitle={selected ? `${client?.name} • ${result?.period ?? ''}` : ''}
        footer={
          selected && (
            <>
              <button className="btn-secondary" onClick={() => { s.markException(selected.id, 'Evidence Requested'); s.logActivity('note', `Evidence requested for ${selected.invoiceId} (${client?.name}).`, s.selectedClientId); }}>Request Evidence</button>
              <button className="btn-secondary" onClick={() => {
                const fk = selected.findingId ?? `gst:${key}:${selected.id}`;
                if (!s.tasks.some(x => x.findingKey === fk)) {
                  s.addTask({
                    title: `Follow up: ${selected.invoiceId} — ${selected.status}`,
                    clientId: s.selectedClientId,
                    description: selected.reason,
                    priority: 'High',
                    findingKey: fk,
                  });
                  s.logActivity('task', `Follow-up task created from GST exception ${selected.invoiceId}.`, s.selectedClientId);
                } else {
                  s.logActivity('task', `A follow-up task for ${selected.invoiceId} already exists — no duplicate created.`, s.selectedClientId);
                }
              }}>Create Follow-up Task</button>
              <button className="btn-primary" onClick={() => {
                s.markException(selected.id, 'Sent for Review');
                const fk = selected.findingId ?? `gst:${key}:${selected.id}`;
                if (!s.reviews.some(r => r.findingKey === fk)) {
                  s.addReview({
                    clientId: s.selectedClientId,
                    finding: `GST exception: ${selected.invoiceId} — ${selected.status}`,
                    evidence: selected.reason,
                    recommendation: selected.recommendedAction,
                    proposedAction: 'Verify supplier invoice and correct records if required before filing.',
                    findingKey: fk,
                  });
                }
                s.logActivity('approval', `${selected.invoiceId} sent for CA review.`, s.selectedClientId);
              }}>Send for CA Review</button>
              <button className="btn-secondary" onClick={() => s.markException(selected.id, 'Investigating')}>Mark as Investigating</button>
            </>
          )
        }
      >
        {selected && (
          <div className="space-y-4 text-[13px]">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Invoice number" value={selected.invoiceId} />
              <Field label="Supplier" value={selected.supplier} />
              <Field label="Supplier GSTIN" value={selected.supplierGstin || '—'} />
              <Field label="Tax period" value={result?.period ?? ''} />
            </div>

            <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 overflow-hidden">
              <div className="grid grid-cols-3 text-[12px] font-semibold bg-ink-100 dark:bg-navy-700 px-3.5 py-2 text-ink-600 dark:text-ink-300">
                <span>Source</span><span className="text-right">Row</span><span className="text-right">Taxable value</span>
              </div>
              <div className="grid grid-cols-3 px-3.5 py-2.5 tabular">
                <span className="text-ink-900 dark:text-white">{selected.sourceBooks ?? '—'}</span>
                <span className="text-right text-ink-500">{(selected.sourceRowsBooks?.join(', ') || selected.sourceRowBooks) ?? '—'}</span>
                <span className="text-right font-semibold text-ink-900 dark:text-white">{reviewFinding ? formatInr(reviewFinding.booksValue) : selected.booksValue !== null ? fmtRupees(selected.booksValue) : 'Missing'}</span>
              </div>
              <div className="grid grid-cols-3 px-3.5 py-2.5 tabular border-t border-ink-100 dark:border-navy-700">
                <span className="text-ink-900 dark:text-white">{selected.source2b ?? '—'}</span>
                <span className="text-right text-ink-500">{(selected.sourceRows2b?.join(', ') || selected.sourceRow2b) ?? '—'}</span>
                <span className="text-right font-semibold text-ink-900 dark:text-white">{reviewFinding ? formatInr(reviewFinding.twoBValue) : selected.gstr2bValue !== null ? fmtRupees(selected.gstr2bValue) : 'Missing'}</span>
              </div>
              <div className="grid grid-cols-3 px-3.5 py-2.5 tabular border-t border-ink-200 dark:border-navy-600 bg-ink-100/60 dark:bg-navy-700/50">
                <span className="font-semibold text-ink-900 dark:text-white">Difference</span>
                <span />
                <span className={`text-right font-bold ${selected.difference === 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                  {reviewFinding ? formatInr(reviewFinding.difference) : selected.difference !== 0 ? fmtRupees(selected.difference) : 'Nil'}
                </span>
              </div>
            </div>

            <div>
              <div className="label">Reason flagged</div>
              <div className="rounded-[10px] bg-amber-50 border border-amber-200 text-amber-800 px-3.5 py-2.5 text-[12.5px]">{reviewFinding?.explanation ?? selected.reason}</div>
            </div>
            <div>
              <div className="label">Recommended next action</div>
              <div className="rounded-[10px] bg-blue-50 border border-blue-200 text-blue-800 px-3.5 py-2.5 text-[12.5px]">{reviewFinding?.recommendedAction ?? selected.recommendedAction}</div>
            </div>
            <div>
              <label className="label">Reviewer notes</label>
              <textarea disabled={saving} maxLength={2000} className="input !h-20" placeholder="Add notes for the review file…" value={reviewerNote} onChange={e => setReviewerNote(e.target.value)} />
              {notice && <p role="status">{notice}</p>}
              {s.activity.filter(a => a.clientId === s.selectedClientId && selected.findingId && a.message.includes(', ' + selected.findingId + '):')).map(a => <p key={a.id}>{a.message}</p>)}
              {reviewerNote.trim() && <button disabled={saving} className="btn-secondary !h-8 !text-[12px] mt-2" onClick={async () => {
                setSaving(true);
                try {
                  if (s.backendOnline) {
                    if (!selected.findingId) throw new Error('Select a saved finding to add a note.');
                    const response = await apiCall<{saved:boolean}>(`/api/findings/${encodeURIComponent(selected.findingId)}/notes`, {
                      method: 'POST', body: JSON.stringify({client_id:s.selectedClientId, period:toBackendPeriod(period,s.financialYear), note:reviewerNote})
                    });
                    if (!response?.saved) throw new Error('Note could not be saved.');
                    await s.syncWorkspace();
                    setNotice('Saved to activity log.');
                  } else {
                    s.logActivity('note', `Reviewer note on ${selected.invoiceId}: ${reviewerNote}`, s.selectedClientId);
                    setNotice('Saved in local demo only.');
                  }
                  setReviewerNote('');
                } catch (err) {
                  setNotice(err instanceof Error ? err.message : 'Note could not be saved.');
                } finally { setSaving(false); }
              }}>Save note to activity log</button>}
            </div>
          </div>
        )}
      </Drawer>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 px-3 py-2">
      <div className="text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">{label}</div>
      <div className="text-[13px] font-medium text-ink-900 dark:text-white mt-0.5">{value}</div>
    </div>
  );
}

function checkColumns(rows: Record<string, string>[]) {
  const { records, parseErrors } = parseReconCsv(rows);
  return { records, parseErrors: parseErrors.join(' ') };
}

