import { Moon, RotateCcw, Server, ShieldCheck, Sun, Database } from 'lucide-react';
import { useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Modal } from '@/components/ui';
import { API_BASE } from '@/lib/service';
import { useStore } from '@/store/useStore';

export default function Settings() {
  const s = useStore();
  const [resetOpen, setResetOpen] = useState(false);

  return (
    <div className="animate-fade-in max-w-2xl">
      <PageHeader title="Settings" subtitle="Workspace preferences, demo data controls and integration readiness." />

      <div className="space-y-4">
        <div className="card p-5">
          <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Appearance</h3>
          <div className="mt-3 flex items-center justify-between">
            <div>
              <p className="text-[13px] text-ink-900 dark:text-white">Theme</p>
              <p className="text-[12px] text-ink-500">Light for print-friendly review; dark for long working sessions.</p>
            </div>
            <div className="flex rounded-[10px] border border-ink-200 dark:border-navy-600 overflow-hidden">
              <button onClick={() => s.setTheme('light')} className={`px-3 h-9 flex items-center gap-1.5 text-[12.5px] font-semibold ${s.theme === 'light' ? 'bg-navy-900 text-white' : 'text-ink-600 dark:text-ink-300'}`}><Sun size={14} /> Light</button>
              <button onClick={() => s.setTheme('dark')} className={`px-3 h-9 flex items-center gap-1.5 text-[12.5px] font-semibold ${s.theme === 'dark' ? 'bg-navy-900 text-white' : 'text-ink-600 dark:text-ink-300'}`}><Moon size={14} /> Dark</button>
            </div>
          </div>
        </div>

        <div className="card p-5">
          <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Demo workspace</h3>
          <div className="mt-3 flex items-center justify-between gap-4">
            <div>
              <p className="text-[13px] text-ink-900 dark:text-white">Reset demo data</p>
              <p className="text-[12px] text-ink-500">Restores all clients, documents, reconciliations, tasks and reviews to the original synthetic seed state. Your changes in this session are discarded.</p>
            </div>
            <button className="btn-danger shrink-0" onClick={() => setResetOpen(true)}><RotateCcw size={15} /> Reset Demo</button>
          </div>
        </div>

        <div className="card p-5">
          <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Service mode</h3>
          <div className="mt-3 space-y-3 text-[13px] text-ink-600 dark:text-ink-300">
            <p className="flex items-start gap-2.5">
              <Server size={16} className={`${s.backendOnline ? 'text-emerald-600' : 'text-primary-500'} mt-0.5 shrink-0`} />
              <span>
                <strong className="text-ink-900 dark:text-white">
                  {s.backendOnline ? 'FastAPI Backend Connected (Live API Mode).' : 'Demo mode fallback active.'}
                </strong>{' '}
                {s.backendOnline
                  ? `Connected to ${API_BASE || 'same-origin /api proxy'}. Client changes, uploads, reconciliations, tasks, reviews and reports persist to SQLite.`
                  : 'Backend is unreachable or VITE_DEMO_MODE=true; actions run locally from synthetic demo data.'}
              </span>
            </p>
            <p className="flex items-start gap-2.5">
              <Database size={16} className="text-ink-400 mt-0.5 shrink-0" />
              <span><strong className="text-ink-900 dark:text-white">API Configuration.</strong> Endpoint base: <code className="text-[11.5px] bg-ink-100 dark:bg-navy-700 px-1 rounded">{API_BASE || '/api (proxy)'}</code>. No API keys are stored in the frontend.</span>
            </p>
          </div>
        </div>

        <div className="card p-5">
          <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Data & confidentiality</h3>
          <p className="mt-2 text-[12.5px] text-ink-600 dark:text-ink-300 flex items-start gap-2.5">
            <ShieldCheck size={16} className="text-teal2-600 mt-0.5 shrink-0" />
            <span>In demo mode everything stays in your browser's local storage. Do not enter real client names, GSTINs or financial data — the demo identifiers are clearly marked as synthetic.</span>
          </p>
        </div>
      </div>

      <Modal
        open={resetOpen} onClose={() => setResetOpen(false)} title="Reset demo workspace?"
        footer={<><button className="btn-secondary" onClick={() => setResetOpen(false)}>Cancel</button><button className="btn-danger" onClick={() => { s.resetDemo(); setResetOpen(false); }}>Reset everything</button></>}
      >
        <p className="text-[13px] text-ink-600 dark:text-ink-300">
          This restores the original synthetic dataset and clears every change you have made — added clients, uploads, reconciliation results, tasks and reviews. This cannot be undone.
        </p>
      </Modal>
    </div>
  );
}
