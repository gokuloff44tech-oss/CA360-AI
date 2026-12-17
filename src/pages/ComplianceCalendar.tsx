import { CalendarDays, ChevronLeft, ChevronRight, Plus, Info } from 'lucide-react';
import { useMemo, useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState, Modal } from '@/components/ui';
import { useStore } from '@/store/useStore';
import type { CalendarEvent } from '@/types';

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

function monthGrid(year: number, month: number) {
  const first = new Date(year, month, 1);
  const startDay = (first.getDay() + 6) % 7; // Monday-first
  const days = new Date(year, month + 1, 0).getDate();
  const cells: (number | null)[] = Array(startDay).fill(null);
  for (let d = 1; d <= days; d++) cells.push(d);
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}

const iso = (y: number, m: number, d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;

export default function ComplianceCalendar() {
  const s = useStore();
  const today = new Date();
  const [year, setYear] = useState(today.getFullYear());
  const [month, setMonth] = useState(today.getMonth());
  const [view, setView] = useState<'calendar' | 'list'>('calendar');
  const [clientFilter, setClientFilter] = useState('All');
  const [statusFilter, setStatusFilter] = useState('All');
  const [addOpen, setAddOpen] = useState(false);
  const [edit, setEdit] = useState<CalendarEvent | null>(null);
  const [form, setForm] = useState({ date: iso(today.getFullYear(), today.getMonth(), today.getDate()), title: '', clientId: '', reminder: 'None' });

  const clientName = (id: string | null) => s.clients.find(c => c.id === id)?.name ?? '—';

  const eventsWithTasks: CalendarEvent[] = useMemo(() => {
    const fromTasks: CalendarEvent[] = s.tasks
      .filter(t => t.status !== 'Completed' && t.clientId)
      .map(t => ({
        id: `task-${t.id}`, date: t.dueDate, title: `Task due: ${t.title}`,
        clientId: t.clientId, kind: 'Task Due' as const, reminder: 'None' as const, taskId: t.id,
      }));
    return [...s.calendar, ...fromTasks];
  }, [s.calendar, s.tasks]);

  const filtered = eventsWithTasks.filter(e =>
    (clientFilter === 'All' || e.clientId === clientFilter) &&
    (statusFilter === 'All' || e.kind === statusFilter),
  );

  const cells = monthGrid(year, month);
  const monthEvents = (d: number) => filtered.filter(e => e.date === iso(year, month, d));

  const prev = () => { if (month === 0) { setMonth(11); setYear(y => y - 1); } else setMonth(m => m - 1); };
  const next = () => { if (month === 11) { setMonth(0); setYear(y => y + 1); } else setMonth(m => m + 1); };
  const goToday = () => { setYear(today.getFullYear()); setMonth(today.getMonth()); };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Compliance Calendar"
        subtitle="Internal office deadlines and task due dates. Internal deadlines are your office's own planning entries — not verified statutory due dates."
        actions={
          <>
            <div className="flex rounded-[10px] border border-ink-200 dark:border-navy-600 overflow-hidden">
              {(['calendar', 'list'] as const).map(v => (
                <button key={v} onClick={() => setView(v)} className={`px-3 h-9 text-[12.5px] font-semibold capitalize ${view === v ? 'bg-navy-900 text-white' : 'text-ink-600 dark:text-ink-300'}`}>{v}</button>
              ))}
            </div>
            <button className="btn-primary" onClick={() => { setForm({ ...form, date: iso(year, month, today.getDate()) }); setAddOpen(true); }}><Plus size={15} /> Add Internal Deadline</button>
          </>
        }
      />

      <div className="card p-3 flex flex-wrap items-center gap-2 mb-4">
        <button className="btn-ghost !px-2" onClick={prev} aria-label="Previous month"><ChevronLeft size={17} /></button>
        <span className="text-[14px] font-semibold text-ink-900 dark:text-white w-40 text-center">{MONTHS[month]} {year}</span>
        <button className="btn-ghost !px-2" onClick={next} aria-label="Next month"><ChevronRight size={17} /></button>
        <button className="btn-secondary !h-9" onClick={goToday}>Today</button>
        <div className="flex-1" />
        <select value={clientFilter} onChange={e => setClientFilter(e.target.value)} className="input !w-auto">
          <option value="All">All clients</option>
          {s.clients.filter(c => c.status !== 'Archived').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)} className="input !w-auto">
          <option value="All">All types</option>
          <option value="Internal Deadline">Internal deadlines</option>
          <option value="Task Due">Task due dates</option>
        </select>
      </div>

      {view === 'calendar' ? (
        <div className="card p-3">
          <div className="grid grid-cols-7 text-center text-[11px] font-semibold uppercase text-ink-500 pb-1.5">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => <div key={d}>{d}</div>)}
          </div>
          <div className="grid grid-cols-7 gap-1">
            {cells.map((d, i) => {
              const inMonth = d !== null;
              const isToday = inMonth && d === today.getDate() && month === today.getMonth() && year === today.getFullYear();
              const evs = inMonth ? monthEvents(d) : [];
              return (
                <div
                  key={i}
                  className={`min-h-[92px] rounded-[8px] border p-1.5 text-left ${
                    inMonth ? 'border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-800' : 'border-transparent bg-ink-100/40 dark:bg-navy-900/40'
                  } ${isToday ? 'ring-2 ring-primary-500' : ''}`}
                >
                  {inMonth && <span className={`text-[11px] tabular font-semibold ${isToday ? 'text-primary-600' : 'text-ink-500'}`}>{d}</span>}
                  <div className="mt-0.5 space-y-0.5">
                    {evs.slice(0, 2).map(e => (
                      <button
                        key={e.id}
                        onClick={() => e.kind === 'Internal Deadline' ? setEdit(e) : s.updateTask(e.taskId!, { status: 'Completed' })}
                        title={e.title}
                        className={`block w-full text-left rounded px-1.5 py-0.5 text-[10px] font-medium truncate ${
                          e.kind === 'Task Due' ? 'bg-blue-50 text-blue-700 dark:bg-navy-700 dark:text-blue-300' : 'bg-amber-50 text-amber-700 dark:bg-navy-700 dark:text-amber-300'
                        }`}
                      >
                        {e.title}
                      </button>
                    ))}
                    {evs.length > 2 && <span className="text-[10px] text-ink-400 px-1">+{evs.length - 2} more</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="card p-2">
          {filtered.length === 0 ? (
            <EmptyState icon={<CalendarDays size={22} />} title="No entries" body="No deadlines or task due dates match the current filters." />
          ) : (
            <ul className="divide-y divide-ink-100 dark:divide-navy-700">
              {filtered.sort((a, b) => a.date.localeCompare(b.date)).map(e => (
                <li key={e.id} className="py-2.5 px-2 flex items-center gap-3">
                  <span className="tabular text-[12px] text-ink-500 w-24 shrink-0">{new Date(e.date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}</span>
                  <Badge tone={e.kind === 'Task Due' ? 'blue' : 'amber'}>{e.kind}</Badge>
                  <span className="text-[13px] font-medium text-ink-900 dark:text-white flex-1 truncate">{e.title}</span>
                  <span className="text-[12px] text-ink-500 hidden md:block">{clientName(e.clientId)}</span>
                  {e.kind === 'Internal Deadline' && (
                    <button className="btn-ghost !h-8 !text-[12px]" onClick={() => setEdit(e)}>Edit</button>
                  )}
                  {e.kind === 'Task Due' && e.taskId && (
                    <button className="btn-success !h-8 !text-[12px]" onClick={() => s.updateTask(e.taskId!, { status: 'Completed' })}>Complete</button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="card p-4 mt-4 flex items-start gap-3">
        <Info size={16} className="text-primary-500 shrink-0 mt-0.5" />
        <p className="text-[12.5px] text-ink-600 dark:text-ink-300">
          Blue entries are task due dates synced from the Tasks &amp; Workflow board. Amber entries are internal office deadlines created by your team.
          Verified statutory due dates are not shown until a verified regulatory source is connected — CA360 does not fabricate statutory deadlines.
        </p>
      </div>

      <Modal
        open={addOpen} onClose={() => setAddOpen(false)} title="Add Internal Deadline"
        footer={<><button className="btn-secondary" onClick={() => setAddOpen(false)}>Cancel</button><button className="btn-primary" onClick={() => { if (form.title.trim()) { s.addCalendar({ ...form, clientId: form.clientId || null, kind: 'Internal Deadline' } as Partial<CalendarEvent>); s.logActivity('task', `Internal deadline added: "${form.title}".`); } setAddOpen(false); }}>Add</button></>}
      >
        <div className="space-y-3">
          <div><label className="label">Title *</label><input className="input" value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} placeholder="e.g. Internal review of working papers" /></div>
          <div className="grid grid-cols-2 gap-3">
            <div><label className="label">Date</label><input type="date" className="input" value={form.date} onChange={e => setForm({ ...form, date: e.target.value })} /></div>
            <div><label className="label">Reminder</label>
              <select className="input" value={form.reminder} onChange={e => setForm({ ...form, reminder: e.target.value })}>
                {['None', '1 day before', '3 days before', '1 week before'].map(r => <option key={r}>{r}</option>)}
              </select>
            </div>
          </div>
          <div><label className="label">Client (optional)</label>
            <select className="input" value={form.clientId} onChange={e => setForm({ ...form, clientId: e.target.value })}>
              <option value="">— None —</option>
              {s.clients.filter(c => c.status !== 'Archived').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
        </div>
      </Modal>

      <Modal
        open={!!edit} onClose={() => setEdit(null)} title="Edit Internal Deadline"
        footer={
          <>
            <button className="btn-danger !mr-auto" onClick={() => { if (edit) s.deleteCalendar(edit.id); setEdit(null); }}>Delete</button>
            <button className="btn-secondary" onClick={() => setEdit(null)}>Cancel</button>
            <button className="btn-primary" onClick={() => { if (edit) s.updateCalendar(edit.id, { title: edit.title, date: edit.date, reminder: edit.reminder }); setEdit(null); }}>Save</button>
          </>
        }
      >
        {edit && (
          <div className="space-y-3">
            <div><label className="label">Title</label><input className="input" value={edit.title} onChange={e => setEdit({ ...edit, title: e.target.value })} /></div>
            <div className="grid grid-cols-2 gap-3">
              <div><label className="label">Date</label><input type="date" className="input" value={edit.date} onChange={e => setEdit({ ...edit, date: e.target.value })} /></div>
              <div><label className="label">Reminder</label>
                <select className="input" value={edit.reminder} onChange={e => setEdit({ ...edit, reminder: e.target.value as CalendarEvent['reminder'] })}>
                  {['None', '1 day before', '3 days before', '1 week before'].map(r => <option key={r}>{r}</option>)}
                </select>
              </div>
            </div>
            <div>
              <label className="label">Mark complete</label>
              <button className="btn-success w-full" onClick={() => { s.deleteCalendar(edit.id); setEdit(null); s.logActivity('task', `Internal deadline completed: "${edit.title}".`); }}>Complete & remove</button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
