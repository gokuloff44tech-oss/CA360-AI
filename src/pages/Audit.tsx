import { AlertTriangle, CheckCircle2, Info, Play, ShieldCheck, ShieldAlert } from 'lucide-react';
import { useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState } from '@/components/ui';
import { auditDataset, auditDatasetRupees } from '@/data/seed';
import { runAuditChecks } from '@/lib/recon';
import { useStore } from '@/store/useStore';
import { mapAuditFindingFromBackend, toBackendPeriod } from '@/lib/backendSync';
import { apiCall } from '@/lib/service';
import type { AuditFinding } from '@/types';

export default function Audit() {
  const s = useStore();
  const [running, setRunning] = useState(false);
  const [filter, setFilter] = useState<'All' | 'Open' | 'Approved' | 'Rejected'>('All');

  const findings = s.auditFindings.filter(f => filter === 'All' || f.reviewStatus === filter);

  const run = async () => {
    setRunning(true);
    if (s.backendOnline) {
      try {
        const res = await apiCall<{ findings?: Array<Record<string, unknown>> }>('/api/verify', {
          method: 'POST',
          body: JSON.stringify({ client_id: s.selectedClientId, period: toBackendPeriod(s.taxMonth, s.financialYear) }),
        });
        const now = useStore.getState();
        if (now.selectedClientId !== s.selectedClientId || now.taxMonth !== s.taxMonth || now.financialYear !== s.financialYear) {
          setRunning(false);
          return;
        }
        if (Array.isArray(res?.findings)) {
          s.setAuditFindings(res.findings.map(mapAuditFindingFromBackend), true);
          await s.syncWorkspace();
          setRunning(false);
          return;
        }
        throw new Error('Missing verification result');
      } catch (error) {
        setRunning(false);
        window.alert('Verification failed. ' + (error as Error).message);
        return;
      }
    }
    await new Promise(r => setTimeout(r, 450));
    s.runAudit();
    setRunning(false);
  };

  const setReview = (f: AuditFinding, status: AuditFinding['reviewStatus']) => {
    s.updateAuditFinding(f.id, { reviewStatus: status });
    s.logActivity('approval', `Audit finding "${f.check}" — ${f.sourceRecord} marked ${status.toLowerCase()}.`);
    if (status === 'Approved') {
      const fk = `audit:${f.id}`;
      if (!s.reviews.some(r => r.findingKey === fk)) {
        s.addReview({
          clientId: s.selectedClientId,
          finding: `Audit finding: ${f.check} — ${f.sourceRecord}`,
          evidence: f.evidence,
          recommendation: f.recommendedAction,
          proposedAction: f.recommendedAction,
          findingKey: fk,
        });
      }
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Audit & Verification"
        subtitle="Rule-based verification checks executed on the workspace dataset. These checks do not constitute a statutory audit or certified audit opinion."
        actions={
          <button className="btn-primary" disabled={running} onClick={run}>
            <Play size={15} /> {running ? 'Running checks…' : 'Run Verification'}
          </button>
        }
      />

      {!s.auditRan && !running ? (
        <div className="card">
          <EmptyState
            icon={<ShieldCheck size={24} />}
            title="Verification not yet run"
            body="Run the rule-based verification to check the synthetic audit dataset for duplicates, missing invoice numbers, missing fields, invalid values and arithmetic anomalies."
            action={<button className="btn-primary" onClick={run}><Play size={15} /> Run Verification</button>}
          />
        </div>
      ) : (
        <>
          <div className="card p-4 flex flex-wrap items-center gap-2">
            {(['All', 'Open', 'Approved', 'Rejected'] as const).map(f => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                className={`h-8 px-3 rounded-full text-[12px] font-semibold border transition ${
                  filter === f ? 'bg-navy-900 text-white border-navy-900' : 'bg-white dark:bg-navy-700 text-ink-600 dark:text-ink-200 border-ink-200 dark:border-navy-600'
                }`}
              >
                {f}
              </button>
            ))}
            <span className="ml-auto text-[12px] text-ink-500">
              {s.auditFindings.length} finding{s.auditFindings.length === 1 ? '' : 's'} • executed {s.auditRan ? 'locally on the synthetic audit dataset' : ''}
            </span>
          </div>

          <div className="mt-4 space-y-3">
            {running && (
              <div className="card p-4 text-[13px] text-ink-600 dark:text-ink-300 flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-primary-500 animate-pulse" /> Executing rule-based checks…
              </div>
            )}
            {!running && findings.length === 0 && (
              <div className="card"><EmptyState icon={<CheckCircle2 size={22} />} title="No findings in this view" body="No verification findings match the current filter." /></div>
            )}
            {!running && findings.map(f => (
              <div key={f.id} className="card p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={f.severity === 'High' ? 'red' : f.severity === 'Medium' ? 'amber' : 'gray'}>
                    {f.severity === 'High' ? <ShieldAlert size={12} /> : f.severity === 'Medium' ? <AlertTriangle size={12} /> : <Info size={12} />}
                    {f.severity} severity
                  </Badge>
                  <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">{f.check}</h3>
                  <Badge tone={f.reviewStatus === 'Open' ? 'blue' : f.reviewStatus === 'Approved' ? 'green' : f.reviewStatus === 'Rejected' ? 'red' : 'teal'} className="ml-auto">{f.reviewStatus}</Badge>
                </div>
                <dl className="mt-3 grid md:grid-cols-2 gap-3 text-[12.5px]">
                  <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                    <dt className="text-[10.5px] font-semibold uppercase text-ink-500">Source record</dt>
                    <dd className="mt-0.5 text-ink-900 dark:text-white tabular">{f.sourceRecord}</dd>
                    <dt className="mt-2 text-[10.5px] font-semibold uppercase text-ink-500">Explanation</dt>
                    <dd className="mt-0.5 text-ink-600 dark:text-ink-300">{f.explanation}</dd>
                  </div>
                  <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                    <dt className="text-[10.5px] font-semibold uppercase text-ink-500">Supporting evidence</dt>
                    <dd className="mt-0.5 text-ink-600 dark:text-ink-300">{f.evidence}</dd>
                    <dt className="mt-2 text-[10.5px] font-semibold uppercase text-ink-500">Recommended action</dt>
                    <dd className="mt-0.5 text-ink-600 dark:text-ink-300">{f.recommendedAction}</dd>
                  </div>
                </dl>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className="btn-success !h-8 !text-[12px]" onClick={() => setReview(f, 'Approved')}>Approve</button>
                  <button className="btn-danger !h-8 !text-[12px]" onClick={() => setReview(f, 'Rejected')}>Reject</button>
                  <button className="btn-secondary !h-8 !text-[12px]" onClick={() => setReview(f, 'Investigating')}>Mark as Investigating</button>
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
