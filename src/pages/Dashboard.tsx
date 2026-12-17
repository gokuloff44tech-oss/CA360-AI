import { toBackendPeriod } from '@/lib/backendSync';
import {
  AlertTriangle, ArrowRight, Bot, Building2, CheckCircle2, ClipboardList,
  FileText, Plus, Scale, Upload,
} from 'lucide-react';
import { useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { PageHeader } from '@/components/AppLayout';
import { Badge, Progress } from '@/components/ui';
import { DonutChart } from '@/components/DonutChart';
import { engagementChecklist, draftKey, useStore } from '@/store/useStore';
import { fmtRupeesShort } from '@/lib/recon';

export default function Dashboard() {
  const nav = useNavigate();
  const s = useStore();
  const client = s.clients.find(c => c.id === s.selectedClientId) ?? null;

  const activeClients = s.clients.filter(c => c.status !== 'Archived');
  const scopedDocs = s.documents.filter(d => d.period === s.financialYear);
  const pendingDocs = scopedDocs.filter(d => d.status === 'Received' || d.status === 'Needs Review' || d.status === 'Processing Unavailable').length;
  const recon = s.reconResults[draftKey(s.selectedClientId, toBackendPeriod(s.taxMonth, s.financialYear))] ?? null;
  const openExceptions = recon ? recon.rows.filter(r => r.status !== 'Matched').length : 0;
  const pendingReviews = s.reviews.filter(r => r.status === 'Pending').length;
  const upcomingTasks = s.tasks.filter(t => t.status !== 'Completed').length;

  const readiness = activeClients.map(c => {
    const docs = scopedDocs.filter(d => d.clientId === c.id);
    const have = new Set(docs.map(d => d.category));
    const done = engagementChecklist.filter(cat => have.has(cat)).length;
    return { client: c, pct: Math.round((done / engagementChecklist.length) * 100), missing: engagementChecklist.filter(cat => !have.has(cat)) };
  });

  const donutData = useMemo(() => {
    if (!recon) return [];
    const t = recon.totals;
    return [
      { name: 'Matched', value: t.matched, color: '#16A34A' },
      { name: 'Mismatched', value: t.mismatches, color: '#D97706' },
      { name: 'Missing', value: t.missingIn2b + t.missingInBooks, color: '#DC2626' },
      { name: 'Duplicate', value: t.duplicates, color: '#667085' },
    ].filter(d => d.value > 0);
  }, [recon]);

  const priorityActions = useMemo(() => {
    const actions: { priority: 'High' | 'Medium'; text: string; client: string; due: string; cta: string; to: string }[] = [];
    if (recon) {
      recon.rows.filter(r => r.status === 'Value Mismatch').forEach(r =>
        actions.push({ priority: 'High', text: `Review GST value mismatch on ${r.invoiceId} (${fmtRupeesShort(Math.abs(r.difference))} difference)`, client: client?.name ?? '', due: 'This period', cta: 'Open', to: '/app/gst' }));
      recon.rows.filter(r => r.status === 'Missing in GSTR-2B').forEach(r =>
        actions.push({ priority: 'High', text: `Request invoice evidence for ${r.invoiceId} (missing in GSTR-2B)`, client: client?.name ?? '', due: 'This period', cta: 'Open', to: '/app/gst' }));
    }
    s.auditFindings.filter(f => f.reviewStatus === 'Open' && f.severity === 'High').slice(0, 2).forEach(f =>
      actions.push({ priority: 'High', text: `Audit check • Verify ${f.check.toLowerCase()} — ${f.sourceRecord}`, client: client?.name ?? 'Workspace', due: 'This week', cta: 'Open', to: '/app/audit' }));
    scopedDocs.filter(d => d.status === 'Needs Review' || d.status === 'Processing Unavailable').slice(0, 2).forEach(d =>
      actions.push({ priority: 'Medium', text: `Review client document: ${d.fileName}`, client: s.clients.find(c => c.id === d.clientId)?.name ?? '', due: 'This week', cta: 'Open', to: '/app/documents' }));
    return actions.slice(0, 6);
  }, [recon, s.auditFindings, scopedDocs, client, s.clients]);

  const aiSummary = useMemo(() => {
    if (!recon) {
      return `No GST reconciliation has been run for ${client?.name ?? 'the selected client'} in ${s.financialYear}. Load the sample data on the GST Reconciliation page and run it to see exceptions here.`;
    }
    const t = recon.totals;
    const firstMismatch = recon.rows.find(r => r.status === 'Value Mismatch');
    const firstMissing2b = recon.rows.find(r => r.status === 'Missing in GSTR-2B');
    const parts: string[] = [];
    if (firstMismatch) parts.push(`${t.mismatches === 1 ? 'One invoice has' : `${t.mismatches} invoices have`} a taxable value difference (first: ${firstMismatch.invoiceId}, ${fmtRupeesShort(Math.abs(firstMismatch.difference))})`);
    if (firstMissing2b) parts.push(`${t.missingIn2b === 1 ? 'one invoice is' : `${t.missingIn2b} invoices are`} missing from the supplied GSTR-2B records (first: ${firstMissing2b.invoiceId})`);
    if (openExceptions > t.mismatches + t.missingIn2b) return `${openExceptions} GST rows require review for ${client?.name}. Inspect the reconciliation table for all categories.`;
    if (!parts.length) return `All reconciled invoices for ${client?.name} matched cleanly (${t.matched} matched).`;
    let text = t.mismatches + t.missingIn2b === 1 ? 'One invoice exception requires review' : `${t.mismatches + t.missingIn2b} invoice exceptions require review`;
    text += ` for ${client?.name}. `;
    text += parts[0];
    if (parts[1]) text += `, and ${parts[1]}.`;
    else text += '.';
    return text;
  }, [recon, client, s.financialYear, openExceptions]);

  const summaryCards = [
    { label: 'Total Clients', value: activeClients.length, icon: Building2, to: '/app/clients', tone: 'blue' },
    { label: 'Pending Documents', value: pendingDocs, icon: FileText, to: '/app/documents', tone: 'amber' },
    { label: 'GST exceptions', value: openExceptions, icon: AlertTriangle, to: '/app/gst', tone: 'red' },
    { label: 'Pending CA Reviews', value: pendingReviews, icon: CheckCircle2, to: '/app/reviews', tone: 'teal' },
    { label: 'Upcoming Tasks', value: upcomingTasks, icon: ClipboardList, to: '/app/tasks', tone: 'gray' },
  ] as const;

  const dateStr = new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Practice Overview"
        subtitle={`${dateStr} • Financial Year ${s.financialYear}`}
      />

      <p className="text-sm text-ink-500">GST exceptions cover {client?.name} for {s.taxMonth} only. Open audit findings • {s.auditFindings.filter(f => f.reviewStatus === 'Open').length}</p>
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">
        {summaryCards.map(c => (
          <button
            key={c.label}
            onClick={() => nav(c.to)}
            className="card p-4 text-left hover:shadow-lift hover:-translate-y-0.5 transition-all"
          >
            <div className="flex items-center justify-between">
              <span className="text-[12px] font-medium text-ink-500">{c.label}</span>
              <c.icon size={16} className="text-ink-400" />
            </div>
            <div className="mt-2 text-[26px] font-bold tabular text-ink-900 dark:text-white">{c.value}</div>
          </button>
        ))}
      </div>

      <div className="grid lg:grid-cols-3 gap-4 mt-5">
        <section className="card lg:col-span-2 p-5">
          <h2 className="text-[15px] font-semibold text-ink-900 dark:text-white">Priority Actions</h2>
          {priorityActions.length === 0 ? (
            <p className="text-[13px] text-ink-500 mt-3">No priority actions right now. Run the GST reconciliation and audit verification to generate actionable findings.</p>
          ) : (
            <ul className="mt-3 divide-y divide-ink-200 dark:divide-navy-700">
              {priorityActions.map((a, i) => (
                <li key={i} className="py-3 flex flex-wrap sm:flex-nowrap items-center gap-3">
                  <Badge tone={a.priority === 'High' ? 'red' : 'amber'}>{a.priority}</Badge>
                  <div className="min-w-0 flex-1">
                    <p className="text-[13px] font-medium text-ink-900 dark:text-white truncate">{a.text}</p>
                    <p className="text-[11px] text-ink-500">{a.client} • {a.due}</p>
                  </div>
                  <button onClick={() => nav(a.to)} className="btn-secondary !h-8 !text-[12px] shrink-0">
                    {a.cta} <ArrowRight size={13} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card p-5">
          <h2 className="text-[15px] font-semibold text-ink-900 dark:text-white">Reconciliation Overview</h2>
          {recon ? (
            <>
              <DonutChart data={donutData} />
              <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5">
                {donutData.map(d => (
                  <div key={d.name} className="flex items-center gap-2 text-[12px] text-ink-600 dark:text-ink-300">
                    <span className="h-2.5 w-2.5 rounded-full shrink-0" style={{ background: d.color }} />
                    {d.name} <span className="ml-auto font-semibold tabular text-ink-900 dark:text-white">{d.value}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="text-center py-10">
              <Scale size={26} className="mx-auto text-ink-300" />
              <p className="mt-2 text-[13px] text-ink-500">Run a reconciliation to see matched, mismatched and missing invoices here.</p>
              <button onClick={() => nav('/app/gst')} className="btn-primary mt-3 !h-8 !text-[12px]">Open GST Reconciliation</button>
            </div>
          )}
        </section>
      </div>

      <div className="grid lg:grid-cols-3 gap-4 mt-5">
        <section className="card lg:col-span-2 p-5">
          <h2 className="text-[15px] font-semibold text-ink-900 dark:text-white">Client Readiness</h2>
          <p className="text-[12px] text-ink-500 mt-0.5">Document completion against the engagement checklist.</p>
          <div className="mt-4 space-y-3.5">
            {readiness.map(r => (
              <button key={r.client.id} onClick={() => nav(`/app/clients/${r.client.id}`)} className="w-full text-left group">
                <div className="flex items-center justify-between text-[13px]">
                  <span className="font-medium text-ink-900 dark:text-white group-hover:text-primary-600 transition-colors truncate">{r.client.name}</span>
                  <span className="tabular text-ink-500 shrink-0 ml-3">{r.pct}%</span>
                </div>
                <div className="mt-1.5"><Progress value={r.pct} /></div>
                {r.missing.length > 0 && (
                  <p className="mt-1 text-[11px] text-ink-400">Missing: {r.missing.slice(0, 3).join(', ')}{r.missing.length > 3 ? ` +${r.missing.length - 3} more` : ''}</p>
                )}
              </button>
            ))}
          </div>
        </section>

        <div className="space-y-4">
          <section className="card p-5">
            <h2 className="text-[15px] font-semibold text-ink-900 dark:text-white">Quick Actions</h2>
            <div className="mt-3 grid grid-cols-2 gap-2">
              <button onClick={() => nav('/app/clients')} className="btn-secondary !justify-start !h-10"><Plus size={15} /> Add Client</button>
              <button onClick={() => nav('/app/documents')} className="btn-secondary !justify-start !h-10"><Upload size={15} /> Upload Documents</button>
              <button onClick={() => nav('/app/gst')} className="btn-secondary !justify-start !h-10"><Scale size={15} /> Run GST Check</button>
              <button onClick={() => nav('/app/assistant')} className="btn-secondary !justify-start !h-10"><Bot size={15} /> Ask CA360</button>
              <button onClick={() => nav('/app/tasks')} className="btn-secondary !justify-start !h-10 col-span-2"><ClipboardList size={15} /> Create Task</button>
            </div>
          </section>

          <section className="card p-5">
            <h2 className="text-[15px] font-semibold text-ink-900 dark:text-white">AI Workspace Summary</h2>
            <div className="mt-2 rounded-[10px] border border-primary-100 bg-primary-50/60 dark:bg-navy-700/50 dark:border-navy-600 p-3.5">
              <p className="text-[13px] leading-relaxed text-ink-900 dark:text-white">{aiSummary}</p>
            </div>
            <p className="mt-2 text-[11px] text-ink-400">Deterministic summary generated from current workspace state. Demo response — rule-based, not a live AI model.</p>
          </section>
        </div>
      </div>

      <section className="card p-5 mt-5">
        <div className="flex items-center justify-between">
          <h2 className="text-[15px] font-semibold text-ink-900 dark:text-white">Recent Activity</h2>
          <button onClick={() => nav('/app/activity')} className="text-[12px] font-semibold text-primary-600 hover:underline">View all</button>
        </div>
        <ul className="mt-3 space-y-2.5">
          {s.activity.slice(0, 5).map(a => (
            <li key={a.id} className="flex items-start gap-2.5 text-[13px]">
              <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-primary-500 shrink-0" />
              <span className="text-ink-900 dark:text-white">{a.message}</span>
              <span className="ml-auto text-[11px] text-ink-400 shrink-0 tabular">
                {new Date(a.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
