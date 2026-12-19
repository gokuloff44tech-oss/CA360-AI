import ClientMail from '@/components/ClientMail';
import {
  AlertCircle, CheckCircle2, Copy, FileSpreadsheet, FileText, Hash,
  Image as ImageIcon, Info, Trash2, Upload, X,
} from 'lucide-react';
import { useCallback, useMemo, useRef, useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState, Modal } from '@/components/ui';
import { DOC_CATEGORIES, type DocCategory } from '@/types';
import { acceptanceStub, engagementChecklist } from '@/data/seed';
import { CATEGORY_TO_BACKEND, mapDocFromBackend, toBackendPeriod } from '@/lib/backendSync';
import { apiCall, apiUpload, hashFile, nowISO, parseCsvText, validateFile } from '@/lib/service';
import { useStore } from '@/store/useStore';

interface StageFile {
  file: File;
  error?: string;
  hash?: string;
  duplicateOf?: string;
  isCsv: boolean;
  preview?: string;
}

export default function DocumentHub() {
  const s = useStore();
  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;
  const [category, setCategory] = useState<DocCategory>('Purchase Register');
  const [dragOver, setDragOver] = useState(false);
  const [staged, setStaged] = useState<StageFile[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadPct, setUploadPct] = useState(0);
  const [csvPreview, setCsvPreview] = useState<{ name: string; rows: Record<string, string>[] } | null>(null);
  const [followUpOpen, setFollowUpOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const inputRef = useRef<HTMLInputElement>(null);

  const docs = s.documents.filter(d => d.clientId === s.selectedClientId && d.period === s.financialYear);
  const have = new Set(docs.filter(d => d.status !== 'Missing').map(d => d.category));
  const missing = engagementChecklist.filter(c => !have.has(c));

  const addFiles = useCallback(async (files: FileList | File[]) => {
    const existingHashes = new Set(s.documents.map(d => d.hash).filter(Boolean) as string[]);
    const stagedList: StageFile[] = [];
    for (const file of Array.from(files)) {
      const error = validateFile(file);
      const isCsv = file.name.toLowerCase().endsWith('.csv');
      let hash: string | undefined;
      let duplicateOf: string | undefined;
      if (!error) {
        hash = await hashFile(file);
        if (existingHashes.has(hash)) {
          duplicateOf = s.documents.find(d => d.hash === hash)?.fileName;
        }
      }
      stagedList.push({ file, error, hash, duplicateOf, isCsv } as StageFile);
    }
    setStaged(prev => [...prev, ...stagedList]);
  }, [s.documents]);

  const confirmUpload = async () => {
    const valid = staged.filter(st => !st.error);
    if (!valid.length) return;
    setUploading(true);
    setUploadPct(15);

    if (s.backendOnline) {
      try {
        const backendPeriod = toBackendPeriod(s.taxMonth, s.financialYear);
        const backendCategory = CATEGORY_TO_BACKEND[category];
        for (let i = 0; i < valid.length; i += 1) {
          const st = valid[i];
          const form = new FormData();
          form.append('client_id', s.selectedClientId);
          form.append('period', backendPeriod);
          form.append('financial_year', s.financialYear);
          form.append('document_category', backendCategory);
          form.append('file', st.file, st.file.name);
          const resp = await apiUpload<{ document?: Record<string, unknown>; canonical_status?: string; flags?: Array<{ message?: string }> }>(
            '/api/documents/upload',
            form,
          );
          if (!resp?.document) throw new Error('No saved document returned.');
          if (resp.document) {
            const mapped = mapDocFromBackend(
              { ...resp.document, canonical_status: resp.canonical_status, flags: resp.flags },
              s.financialYear,
            );
            if (!s.documents.some(d => d.id === mapped.id)) {
              s.addDocument(mapped);
            }
          }
          setUploadPct(Math.round(((i + 1) / valid.length) * 100));
        }
        await s.syncWorkspace();
        setUploading(false);
        setUploadPct(0);
        setStaged([]);
        return;
      } catch (err) {
        setUploading(false);
        setUploadPct(0);
        window.alert('Upload interrupted. Check received files before retrying. ' + (err as Error).message);
        return;
      }
    }

    await new Promise<void>(resolve => {
      let pct = 20;
      const t = setInterval(() => {
        pct = Math.min(100, pct + 20);
        setUploadPct(pct);
        if (pct >= 100) { clearInterval(t); resolve(); }
      }, 90);
    });
    valid.forEach(st => {
      const isCsv = st.isCsv;
      s.addDocument({
        id: `d${Date.now()}${Math.random().toString(36).slice(2, 6)}`,
        clientId: s.selectedClientId,
        period: s.financialYear,
        category,
        fileName: st.file.name,
        fileSize: st.file.size,
        status: st.duplicateOf ? 'Duplicate' : isCsv ? 'Parsed' : 'Processing Unavailable',
        hash: st.hash,
        addedAt: nowISO(),
        note: st.duplicateOf ? `Identical to existing file "${st.duplicateOf}".` : isCsv ? undefined : 'Preview only — OCR or extraction requires the backend service.',
      });
    });
    s.logActivity('upload', `${valid.length} file(s) uploaded to Document Hub for ${client?.name ?? 'client'} (${category}).`, s.selectedClientId);
    setUploading(false);
    setUploadPct(0);
    setStaged([]);
  };

  const previewCsv = async (st: StageFile) => {
    const text = await st.file.text();
    try {
      setCsvPreview({ name: st.file.name, rows: parseCsvText(text).slice(0, 8) });
    } catch (e) {
      setCsvPreview({ name: st.file.name, rows: [{ Error: String(e) }] });
    }
  };

  const loadSampleDocs = () => {
    const sample = [
      { name: 'purchase_register.csv', category: 'Purchase Register' as DocCategory, status: 'Parsed', rows: 3 },
      { name: 'gstr2b_nov2026.csv', category: 'GSTR-2B Export' as DocCategory, status: 'Parsed', rows: 2 },
      { name: 'sales_register_nov.csv', category: 'Sales Register' as DocCategory, status: 'Received', rows: 0 },
      { name: 'gstr1_nov2026.csv', category: 'GSTR-1' as DocCategory, status: 'Parsed', rows: 12 },
      { name: 'bank_statement_nov.csv', category: 'Bank Statements' as DocCategory, status: 'Parsed', rows: 34 },
    ];
    sample.forEach(x => {
      if (!docs.some(d => d.category === x.category)) {
        s.addDocument({
          id: `d${Date.now()}${Math.random().toString(36).slice(2, 6)}`,
          clientId: s.selectedClientId, period: s.financialYear,
          category: x.category, fileName: x.name, fileSize: 1200 + x.rows * 90,
          status: x.status, addedAt: nowISO(), parsedRows: x.rows || undefined,
        });
      }
    });
    s.logActivity('upload', 'Sample document set loaded for demonstration.', s.selectedClientId);
  };

  const openFollowUp = async () => {
    const fallbackDraft =
      `Subject: Pending documents — ${client?.name ?? 'Client'} (FY ${s.financialYear})\n\nDear ${client?.name ?? 'Client'},\n\nTo proceed with the compliance work for FY ${s.financialYear}, we request the following document(s):\n\n${missing.length ? missing.map(m => `  • ${m}`).join('\n') : '  • (none — checklist complete)'}\n\nKindly share them at your earliest convenience so we can complete verification within the agreed timeline.\n\nRegards,\nEngagement team — ${client?.staff ?? 'CA360 AI'}\n\n[Draft generated from the demo document checklist. This draft has not been sent to anyone.]`;
    setDraft(fallbackDraft);
    setFollowUpOpen(true);
    if (s.backendOnline) {
      try {
        const res = await apiCall<{ draft?: string; mode?: string }>('/api/assistant/followup', {
          method: 'POST',
          body: JSON.stringify({ client_id: s.selectedClientId, period: toBackendPeriod(s.taxMonth, s.financialYear) }),
        });
        if (res?.draft) setDraft('[Draft for CA review • ' + (res.mode === 'live_ai' ? 'AI service' : 'rule-based fallback') + ']\n' + res.draft);
      } catch {
        setDraft('[Backend draft unavailable • local checklist only]\n' + fallbackDraft);
      }
    }
  };

  const iconFor = (name: string) => {
    const ext = name.split('.').pop()?.toLowerCase();
    if (ext === 'csv' || ext === 'xlsx' || ext === 'xls') return <FileSpreadsheet size={16} className="text-teal2-600" />;
    if (ext === 'pdf') return <FileText size={16} className="text-red-500" />;
    return <ImageIcon size={16} className="text-primary-500" />;
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Document Hub"
        subtitle={`Upload, categorise and verify documents for ${client?.name ?? 'the selected client'} — FY ${s.financialYear}. CSV files are parsed in the browser; other formats require backend OCR.`}
        actions={!s.backendOnline && <button className="btn-secondary" onClick={loadSampleDocs}><FileSpreadsheet size={15} /> Load Sample Documents</button>}
      />

      {client && client.status !== 'Archived' && <ClientMail
        key={JSON.stringify([client.id, client.contactEmail, s.financialYear, s.taxMonth])}
        client={client} missing={missing.filter(category => !s.documents.some(d =>
          d.clientId === client.id && d.period === toBackendPeriod(s.taxMonth, s.financialYear) &&
          d.category === category && d.status !== 'Missing'))} />}

      <div className="grid lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 space-y-4">
          <div
            className={`card border-2 border-dashed p-8 text-center transition-colors ${dragOver ? 'border-primary-500 bg-primary-50/50' : 'border-ink-200 dark:border-navy-600'}`}
            onDragOver={e => { e.preventDefault(); setDragOver(true); }}
            onDragLeave={() => setDragOver(false)}
            onDrop={e => { e.preventDefault(); setDragOver(false); addFiles(e.dataTransfer.files); }}
          >
            <Upload size={26} className="mx-auto text-ink-400" />
            <p className="mt-2 text-[14px] font-semibold text-ink-900 dark:text-white">Drag & drop files here</p>
            <p className="text-[12px] text-ink-500 mt-0.5">PDF, CSV, XLSX, JPG, PNG — up to 10 MB each</p>
            <button className="btn-primary mt-3" onClick={() => inputRef.current?.click()}>Select Files</button>
            <input
              ref={inputRef} type="file" multiple hidden
              accept=".pdf,.csv,.xlsx,.xls,.jpg,.jpeg,.png"
              onChange={e => { if (e.target.files) addFiles(e.target.files); e.target.value = ''; }}
            />
          </div>

          {staged.length > 0 && (
            <div className="card p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Staged uploads ({staged.length})</h3>
                <div className="flex items-center gap-2">
                  <select value={category} onChange={e => setCategory(e.target.value as DocCategory)} className="input !h-8 !text-[12px] !w-auto">
                    {DOC_CATEGORIES.map(c => <option key={c}>{c}</option>)}
                  </select>
                  <button className="btn-ghost !px-2" onClick={() => setStaged([])}><X size={15} /></button>
                </div>
              </div>
              {uploading && (
                <div className="mt-2 h-1.5 rounded-full bg-ink-100 overflow-hidden">
                  <div className="h-full bg-primary-500 transition-all" style={{ width: `${uploadPct}%` }} />
                </div>
              )}
              <ul className="mt-3 space-y-2">
                {staged.map((st, i) => (
                  <li key={i} className="flex items-start gap-3 rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                    {iconFor(st.file.name)}
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-medium text-ink-900 dark:text-white truncate">{st.file.name}</p>
                      <p className="text-[11px] text-ink-500 tabular">{(st.file.size / 1024).toFixed(1)} KB{st.hash ? ` • sha256 ${st.hash.slice(0, 10)}…` : ''}</p>
                      {st.error && <p className="mt-1 text-[11px] text-red-600 flex items-center gap-1"><AlertCircle size={11} /> {st.error}</p>}
                      {st.duplicateOf && <p className="mt-1 text-[11px] text-amber-600 flex items-center gap-1"><AlertCircle size={11} /> Duplicate of "{st.duplicateOf}" — will be flagged.</p>}
                      {!st.error && !st.isCsv && !st.duplicateOf && (
                        <p className="mt-1 text-[11px] text-ink-400 flex items-center gap-1"><Info size={11} /> Preview only — extraction requires the backend OCR service.</p>
                      )}
                    </div>
                    <div className="flex gap-1 shrink-0">
                      {st.isCsv && !st.error && <button className="btn-ghost !px-2 !h-8 text-[11px]" onClick={() => previewCsv(st)}>Preview CSV</button>}
                      <button className="btn-ghost !px-2 !h-8 text-red-600" onClick={() => setStaged(staged.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
                    </div>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex justify-end">
                <button className="btn-primary" disabled={uploading || !staged.some(st => !st.error)} onClick={confirmUpload}>
                  {uploading ? `Uploading… ${uploadPct}%` : 'Confirm Upload'}
                </button>
              </div>
            </div>
          )}

          <div className="card">
            <div className="p-4 border-b border-ink-200 dark:border-navy-600 flex items-center justify-between flex-wrap gap-2">
              <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Documents for {client?.name} — FY {s.financialYear}</h3>
              <button className="btn-secondary !h-8 !text-[12px]" disabled={!missing.length} onClick={openFollowUp}>
                Generate Follow-up Draft
              </button>
            </div>
            {docs.length === 0 ? (
              <EmptyState icon={<FileText size={22} />} title="No documents yet" body="Upload files or load the sample document set to populate this list." />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px]">
                  <thead><tr className="border-b border-ink-200 dark:border-navy-600"><th className="th">File</th><th className="th">Category</th><th className="th">Status</th><th className="th">Size</th><th className="th">Added</th><th className="th" /></tr></thead>
                  <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
                    {docs.map(d => (
                      <tr key={d.id} className="row-hover">
                        <td className="td">
                          <div className="flex items-center gap-2 font-medium text-ink-900 dark:text-white">{iconFor(d.fileName)} {d.fileName}</div>
                          {d.note && <div className="text-[11px] text-ink-400 mt-0.5">{d.note}</div>}
                        </td>
                        <td className="td text-ink-600 dark:text-ink-300">{d.category}</td>
                        <td className="td">
                          <Badge tone={d.status === 'Parsed' ? 'green' : d.status === 'Received' ? 'blue' : d.status === 'Duplicate' ? 'amber' : d.status === 'Needs Review' ? 'amber' : 'gray'}>{d.status}</Badge>
                        </td>
                        <td className="td tabular text-ink-500">{(d.fileSize / 1024).toFixed(1)} KB</td>
                        <td className="td tabular text-ink-500">{new Date(d.addedAt).toLocaleDateString('en-IN')}</td>
                        <td className="td text-right">
                          <button className="btn-ghost !px-2 !h-8 text-red-600" title="Remove" onClick={() => s.removeDocument(d.id)}><Trash2 size={14} /></button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <div className="card p-5">
            <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Missing Document Checklist</h3>
            <p className="text-[12px] text-ink-500 mt-0.5">Based on the {client?.engagementType ?? 'engagement'} checklist.</p>
            <ul className="mt-3 space-y-2">
              {engagementChecklist.map(cat => {
                const present = have.has(cat);
                return (
                  <li key={cat} className="flex items-center gap-2 text-[13px]">
                    {present
                      ? <CheckCircle2 size={15} className="text-emerald-600 shrink-0" />
                      : <AlertCircle size={15} className="text-amber-500 shrink-0" />}
                    <span className={present ? 'text-ink-900 dark:text-white' : 'text-ink-500'}>{cat}</span>
                    {!present && <Badge tone="amber" className="ml-auto">Missing</Badge>}
                  </li>
                );
              })}
            </ul>
          </div>

          <div className="card p-5">
            <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">How files are processed</h3>
            <ul className="mt-2 space-y-2 text-[12.5px] text-ink-600 dark:text-ink-300 list-disc pl-4">
              <li><strong>CSV files</strong> are parsed fully in your browser and their rows can feed GST reconciliation and verification.</li>
              <li><strong>PDF, XLSX, JPG and PNG</strong> get a preview only. Text extraction and OCR require the backend service and are marked "Processing Unavailable".</li>
              <li>Files are hashed in-browser to detect duplicate uploads.</li>
              <li>Nothing is sent to any server in demo mode.</li>
            </ul>
            <p className="mt-3 text-[11px] text-ink-400">CSV parsing note: {acceptanceStub}</p>
          </div>
        </div>
      </div>

      <Modal open={!!csvPreview} onClose={() => setCsvPreview(null)} title={`CSV preview — ${csvPreview?.name ?? ''}`} width="max-w-2xl">
        {csvPreview && (
          <div className="overflow-x-auto">
            <table className="w-full text-[12px]">
              <thead><tr className="border-b">
                {Object.keys(csvPreview.rows[0] ?? {}).map(k => <th key={k} className="th">{k}</th>)}
              </tr></thead>
              <tbody>
                {csvPreview.rows.map((r, i) => (
                  <tr key={i} className="border-b border-ink-100 dark:border-navy-700">
                    {Object.keys(csvPreview.rows[0] ?? {}).map(k => <td key={k} className="td tabular">{r[k]}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-[11px] text-ink-400">First 8 rows shown. In demo mode this preview is informational; reconciliation uses loaded sample data.</p>
          </div>
        )}
      </Modal>

      <Modal
        open={followUpOpen} onClose={() => setFollowUpOpen(false)} title="Client Follow-up Draft" width="max-w-xl"
        footer={
          <>
            <button className="btn-secondary" onClick={() => navigator.clipboard?.writeText(draft)}><Copy size={14} /> Copy</button>
            <button className="btn-primary" onClick={() => setFollowUpOpen(false)}>Done</button>
          </>
        }
      >
        <p className="text-[12px] text-ink-500 mb-3">Editable draft. Nothing has been sent — copy it into your own email or portal message.</p>
        <textarea className="input !h-72 font-mono !text-[12px] leading-relaxed" value={draft} onChange={e => setDraft(e.target.value)} />
      </Modal>
    </div>
  );
}
