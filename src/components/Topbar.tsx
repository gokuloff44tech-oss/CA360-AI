import {
  Bell, CalendarDays, FileText, Menu, Moon, Scale, Search, Sun, ChevronDown,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useStore } from '@/store/useStore';
import { Modal } from '@/components/ui';
import { Building2, ListTodo, ShieldCheck } from 'lucide-react';

const CRUMBS: Record<string, string> = {
  '/app': 'Dashboard',
  '/app/clients': 'Clients',
  '/app/documents': 'Document Hub',
  '/app/gst': 'GST Reconciliation',
  '/app/audit': 'Audit & Verification',
  '/app/assistant': 'CA360 Assistant',
  '/app/regulatory': 'Regulatory Updates',
  '/app/calendar': 'Compliance Calendar',
  '/app/tasks': 'Tasks & Workflow',
  '/app/reviews': 'Review Queue',
  '/app/reports': 'Reports',
  '/app/activity': 'Activity Log',
  '/app/settings': 'Settings',
  '/app/help': 'Help',
};

export function Topbar({ onOpenSidebar }: { onOpenSidebar: () => void }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { clients, selectedClientId, setClient, financialYear, setYear, theme, setTheme, tasks, documents, auditFindings, reconResults } = useStore();
  const [searchOpen, setSearchOpen] = useState(false);
  const [q, setQ] = useState('');
  const [clientOpen, setClientOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const client = clients.find(c => c.id === selectedClientId);
  const crumb = CRUMBS[location.pathname] ?? 'Workspace';

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, []);

  useEffect(() => {
    if (searchOpen) setTimeout(() => inputRef.current?.focus(), 30);
  }, [searchOpen]);

  const results = useMemo(() => {
    const term = q.trim().toLowerCase();
    if (!term) return [];
    const out: { label: string; sub: string; to: string; icon: typeof Search }[] = [];
    clients.forEach(c => {
      if (c.name.toLowerCase().includes(term) || c.gstin.toLowerCase().includes(term))
        out.push({ label: c.name, sub: `Client — ${c.gstin}`, to: `/app/clients/${c.id}`, icon: Building2 });
    });
    documents.forEach(d => {
      if (d.fileName.toLowerCase().includes(term))
        out.push({ label: d.fileName, sub: `Document — ${d.category}`, to: '/app/documents', icon: FileText });
    });
    tasks.forEach(t => {
      if (t.title.toLowerCase().includes(term))
        out.push({ label: t.title, sub: `Task — ${t.status}`, to: '/app/tasks', icon: ListTodo });
    });
    Object.values(reconResults).forEach(r => {
      r.rows.forEach(exc => {
        if (exc.invoiceId.toLowerCase().includes(term))
          out.push({ label: `${exc.invoiceId} — ${exc.status}`, sub: `GST exception — ${clients.find(c => c.id === r.clientId)?.name ?? ''}`, to: '/app/gst', icon: Scale });
      });
    });
    auditFindings.forEach(f => {
      if (f.sourceRecord.toLowerCase().includes(term) || f.check.toLowerCase().includes(term))
        out.push({ label: f.check, sub: `Audit finding — ${f.sourceRecord}`, to: '/app/audit', icon: ShieldCheck });
    });
    return out.slice(0, 10);
  }, [q, clients, documents, tasks, reconResults, auditFindings]);

  const notifications = useMemo(() => {
    const notes: { text: string; to: string }[] = [];
    const pendingDocs = documents.filter(d => d.status === 'Needs Review').length;
    const openFindings = auditFindings.filter(f => f.reviewStatus === 'Open').length;
    const dueTasks = tasks.filter(t => t.status !== 'Completed').length;
    if (pendingDocs) notes.push({ text: `${pendingDocs} document${pendingDocs > 1 ? 's' : ''} need review in the Document Hub.`, to: '/app/documents' });
    if (openFindings) notes.push({ text: `${openFindings} audit finding${openFindings > 1 ? 's' : ''} awaiting review.`, to: '/app/audit' });
    if (dueTasks) notes.push({ text: `${dueTasks} open task${dueTasks > 1 ? 's' : ''} in the workflow board.`, to: '/app/tasks' });
    return notes;
  }, [documents, auditFindings, tasks]);

  return (
    <header className="sticky top-0 z-30 h-16 bg-white/90 dark:bg-navy-800/90 backdrop-blur border-b border-ink-200 dark:border-navy-700 flex items-center gap-2 px-4 lg:px-6 no-print">
      <button className="lg:hidden btn-ghost !px-2" onClick={onOpenSidebar} aria-label="Open menu">
        <Menu size={20} />
      </button>
      <div className="hidden md:block text-[13px] text-ink-500">
        Workspace <span className="mx-1 text-ink-300">/</span>
        <span className="font-semibold text-ink-900 dark:text-white">{crumb}</span>
      </div>

      <div className="flex-1" />

      <button
        onClick={() => setSearchOpen(true)}
        className="hidden sm:flex items-center gap-2 h-9 w-56 lg:w-72 rounded-[10px] border border-ink-200 dark:border-navy-600 bg-ink-100/60 dark:bg-navy-900/60 px-3 text-[13px] text-ink-400 hover:border-ink-300 transition"
      >
        <Search size={15} />
        <span className="flex-1 text-left">Search…</span>
        <kbd className="hidden lg:inline-flex items-center rounded border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-700 px-1.5 text-[10px] font-semibold text-ink-500">Ctrl K</kbd>
      </button>

      <div className="relative hidden md:block">
        <button
          onClick={() => setClientOpen(o => !o)}
          className="flex items-center gap-2 h-9 rounded-[10px] border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-900/60 px-3 text-[13px] font-medium text-ink-900 dark:text-white hover:border-ink-300 max-w-[220px]"
        >
          <Building2 size={15} className="text-primary-500 shrink-0" />
          <span className="truncate">{client?.name ?? 'Select client'}</span>
          <ChevronDown size={14} className="text-ink-400 shrink-0" />
        </button>
        {clientOpen && (
          <>
            <div className="fixed inset-0 z-10" onClick={() => setClientOpen(false)} />
            <div className="absolute right-0 top-10 z-20 w-72 rounded-xl border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-800 shadow-lift py-1.5 max-h-80 overflow-y-auto">
              {clients.filter(c => c.status !== 'Archived').map(c => (
                <button
                  key={c.id}
                  onClick={() => { setClient(c.id); setClientOpen(false); }}
                  className={`w-full text-left px-3.5 py-2 text-[13px] hover:bg-ink-100 dark:hover:bg-navy-700 ${c.id === selectedClientId ? 'font-semibold text-primary-600' : 'text-ink-900 dark:text-white'}`}
                >
                  {c.name}
                  <div className="text-[11px] text-ink-400 font-normal">{c.gstin}</div>
                </button>
              ))}
            </div>
          </>
        )}
      </div>

      <select
        value={financialYear}
        onChange={e => setYear(e.target.value)}
        className="hidden md:block h-9 rounded-[10px] border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-900/60 px-2 text-[13px] font-medium text-ink-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-primary-500/30"
        aria-label="Financial year"
      >
        <option value="2026-27">FY 2026–27</option>
        <option value="2025-26">FY 2025–26</option>
      </select>

      <div className="relative">
        <button onClick={() => setNotifOpen(o => !o)} className="btn-ghost relative !px-2" aria-label="Notifications">
          <Bell size={18} />
          {notifications.length > 0 && (
            <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-red-500" />
          )}
        </button>
        {notifOpen && (
          <>
            <div className="fixed inset-0 z-10" onClick={() => setNotifOpen(false)} />
            <div className="absolute right-0 top-11 z-20 w-80 rounded-xl border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-800 shadow-lift p-2">
              {notifications.length === 0 && <div className="px-3 py-4 text-[13px] text-ink-500">No new notifications.</div>}
              {notifications.map((n, i) => (
                <button
                  key={i}
                  onClick={() => { navigate(n.to); setNotifOpen(false); }}
                  className="w-full text-left rounded-lg px-3 py-2.5 text-[13px] text-ink-900 dark:text-white hover:bg-ink-100 dark:hover:bg-navy-700"
                >
                  {n.text}
                </button>
              ))}
            </div>
          </>
        )}
      </div>

      <button
        onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
        className="btn-ghost !px-2"
        aria-label="Toggle theme"
      >
        {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
      </button>

      <button
        onClick={() => navigate('/app/settings')}
        className="h-9 w-9 rounded-full bg-navy-900 text-white text-[12px] font-bold flex items-center justify-center shrink-0"
        aria-label="Profile"
        title="Priya Raghavan — Partner"
      >
        PR
      </button>

      <Modal open={searchOpen} onClose={() => setSearchOpen(false)} title="Search workspace" width="max-w-xl">
        <input
          ref={inputRef}
          value={q}
          onChange={e => setQ(e.target.value)}
          placeholder="Search clients, invoices, documents, tasks…"
          className="input !h-11 text-[14px]"
          autoFocus
        />
        <div className="mt-3 space-y-1">
          {q && results.length === 0 && <div className="text-[13px] text-ink-500 px-1 py-3">No matches found.</div>}
          {results.map((r, i) => (
            <button
              key={i}
              onClick={() => { navigate(r.to); setSearchOpen(false); setQ(''); }}
              className="w-full flex items-center gap-3 rounded-[10px] px-3 py-2.5 hover:bg-ink-100 dark:hover:bg-navy-700 text-left"
            >
              <r.icon size={16} className="text-primary-500 shrink-0" />
              <span className="min-w-0">
                <span className="block text-[13px] font-medium text-ink-900 dark:text-white truncate">{r.label}</span>
                <span className="block text-[11px] text-ink-500 truncate">{r.sub}</span>
              </span>
            </button>
          ))}
          {!q && (
            <div className="text-[12px] text-ink-500 px-1 pt-1">
              Search covers clients, invoices, documents, tasks and audit findings in the demo workspace.
            </div>
          )}
        </div>
      </Modal>
    </header>
  );
}
