import { ArrowLeft, Building2, Mail, MapPin, Phone } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { Badge, Progress } from '@/components/ui';
import { engagementChecklist, useStore } from '@/store/useStore';
import { draftKey } from '@/store/useStore';
import { fmtRupeesShort } from '@/lib/recon';

const TABS = ['Overview', 'Documents', 'GST', 'Audit', 'Tasks', 'Reports', 'Activity'] as const;

export default function ClientDetail() {
  const { clientId } = useParams();
  const nav = useNavigate();
  const s = useStore();
  const [tab, setTab] = useState<(typeof TABS)[number]>('Overview');

  const client = s.clients.find(c => c.id === clientId);
  useEffect(() => {
    if (client && s.selectedClientId !== client.id) s.setClient(client.id);
  });
  if (!client) {
    return <div className="p-8 text-[13px] text-ink-500">Client not found. <button className="text-primary-600 underline" onClick={() => nav('/app/clients')}>Back to Clients</button></div>;
  }

  const docs = s.documents.filter(d => d.clientId === client.id);
  const have = new Set(docs.map(d => d.category));
  const missing = engagementChecklist.filter(c => !have.has(c));
  const pct = Math.round(((engagementChecklist.length - missing.length) / engagementChecklist.length) * 100);
  const recon = s.reconResults[draftKey(client.id, s.financialYear)] ?? null;
  const tasks = s.tasks.filter(t => t.clientId === client.id);
  const activity = s.activity.filter(a => a.clientId === client.id);
  const openIssues = (recon ? recon.rows.filter(r => r.status !== 'Matched').length : 0) + s.auditFindings.filter(f => f.reviewStatus === 'Open').length;

  return (
    <div className="animate-fade-in">
      <button onClick={() => nav('/app/clients')} className="flex items-center gap-1.5 text-[12px] font-semibold text-ink-500 hover:text-primary-600 mb-3">
        <ArrowLeft size={14} /> All clients
      </button>

      <div className="card p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-4">
            <span className="h-12 w-12 rounded-xl bg-primary-50 text-primary-600 dark:bg-navy-700 flex items-center justify-center"><Building2 size={22} /></span>
            <div>
              <h1 className="text-[20px] font-bold text-ink-900 dark:text-white">{client.name}</h1>
              <p className="text-[13px] text-ink-500">{client.businessType} • {client.city}</p>
              <div className="mt-2 flex flex-wrap gap-2 text-[12px] text-ink-600 dark:text-ink-300">
                <span className="inline-flex items-center gap-1"><MapPin size={13} className="text-ink-400" /> GSTIN: <span className="tabular">{client.gstin}</span></span>
                <span className="inline-flex items-center gap-1"><Mail size={13} className="text-ink-400" /> {client.contactEmail}</span>
                <span className="inline-flex items-center gap-1"><Phone size={13} className="text-ink-400" /> {client.contactPhone}</span>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Badge tone={client.status === 'Active' ? 'green' : client.status === 'Onboarding' ? 'amber' : 'gray'}>{client.status}</Badge>
            <Badge tone="blue">{client.engagementType}</Badge>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
            <div className="text-[11px] font-semibold uppercase text-ink-500">Document completion</div>
            <div className="mt-1.5 flex items-center gap-2"><Progress value={pct} /><span className="tabular text-[13px] font-bold text-ink-900 dark:text-white">{pct}%</span></div>
          </div>
          <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
            <div className="text-[11px] font-semibold uppercase text-ink-500">Open issues</div>
            <div className="mt-1 text-[20px] font-bold tabular text-ink-900 dark:text-white">{openIssues}</div>
          </div>
          <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
            <div className="text-[11px] font-semibold uppercase text-ink-500">Open tasks</div>
            <div className="mt-1 text-[20px] font-bold tabular text-ink-900 dark:text-white">{tasks.filter(t => t.status !== 'Completed').length}</div>
          </div>
          <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
            <div className="text-[11px] font-semibold uppercase text-ink-500">Assigned staff</div>
            <div className="mt-1 text-[14px] font-semibold text-ink-900 dark:text-white">{client.staff}</div>
          </div>
        </div>
      </div>

      <div className="mt-5 flex gap-1 overflow-x-auto border-b border-ink-200 dark:border-navy-700">
        {TABS.map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`px-4 py-2.5 text-[13px] font-semibold whitespace-nowrap border-b-2 -mb-px transition-colors ${
              tab === t ? 'border-primary-500 text-primary-600' : 'border-transparent text-ink-500 hover:text-ink-900 dark:hover:text-white'
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="card p-5 mt-4">
        {tab === 'Overview' && (
          <div className="space-y-3 text-[13px] text-ink-600 dark:text-ink-300">
            <p><strong className="text-ink-900 dark:text-white">Engagement:</strong> {client.engagementType} • Financial Year {s.financialYear}</p>
            <p><strong className="text-ink-900 dark:text-white">Missing documents:</strong> {missing.length ? missing.join(', ') : 'None — checklist complete.'}</p>
            <p><strong className="text-ink-900 dark:text-white">GST reconciliation:</strong> {recon
              ? `Last run ${new Date(recon.ranAt).toLocaleDateString('en-IN')} — ${recon.totals.matched} matched, ${recon.totals.mismatches} mismatches, ${recon.totals.missingIn2b} missing in GSTR-2B. Books ${fmtRupeesShort(recon.totals.booksTotal)} vs GSTR-2B ${fmtRupeesShort(recon.totals.gstr2bTotal)}.`
              : 'Not yet run for the selected period.'}</p>
            <div className="flex gap-2 pt-2">
              <button className="btn-primary" onClick={() => nav('/app/gst')}>Open GST Reconciliation</button>
              <button className="btn-secondary" onClick={() => nav('/app/documents')}>Manage Documents</button>
            </div>
          </div>
        )}

        {tab === 'Documents' && (
          <table className="w-full">
            <thead><tr className="border-b border-ink-200 dark:border-navy-600"><th className="th">File</th><th className="th">Category</th><th className="th">Status</th><th className="th">Added</th></tr></thead>
            <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
              {docs.map(d => (
                <tr key={d.id} className="row-hover">
                  <td className="td font-medium text-ink-900 dark:text-white">{d.fileName}</td>
                  <td className="td text-ink-600 dark:text-ink-300">{d.category}</td>
                  <td className="td"><Badge tone={d.status === 'Parsed' ? 'green' : d.status === 'Received' ? 'blue' : d.status === 'Duplicate' ? 'amber' : 'gray'}>{d.status}</Badge></td>
                  <td className="td tabular text-ink-500">{new Date(d.addedAt).toLocaleDateString('en-IN')}</td>
                </tr>
              ))}
              {!docs.length && <tr><td className="td text-ink-500" colSpan={4}>No documents uploaded yet.</td></tr>}
            </tbody>
          </table>
        )}

        {tab === 'GST' && (
          <div>
            {recon ? (
              <table className="w-full">
                <thead><tr className="border-b border-ink-200 dark:border-navy-600"><th className="th">Invoice</th><th className="th">Books</th><th className="th">GSTR-2B</th><th className="th">Difference</th><th className="th">Status</th></tr></thead>
                <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
                  {recon.rows.map(r => (
                    <tr key={r.id} className="row-hover">
                      <td className="td font-medium tabular">{r.invoiceId}</td>
                      <td className="td tabular">{r.booksValue !== null ? fmtRupeesShort(r.booksValue) : '—'}</td>
                      <td className="td tabular">{r.gstr2bValue !== null ? fmtRupeesShort(r.gstr2bValue) : 'Missing'}</td>
                      <td className="td tabular">{r.difference ? fmtRupeesShort(Math.abs(r.difference)) : '—'}</td>
                      <td className="td"><Badge tone={r.status === 'Matched' ? 'green' : r.status === 'Value Mismatch' ? 'amber' : 'red'}>{r.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="text-[13px] text-ink-500">No reconciliation results for {s.financialYear} yet. <button className="text-primary-600 underline" onClick={() => nav('/app/gst')}>Run reconciliation</button>.</p>
            )}
          </div>
        )}

        {tab === 'Audit' && (
          <div className="space-y-2.5">
            {s.auditFindings.map(f => (
              <div key={f.id} className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3.5">
                <div className="flex items-center gap-2">
                  <Badge tone={f.severity === 'High' ? 'red' : f.severity === 'Medium' ? 'amber' : 'gray'}>{f.severity}</Badge>
                  <span className="text-[13px] font-semibold text-ink-900 dark:text-white">{f.check}</span>
                  <Badge tone={f.reviewStatus === 'Open' ? 'blue' : 'green'} className="ml-auto">{f.reviewStatus}</Badge>
                </div>
                <p className="mt-1.5 text-[12.5px] text-ink-600 dark:text-ink-300">{f.explanation}</p>
              </div>
            ))}
            <button className="btn-secondary mt-2" onClick={() => nav('/app/audit')}>Open Audit & Verification</button>
          </div>
        )}

        {tab === 'Tasks' && (
          <ul className="divide-y divide-ink-100 dark:divide-navy-700">
            {tasks.map(t => (
              <li key={t.id} className="py-2.5 flex items-center gap-3">
                <Badge tone={t.priority === 'High' ? 'red' : t.priority === 'Medium' ? 'amber' : 'gray'}>{t.priority}</Badge>
                <span className="text-[13px] font-medium text-ink-900 dark:text-white flex-1">{t.title}</span>
                <Badge tone={t.status === 'Completed' ? 'green' : 'blue'}>{t.status}</Badge>
                <span className="tabular text-[12px] text-ink-500 w-24 text-right">{t.dueDate}</span>
              </li>
            ))}
            {!tasks.length && <li className="py-3 text-[13px] text-ink-500">No tasks for this client.</li>}
          </ul>
        )}

        {tab === 'Reports' && (
          <div className="text-[13px] text-ink-600 dark:text-ink-300">
            <p>Generate a printable reconciliation and readiness report for this client.</p>
            <button className="btn-primary mt-3" onClick={() => nav('/app/reports')}>Open Reports</button>
          </div>
        )}

        {tab === 'Activity' && (
          <ul className="space-y-2.5">
            {activity.map(a => (
              <li key={a.id} className="flex items-start gap-2.5 text-[13px]">
                <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-primary-500 shrink-0" />
                <span className="text-ink-900 dark:text-white">{a.message}</span>
                <span className="ml-auto text-[11px] text-ink-400 tabular shrink-0">{new Date(a.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>
              </li>
            ))}
            {!activity.length && <li className="text-[13px] text-ink-500">No recorded activity for this client yet.</li>}
          </ul>
        )}
      </div>
    </div>
  );
}
