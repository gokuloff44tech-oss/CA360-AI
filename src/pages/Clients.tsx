import {
  Archive, ArrowUpDown, Building2, Eye, Pencil, Plus, Search, Users,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState, Modal, Progress } from '@/components/ui';
import { STAFF, engagementChecklist } from '@/data/seed';
import { useStore } from '@/store/useStore';
import type { Client } from '@/types';

type SortKey = 'name' | 'completion' | 'issues';

export default function Clients() {
  const nav = useNavigate();
  const { clientId } = useParams();
  const s = useStore();
  const [q, setQ] = useState('');
  const [statusFilter, setStatusFilter] = useState('All');
  const [sortKey, setSortKey] = useState<SortKey>('name');
  const [addOpen, setAddOpen] = useState(false);
  const [editOpen, setEditOpen] = useState<Client | null>(null);
  const [archiveOpen, setArchiveOpen] = useState<Client | null>(null);
  const [form, setForm] = useState({ name: '', businessType: '', gstin: '', engagementType: 'GST filing', staff: STAFF[0], city: '' });

  const stats = useMemo(() => {
    const map = new Map<string, { pct: number; issues: number }>();
    s.clients.forEach(c => {
      const docs = s.documents.filter(d => d.clientId === c.id);
      const have = new Set(docs.map(d => d.category));
      const done = engagementChecklist.filter(cat => have.has(cat)).length;
      const recon = Object.values(s.reconResults).find(r => r.clientId === c.id);
      const issues = (recon ? recon.rows.filter(r => r.status !== 'Matched').length : 0)
        + s.auditFindings.filter(f => f.reviewStatus === 'Open').length
        + s.tasks.filter(t => t.clientId === c.id && t.status !== 'Completed').length;
      map.set(c.id, { pct: Math.round((done / engagementChecklist.length) * 100), issues });
    });
    return map;
  }, [s.clients, s.documents, s.reconResults, s.auditFindings, s.tasks]);

  const filtered = useMemo(() => {
    let list = s.clients.filter(c =>
      (statusFilter === 'All' || c.status === statusFilter) &&
      (c.name.toLowerCase().includes(q.toLowerCase()) || c.gstin.toLowerCase().includes(q.toLowerCase()) || c.businessType.toLowerCase().includes(q.toLowerCase())),
    );
    list = [...list].sort((a, b) => {
      if (sortKey === 'name') return a.name.localeCompare(b.name);
      if (sortKey === 'completion') return (stats.get(b.id)?.pct ?? 0) - (stats.get(a.id)?.pct ?? 0);
      return (stats.get(b.id)?.issues ?? 0) - (stats.get(a.id)?.issues ?? 0);
    });
    return list;
  }, [s.clients, q, statusFilter, sortKey, stats]);

  const openDetail = (id: string) => {
    s.setClient(id);
    nav(`/app/clients/${id}`);
  };

  const submitAdd = () => {
    if (!form.name.trim()) return;
    s.addClient({ ...form, gstin: form.gstin || 'DEMO-33NEW0000' });
    setAddOpen(false);
    setForm({ name: '', businessType: '', gstin: '', engagementType: 'GST filing', staff: STAFF[0], city: '' });
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Clients"
        subtitle="Manage engagements, document readiness and open issues for every client."
        actions={
          <button className="btn-primary" onClick={() => setAddOpen(true)}><Plus size={16} /> Add Client</button>
        }
      />

      <div className="card p-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-400" />
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search clients, GSTIN, business type…" className="input !pl-9" />
          </div>
          <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)} className="input !w-auto">
            {['All', 'Active', 'Onboarding', 'Archived'].map(o => <option key={o}>{o}</option>)}
          </select>
          <select value={sortKey} onChange={e => setSortKey(e.target.value as SortKey)} className="input !w-auto">
            <option value="name">Sort: Name</option>
            <option value="completion">Sort: Document completion</option>
            <option value="issues">Sort: Open issues</option>
          </select>
        </div>

        {filtered.length === 0 ? (
          <EmptyState icon={<Users size={22} />} title="No clients found" body="Adjust your search or add a new client to get started." />
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[900px]">
              <thead className="border-b border-ink-200 dark:border-navy-600">
                <tr>
                  <th className="th">Client</th>
                  <th className="th">GSTIN (demo)</th>
                  <th className="th">Engagement</th>
                  <th className="th">Document completion</th>
                  <th className="th">Open issues</th>
                  <th className="th">Staff</th>
                  <th className="th">Status</th>
                  <th className="th text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100 dark:divide-navy-700">
                {filtered.map(c => {
                  const st = stats.get(c.id)!;
                  return (
                    <tr key={c.id} className="row-hover cursor-pointer" onClick={() => openDetail(c.id)}>
                      <td className="td">
                        <div className="flex items-center gap-2.5">
                          <span className="h-8 w-8 rounded-lg bg-primary-50 text-primary-600 dark:bg-navy-700 flex items-center justify-center shrink-0"><Building2 size={15} /></span>
                          <div className="min-w-0">
                            <div className="font-semibold text-ink-900 dark:text-white truncate max-w-[220px]">{c.name}</div>
                            <div className="text-[11px] text-ink-500">{c.businessType}</div>
                          </div>
                        </div>
                      </td>
                      <td className="td tabular text-ink-600 dark:text-ink-300">{c.gstin}</td>
                      <td className="td text-ink-600 dark:text-ink-300">{c.engagementType}</td>
                      <td className="td w-40">
                        <div className="flex items-center gap-2">
                          <Progress value={st.pct} />
                          <span className="tabular text-[12px] text-ink-500 w-9">{st.pct}%</span>
                        </div>
                      </td>
                      <td className="td tabular">{st.issues > 0 ? <Badge tone="red">{st.issues}</Badge> : <Badge tone="green">0</Badge>}</td>
                      <td className="td text-ink-600 dark:text-ink-300">{c.staff}</td>
                      <td className="td">
                        <Badge tone={c.status === 'Active' ? 'green' : c.status === 'Onboarding' ? 'amber' : 'gray'}>{c.status}</Badge>
                      </td>
                      <td className="td text-right" onClick={e => e.stopPropagation()}>
                        <div className="inline-flex gap-1">
                          <button className="btn-ghost !px-2 !h-8" title="View details" onClick={() => openDetail(c.id)}><Eye size={15} /></button>
                          <button className="btn-ghost !px-2 !h-8" title="Edit" onClick={() => { setEditOpen(c); setForm({ name: c.name, businessType: c.businessType, gstin: c.gstin, engagementType: c.engagementType, staff: c.staff, city: c.city }); }}><Pencil size={15} /></button>
                          {c.status !== 'Archived' && (
                            <button className="btn-ghost !px-2 !h-8 text-red-600" title="Archive" onClick={() => setArchiveOpen(c)}><Archive size={15} /></button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal
        open={addOpen} onClose={() => setAddOpen(false)} title="Add Client"
        footer={<><button className="btn-secondary" onClick={() => setAddOpen(false)}>Cancel</button><button className="btn-primary" onClick={submitAdd}>Add Client</button></>}
      >
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2"><label className="label">Client name *</label><input className="input" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="e.g. Salem Steel Works" /></div>
          <div className="col-span-2"><label className="label">Business type</label><input className="input" value={form.businessType} onChange={e => setForm({ ...form, businessType: e.target.value })} placeholder="e.g. Manufacturing" /></div>
          <div><label className="label">GSTIN (demo identifier)</label><input className="input tabular" value={form.gstin} onChange={e => setForm({ ...form, gstin: e.target.value })} placeholder="DEMO-33XXX0000" /></div>
          <div><label className="label">Engagement type</label>
            <select className="input" value={form.engagementType} onChange={e => setForm({ ...form, engagementType: e.target.value })}>
              {['GST filing', 'GST + Audit', 'GST + TDS', 'Audit'].map(o => <option key={o}>{o}</option>)}
            </select>
          </div>
          <div><label className="label">Assigned staff</label>
            <select className="input" value={form.staff} onChange={e => setForm({ ...form, staff: e.target.value })}>
              {STAFF.map(o => <option key={o}>{o}</option>)}
            </select>
          </div>
          <div><label className="label">City</label><input className="input" value={form.city} onChange={e => setForm({ ...form, city: e.target.value })} /></div>
        </div>
        <p className="mt-3 text-[11px] text-ink-400">Use clearly synthetic identifiers only. Do not enter real client data in the demo workspace.</p>
      </Modal>

      <Modal
        open={!!editOpen} onClose={() => setEditOpen(null)} title="Edit Client"
        footer={<><button className="btn-secondary" onClick={() => setEditOpen(null)}>Cancel</button><button className="btn-primary" onClick={() => { if (editOpen) s.updateClient(editOpen.id, form); setEditOpen(null); }}>Save Changes</button></>}
      >
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2"><label className="label">Client name</label><input className="input" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></div>
          <div className="col-span-2"><label className="label">Business type</label><input className="input" value={form.businessType} onChange={e => setForm({ ...form, businessType: e.target.value })} /></div>
          <div><label className="label">GSTIN (demo identifier)</label><input className="input tabular" value={form.gstin} onChange={e => setForm({ ...form, gstin: e.target.value })} /></div>
          <div><label className="label">Engagement type</label>
            <select className="input" value={form.engagementType} onChange={e => setForm({ ...form, engagementType: e.target.value })}>
              {['GST filing', 'GST + Audit', 'GST + TDS', 'Audit'].map(o => <option key={o}>{o}</option>)}
            </select>
          </div>
          <div><label className="label">Assigned staff</label>
            <select className="input" value={form.staff} onChange={e => setForm({ ...form, staff: e.target.value })}>
              {STAFF.map(o => <option key={o}>{o}</option>)}
            </select>
          </div>
          <div><label className="label">City</label><input className="input" value={form.city} onChange={e => setForm({ ...form, city: e.target.value })} /></div>
        </div>
      </Modal>

      <Modal
        open={!!archiveOpen} onClose={() => setArchiveOpen(null)} title="Archive client?"
        footer={<><button className="btn-secondary" onClick={() => setArchiveOpen(null)}>Cancel</button><button className="btn-danger" onClick={() => { if (archiveOpen) s.archiveClient(archiveOpen.id); setArchiveOpen(null); }}>Archive</button></>}
      >
        <p className="text-[13px] text-ink-600 dark:text-ink-300">
          Archive <strong>{archiveOpen?.name}</strong>? The client will be hidden from active lists but no data is deleted. Documents and history are retained.
        </p>
      </Modal>
    </div>
  );
}
