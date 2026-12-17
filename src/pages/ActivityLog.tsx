import { CheckCircle2, ClipboardList, FileText, Plus, Scale, ScrollText, Upload } from 'lucide-react';
import { PageHeader } from '@/components/AppLayout';
import { useStore } from '@/store/useStore';

const ICONS = {
  upload: Upload, check: Scale, approval: CheckCircle2, task: ClipboardList,
  client: Plus, note: FileText,
} as const;

export default function ActivityLog() {
  const s = useStore();
  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Activity Log"
        subtitle="Chronological record of uploads, checks, approvals and workflow changes in this demo workspace."
      />
      <div className="card p-5">
        <ol className="relative border-l border-ink-200 dark:border-navy-600 ml-3">
          {s.activity.map(a => {
            const Icon = ICONS[a.kind] ?? ScrollText;
            return (
              <li key={a.id} className="ml-5 pb-5 last:pb-0">
                <span className="absolute -left-[13px] flex h-6 w-6 items-center justify-center rounded-full bg-white dark:bg-navy-700 border border-ink-200 dark:border-navy-600 text-primary-600">
                  <Icon size={12} />
                </span>
                <p className="text-[13px] text-ink-900 dark:text-white">{a.message}</p>
                <p className="text-[11px] text-ink-400 mt-0.5 tabular">
                  {new Date(a.at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', timeZoneName: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}
                  {a.clientId ? ` • ${s.clients.find(c => c.id === a.clientId)?.name ?? ''}` : ''}
                </p>
              </li>
            );
          })}
          {!s.activity.length && <li className="ml-5 text-[13px] text-ink-500">No activity recorded yet.</li>}
        </ol>
      </div>
    </div>
  );
}
