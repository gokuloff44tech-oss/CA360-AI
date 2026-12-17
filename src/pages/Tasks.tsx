import { LayoutGrid, List, Plus, Search, Trash2 } from 'lucide-react';
import { useMemo, useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState, Modal } from '@/components/ui';
import { STAFF } from '@/data/seed';
import { useStore } from '@/store/useStore';
import type { Task, TaskStatus } from '@/types';

const COLUMNS: TaskStatus[] = ['To Do', 'In Progress', 'Awaiting Client', 'CA Review', 'Completed'];

export default function Tasks() {
  const s = useStore();
  const [view, setView] = useState<'board' | 'table'>('board');
  const [q, setQ] = useState('');
  const [clientFilter, setClientFilter] = useState('All');
  const [priorityFilter, setPriorityFilter] = useState('All');
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Task | null>(null);
  const [deleteTask, setDeleteTask] = useState<Task | null>(null);
  const empty = { title: '', clientId: '', description: '', priority: 'Medium', assignee: STAFF[0], dueDate: new Date().toISOString().slice(0, 10), status: 'To Do' as TaskStatus };
  const [form, setForm] = useState(empty);

  const filtered = useMemo(() => s.tasks.filter(t =>
    (clientFilter === 'All' || t.clientId === clientFilter) &&
    (priorityFilter === 'All' || t.priority === priorityFilter) &&
    (t.title.toLowerCase().includes(q.toLowerCase()) || t.description.toLowerCase().includes(q.toLowerCase())),
  ), [s.tasks, q, clientFilter, priorityFilter]);

  const openEdit = (t: Task) => {
    setEditing(t);
    setForm({ title: t.title, clientId: t.clientId ?? '', description: t.description, priority: t.priority, assignee: t.assignee, dueDate: t.dueDate, status: t.status });
    setOpen(true);
  };

  const submit = () => {
    if (!form.title.trim()) return;
    const payload = { ...form, clientId: form.clientId || null, description: form.description, priority: form.priority as Task['priority'] };
    if (editing) {
      s.updateTask(editing.id, payload);
      s.logActivity('task', `Task updated: "${form.title}" (${form.status}).`, form.clientId || null);
    } else {
      s.addTask(payload);
    }
    setOpen(false);
    setEditing(null);
    setForm(empty);
  };

  const TaskCard = (t: Task) => (
    <div
      key={t.id}
      onClick={() => openEdit(t)}
      className="rounded-[10px] border border-ink-200 dark:border-navy-600 bg-white dark:bg-navy-800 p-3 cursor-pointer hover:border-primary-400 hover:shadow-soft transition group"
    >
      <div className="flex items-center gap-2">
        <Badge tone={t.priority === 'High' ? 'red' : t.priority === 'Medium' ? 'amber' : 'gray'}>{t.priority}</Badge>
        <button
          className="ml-auto opacity-0 group-hover:opacity-100 text-ink-400 hover:text-red-500 transition"
          onClick={e => { e.stopPropagation(); setDeleteTask(t); }}
          title="Delete task"
        >
          <Trash2 size={13} />
        </button>
      </div>
      <p className="mt-1.5 text-[13px] font-semibold text-ink-900 dark:text-white">{t.title}</p>
      {t.description && <p className="text-[11.5px] text-ink-500 line-clamp-2 mt-0.5">{t.description}</p>}
      <div className="mt-2 flex items-center justify-between text-[11px] text-ink-500">
        <span>{s.clients.find(c => c.id === t.clientId)?.name ?? 'Internal'}</span>
        <span className="tabular">{t.dueDate}</span>
      </div>
    </div>
  );

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Tasks & Workflow"
        subtitle="Kanban board and table view for all engagement tasks. Follow-up tasks created from GST findings appear here automatically."
        actions={
          <>
            <div className="flex rounded-[10px] border border-ink-200 dark:border-navy-600 overflow-hidden">
              <button onClick={() => setView('board')} className={`px-3 h-9 flex items-center gap-1.5 text-[12.5px] font-semibold ${view === 'board' ? 'bg-navy-900 text-white' : 'text-ink-600 dark:text-ink-300'}`}><LayoutGrid size={14} /> Board</button>
              <button onClick={() => setView('table')} className={`px-3 h-9 flex items-center gap-1.5 text-[12.5px] font-semibold ${view === 'table' ? 'bg-navy-900 text-white' : 'text-ink-600 dark:text-ink-300'}`}><List size={14} /> Table</button>
            </div>
            <button className="btn-primary" onClick={() => { setEditing(null); setForm(empty); setOpen(true); }}><Plus size={15} /> Create Task</button>
          </>
        }
      />

      <div className="card p-3 flex flex-wrap gap-2 mb-4">
        <div className="relative flex-1 min-w-[180px]">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-400" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search tasks…" className="input !pl-9" />
        </div>
        <select value={clientFilter} onChange={e => setClientFilter(e.target.value)} className="input !w-auto">
          <option value="All">All clients</option>
          {s.clients.filter(c => c.status !== 'Archived').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <select value={priorityFilter} onChange={e => setPriorityFilter(e.target.value)} className="input !w-auto">
          {['All', 'High', 'Medium', 'Low'].map(p => <option key={p}>{p === 'All' ? 'All priorities' : p}</option>)}
        </select>
      </div>

      {view === 'board' ? (
        <div className="grid lg:grid-cols-5 gap-3 overflow-x-auto">
          {COLUMNS.map(col => {
            const items = filtered.filter(t => t.status === col);
            return (
              <div key={col} className="card p-2.5 min-w-[220px]">
                <div className="flex items-center justify-between px-1 pb-2">
                  <span className="text-[12px] font-bold text-ink-900 dark:text-white">{col}</span>
                  <span className="badge bg-ink-100 text-ink-600 dark:bg-navy-700 dark:text-ink-300">{items.length}</span>
                </div>
                <div className="space-y-2">
                  {items.map(TaskCard)}
                  {items.length === 0 && <p className="text-[11.5px] text-ink-400 text-center py-4">No tasks</p>}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[760px]">
            <thead><tr className="border-b border-ink-200 dark:border-navy-600">
              <th className="th">Title</th><th className="th">Client</th><th className="th">Priority</th>
              <th className="th">Assignee</th><th className="th">Due</th><th className="th">Status</th><th className="th" />
            </tr></thead>
            <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
              {filtered.map(t => (
                <tr key={t.id} className="row-hover cursor-pointer" onClick={() => openEdit(t)}>
                  <td className="td font-medium text-ink-900 dark:text-white">{t.title}</td>
                  <td className="td text-ink-600 dark:text-ink-300">{s.clients.find(c => c.id === t.clientId)?.name ?? 'Internal'}</td>
                  <td className="td"><Badge tone={t.priority === 'High' ? 'red' : t.priority === 'Medium' ? 'amber' : 'gray'}>{t.priority}</Badge></td>
                  <td className="td text-ink-600 dark:text-ink-300">{t.assignee}</td>
                  <td className="td tabular text-ink-500">{t.dueDate}</td>
                  <td className="td">
                    <select
                      value={t.status}
                      onClick={e => e.stopPropagation()}
                      onChange={e => { s.updateTask(t.id, { status: e.target.value as TaskStatus }); s.logActivity('task', `"${t.title}" moved to ${e.target.value}.`, t.clientId); }}
                      className="input !h-8 !text-[12px] !w-auto"
                    >
                      {COLUMNS.map(c => <option key={c}>{c}</option>)}
                    </select>
                  </td>
                  <td className="td text-right" onClick={e => e.stopPropagation()}>
                    <button className="btn-ghost !px-2 !h-8 text-red-600" onClick={() => setDeleteTask(t)}><Trash2 size={14} /></button>
                  </td>
                </tr>
              ))}
              {!filtered.length && <tr><td colSpan={7}><EmptyState icon={<List size={20} />} title="No tasks found" body="Adjust filters or create a task." /></td></tr>}
            </tbody>
          </table>
        </div>
      )}

      <Modal
        open={open} onClose={() => setOpen(false)} title={editing ? 'Edit Task' : 'Create Task'}
        footer={<><button className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary" onClick={submit}>{editing ? 'Save Changes' : 'Create Task'}</button></>}
      >
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2"><label className="label">Title *</label><input className="input" value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} /></div>
          <div className="col-span-2"><label className="label">Description</label><textarea className="input !h-20" value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></div>
          <div><label className="label">Client</label>
            <select className="input" value={form.clientId} onChange={e => setForm({ ...form, clientId: e.target.value })}>
              <option value="">Internal</option>
              {s.clients.filter(c => c.status !== 'Archived').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div><label className="label">Priority</label>
            <select className="input" value={form.priority} onChange={e => setForm({ ...form, priority: e.target.value as Task['priority'] })}>
              {['High', 'Medium', 'Low'].map(p => <option key={p}>{p}</option>)}
            </select>
          </div>
          <div><label className="label">Assignee</label>
            <select className="input" value={form.assignee} onChange={e => setForm({ ...form, assignee: e.target.value })}>
              {STAFF.map(p => <option key={p}>{p}</option>)}
            </select>
          </div>
          <div><label className="label">Due date</label><input type="date" className="input" value={form.dueDate} onChange={e => setForm({ ...form, dueDate: e.target.value })} /></div>
          <div className="col-span-2"><label className="label">Status</label>
            <div className="flex flex-wrap gap-1.5">
              {COLUMNS.map(c => (
                <button key={c} onClick={() => setForm({ ...form, status: c })} className={`h-8 px-3 rounded-full text-[12px] font-semibold border ${form.status === c ? 'bg-navy-900 text-white border-navy-900' : 'text-ink-600 dark:text-ink-300 border-ink-200 dark:border-navy-600'}`}>{c}</button>
              ))}
            </div>
          </div>
        </div>
      </Modal>

      <Modal
        open={!!deleteTask} onClose={() => setDeleteTask(null)} title="Delete task?"
        footer={<><button className="btn-secondary" onClick={() => setDeleteTask(null)}>Cancel</button><button className="btn-danger" onClick={() => { if (deleteTask) s.deleteTask(deleteTask.id); setDeleteTask(null); }}>Delete</button></>}
      >
        <p className="text-[13px] text-ink-600 dark:text-ink-300">Delete <strong>{deleteTask?.title}</strong>? This cannot be undone.</p>
      </Modal>
    </div>
  );
}
