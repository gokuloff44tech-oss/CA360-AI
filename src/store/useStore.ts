import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type {
  ActivityEvent, AuditFinding, CalendarEvent, Client, Conversation, DocCategory,
  PurchaseRecord, Gstr2bRecord, ReconResult, RegulatoryRecord, ReviewItem, Task,
} from '@/types';
import {
  buildSeedAuditFindings, demoGstr2b, demoPurchaseRegister, engagementChecklist, auditDataset,
  seedCalendar, seedClients, seedTasks, STAFF,
} from '@/data/seed';
import { runAuditChecks } from '@/lib/recon';
import {
  TASK_STATUS_TO_BACKEND, checkBackendHealth, fetchWorkspaceSnapshot, mapActivityFromBackend,
  mapRegulationFromBackend, mapClientFromBackend, mapDocFromBackend, mapReconFromBackend, toBackendPeriod,
  mapReviewFromBackend, mapTaskFromBackend,
} from '@/lib/backendSync';
import { isDemoMode, apiCall, nowISO, todayISO } from '@/lib/service';

const p = (r: number) => r * 100; // rupees -> paise for synthetic seed rows

interface ReconDraft {
  books: PurchaseRecord[];
  b2b: Gstr2bRecord[];
  sourceBooks?: string;
  source2b?: string;
}

interface State {
  booted: boolean;
  clients: Client[];
  selectedClientId: string;
  taxMonth: string;
  financialYear: string;
  documents: {
    id: string; clientId: string; period: string; category: DocCategory;
    fileName: string; fileSize: number; status: string; hash?: string;
    addedAt: string; note?: string; parsedRows?: number;
  }[];
  reconDrafts: Record<string, ReconDraft>; // key: clientId|period
  reconResults: Record<string, ReconResult>;
  auditFindings: AuditFinding[];
  auditRan: boolean;
  tasks: Task[];
  reviews: ReviewItem[];
  calendar: CalendarEvent[];
  conversations: Conversation[];
  activity: ActivityEvent[];
  theme: 'light' | 'dark';
  gstExceptionStatus: Record<string, 'Investigating' | 'Sent for Review' | 'Evidence Requested'>;
  investigatedExceptions: string[];
  backendOnline: boolean;
  backendChecked: boolean;
  geminiEnabled: boolean;
  elevenlabsEnabled: boolean;
  voiceAutoPlay: boolean;
  elevenlabsVoiceId: string;
  regulations: RegulatoryRecord[];
}

interface Actions {
  boot: (demo?: 'gst' | null) => void;
  setClient: (id: string) => void;
  setTaxMonth: (month: string) => void;
  setYear: (y: string) => void;
  addClient: (c: Partial<Client>) => void;
  updateClient: (id: string, patch: Partial<Client>) => void;
  archiveClient: (id: string) => void;
  addDocument: (d: State['documents'][number]) => void;
  removeDocument: (id: string) => void;
  setReconDraft: (key: string, draft: ReconDraft) => void;
  setReconResult: (key: string, result: ReconResult) => void;
  resetRecon: (key: string) => void;
  runAudit: () => void;
  setAuditFindings: (findings: AuditFinding[], ran?: boolean) => void;
  updateAuditFinding: (id: string, patch: Partial<AuditFinding>) => void;
  addTask: (t: Partial<Task>) => Task;
  updateTask: (id: string, patch: Partial<Task>) => void;
  deleteTask: (id: string) => void;
  addReview: (r: Partial<ReviewItem>) => ReviewItem;
  updateReview: (id: string, patch: Partial<ReviewItem>) => void;
  syncWorkspace: () => Promise<boolean>;
  addCalendar: (c: Partial<CalendarEvent>) => void;
  updateCalendar: (id: string, patch: Partial<CalendarEvent>) => void;
  deleteCalendar: (id: string) => void;
  addConversation: () => string;
  updateConversation: (id: string, patch: Partial<Conversation>) => void;
  deleteConversation: (id: string) => void;
  setTheme: (t: 'light' | 'dark') => void;
  setVoiceAutoPlay: (v: boolean) => void;
  setElevenlabsVoiceId: (vid: string) => void;
  markException: (id: string, status: State['gstExceptionStatus'][string]) => void;
  logActivity: (kind: ActivityEvent['kind'], message: string, clientId?: string | null) => void;
  resetDemo: () => void;
}

const draftKey = (clientId: string, period: string) => `${clientId}|${period}`;

function makeReviewsFromTasks(tasks: Task[]): ReviewItem[] {
  const reviewTasks = tasks.filter(t => t.status === 'CA Review');
  return reviewTasks.map(t => ({
    id: `rev-${t.id}`,
    clientId: t.clientId ?? 'c1',
    finding: t.title,
    evidence: t.description || 'Working papers compiled by assigned staff.',
    recommendation: 'Working papers are ready for partner review before sign-off.',
    proposedAction: 'Approve the working papers for filing support.',
    status: 'Pending' as const,
    reviewerComment: '',
    updatedAt: nowISO(),
  }));
}

const seedDocs = (): State['documents'] => {
  const docs: State['documents'] = [
    { id: 'd1', clientId: 'c1', period: '2026-27', category: 'Purchase Register', fileName: 'purchase_register.csv', fileSize: 1840, status: 'Parsed', addedAt: '2026-12-11T04:30:00Z', parsedRows: 3 },
    { id: 'd2', clientId: 'c1', period: '2026-27', category: 'GSTR-2B Export', fileName: 'gstr2b_nov2026.csv', fileSize: 1240, status: 'Parsed', addedAt: '2026-12-11T04:32:00Z', parsedRows: 2 },
    { id: 'd3', clientId: 'c1', period: '2026-27', category: 'Sales Register', fileName: 'sales_register_nov.csv', fileSize: 4210, status: 'Received', addedAt: '2026-12-09T09:10:00Z' },
    { id: 'd4', clientId: 'c2', period: '2026-27', category: 'Sales Register', fileName: 'svt_sales_nov.csv', fileSize: 3820, status: 'Received', addedAt: '2026-12-08T07:00:00Z' },
    { id: 'd5', clientId: 'c3', period: '2026-27', category: 'Bank Statements', fileName: 'greenleaf_bank_nov.pdf', fileSize: 210300, status: 'Processing Unavailable', addedAt: '2026-12-07T11:45:00Z', note: 'OCR and extraction require the backend service.' },
    { id: 'd6', clientId: 'c5', period: '2026-27', category: 'Purchase Invoices', fileName: 'new_scan_batch.jpg', fileSize: 830500, status: 'Needs Review', addedAt: '2026-12-06T13:20:00Z', note: 'Scan quality needs manual verification.' },
  ];
  return docs;
};

const initial = (): State => ({
  booted: false,
  clients: seedClients,
  selectedClientId: 'c1',
  financialYear: '2026-27', taxMonth: 'November',
  documents: seedDocs(),
  reconDrafts: {},
  reconResults: {},
  auditFindings: isDemoMode() ? buildSeedAuditFindings() : [],
  auditRan: false,
  tasks: seedTasks,
  reviews: makeReviewsFromTasks(seedTasks),
  calendar: seedCalendar,
  conversations: [
    { id: 'conv1', title: 'New conversation', clientId: 'c1', period: '2026-11', mode: 'Client Records', messages: [], createdAt: nowISO() },
  ],
  activity: [
    { id: 'a1', at: '2026-12-11T04:32:00Z', kind: 'upload', message: 'GSTR-2B export parsed for Kovai Precision Components Pvt Ltd (2 rows).', clientId: 'c1' },
    { id: 'a2', at: '2026-12-11T04:30:00Z', kind: 'upload', message: 'Purchase register uploaded for Kovai Precision Components Pvt Ltd (3 rows).', clientId: 'c1' },
    { id: 'a3', at: '2026-12-09T09:10:00Z', kind: 'upload', message: 'Sales register received from Sri Venkateswara Textiles.', clientId: 'c2' },
    { id: 'a4', at: '2026-12-08T08:00:00Z', kind: 'task', message: 'Task "Upload GSTR-1 for November" moved to Awaiting Client.', clientId: 'c2' },
    { id: 'a5', at: '2026-12-05T10:15:00Z', kind: 'check', message: 'Bank reconciliation completed for Chennai Digital Solutions.', clientId: 'c4' },
  ],
  theme: 'light',
  gstExceptionStatus: {},
  investigatedExceptions: [],
  backendOnline: false,
  backendChecked: false,
  geminiEnabled: false,
  elevenlabsEnabled: false,
  voiceAutoPlay: true,
  elevenlabsVoiceId: 'EXAVITQu4vr4xnSDxMaL',
  regulations: [],
});

export const useStore = create<State & Actions>()(
  persist(
    (set, get) => ({
      ...initial(),

      boot: demo => {
        if (demo === 'gst') {
          const key = draftKey('c1', '2026-11');
          set({
            booted: true, selectedClientId: 'c1', financialYear: '2026-27', taxMonth: 'November',
            reconDrafts: {
              ...get().reconDrafts,
              [key]: { books: demoPurchaseRegister, b2b: demoGstr2b, sourceBooks: 'purchase_register.csv', source2b: 'gstr2b_nov2026.csv' },
            },
            reconResults: {},
          });
          get().logActivity('check', 'GST demo dataset loaded for Kovai Precision Components Pvt Ltd — November 2026.', 'c1');
        } else {
          set({ booted: true });
        }
      },

      setClient: id => {
        set({ selectedClientId: id, auditFindings: [], auditRan: false });
        if (get().backendOnline) {
          void apiCall(`/api/clients/${encodeURIComponent(id)}/select`, { method: 'POST' }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },
      setTaxMonth: taxMonth => set({ taxMonth, auditFindings: [], auditRan: false }),
      setYear: y => set({ financialYear: y, auditFindings: [], auditRan: false }),

      syncWorkspace: async () => {
        const ok = await checkBackendHealth();
        if (!ok) {
          set({ backendOnline: false, backendChecked: true });
          return false;
        }
        try {
          const { dash, clientsResp, docsResp, regResp, statusResp } = await fetchWorkspaceSnapshot();
          if (!dash || !clientsResp?.clients || !docsResp?.documents) {
            set({ backendOnline: false, backendChecked: true });
            return false;
          }
          const rawClients = clientsResp?.clients ?? (dash.clients as Array<Record<string, unknown>> | undefined) ?? [];
          const mappedClients = rawClients.map(mapClientFromBackend);
          const mappedDocs = (docsResp?.documents ?? []).map(d => mapDocFromBackend(d, get().financialYear));
          const rawTasks = (dash.tasks as Array<Record<string, unknown>> | undefined) ?? [];
          const mappedTasks = rawTasks.map(mapTaskFromBackend);
          const rawReviews = (dash.reviews as Array<Record<string, unknown>> | undefined) ?? [];
          const rawApprovals = (dash.approvals as Array<Record<string, unknown>> | undefined) ?? [];
          const mappedReviews = [...rawReviews.map(mapReviewFromBackend), ...rawApprovals.map(mapReviewFromBackend)];
          const rawActivity = (dash.recent_activity as Array<Record<string, unknown>> | undefined)
            ?? (dash.audit_logs as Array<Record<string, unknown>> | undefined)
            ?? [];
          const mappedActivity = rawActivity.map(mapActivityFromBackend);


          const activeFromServer = (dash.active_client as Record<string, unknown> | undefined)?.id;
          const currentSelected = get().selectedClientId;
          const selectedValid = mappedClients.some(c => c.id === currentSelected);
          const resolvedSelected = selectedValid
            ? currentSelected
            : (activeFromServer ? String(activeFromServer) : (mappedClients[0]?.id ?? currentSelected));

          const reconResults = { ...get().reconResults };
          const latestRec = dash.latest_reconciliation as Record<string, unknown> | null | undefined;
          if (latestRec?.client_id && /^\d{4}-\d{2}$/.test(String(latestRec.period))) {
            const k = draftKey(String(latestRec.client_id), String(latestRec.period));
            const cached = reconResults[k];
            const latest = mapReconFromBackend(latestRec);
            // The persisted snapshot omits canonical findings. Preserve only an
            // exact same-run validated response, never evidence from another run.
            reconResults[k] = cached?.reviewData && cached.runId && cached.runId === latest.runId
              ? cached : latest;
          }

          set({
            backendOnline: true,
            backendChecked: true,
            geminiEnabled: Boolean(statusResp?.gemini_configured),
            elevenlabsEnabled: Boolean(statusResp?.elevenlabs_configured),
            clients: mappedClients,
            selectedClientId: resolvedSelected,
            documents: mappedDocs,
            tasks: mappedTasks,
            reviews: mappedReviews,
            activity: mappedActivity,
            regulations: (regResp?.regulations ?? []).map(mapRegulationFromBackend)
              .map(r => ({ ...r, verificationStatus: 'Reference only • verify with authority' })),
            reconResults,
          });
          return true;
        } catch {
          set({ backendOnline: false, backendChecked: true });
          return false;
        }
      },

      addClient: c => {
        const tempId = `c${Date.now()}`;
        const client: Client = {
          id: tempId, name: c.name ?? 'New Client', businessType: c.businessType ?? '',
          gstin: c.gstin ?? '', engagementType: c.engagementType ?? 'GST filing',
          staff: c.staff ?? STAFF[0], status: c.status ?? 'Onboarding',
          contactEmail: c.contactEmail ?? '', contactPhone: c.contactPhone ?? '',
          city: c.city ?? '', createdAt: todayISO(),
        };
        set(s => ({ clients: [...s.clients, client] }));
        get().logActivity('client', `Client "${client.name}" added.`, client.id);
        if (get().backendOnline) {
          void apiCall<{ client?: Record<string, unknown> }>('/api/clients', {
            method: 'POST',
            body: JSON.stringify({
              business_name: client.name,
              business_type: client.businessType,
              state: client.city || 'Tamil Nadu',
              synthetic_gst_identifier: client.gstin,
              contact_email: client.contactEmail,
              engagement_type: client.engagementType,
              assigned_staff: client.staff,
              financial_year: get().financialYear,
            }),
          }).then(res => {
            if (res?.client) {
              const serverClient = mapClientFromBackend(res.client);
              set(s => ({ clients: s.clients.map(x => (x.id === tempId ? serverClient : x)) }));
            }
          }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },
      updateClient: (id, patch) => {
        set(s => ({ clients: s.clients.map(c => (c.id === id ? { ...c, ...patch } : c)) }));
        if (get().backendOnline) {
          void apiCall(`/api/clients/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            body: JSON.stringify({
              business_name: patch.name,
              business_type: patch.businessType,
              state: patch.city,
              synthetic_gst_identifier: patch.gstin,
              engagement_type: patch.engagementType,
              assigned_staff: patch.staff,
              status: patch.status,
            }),
          }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },
      archiveClient: id => {
        const c = get().clients.find(x => x.id === id);
        set(s => ({ clients: s.clients.map(x => (x.id === id ? { ...x, status: 'Archived' } : x)) }));
        if (c) get().logActivity('client', `Client "${c.name}" archived.`, id);
        if (get().backendOnline) {
          void apiCall(`/api/clients/${encodeURIComponent(id)}/archive`, { method: 'POST' }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },

      addDocument: d =>
        set(s => ({
          documents: [d, ...s.documents],
        })),
      removeDocument: id => {
        set(s => ({ documents: s.documents.filter(d => d.id !== id) }));
        if (get().backendOnline) {
          void apiCall(`/api/documents/${encodeURIComponent(id)}`, { method: 'DELETE' }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },

      setReconDraft: (key, draft) => set(s => ({ reconDrafts: { ...s.reconDrafts, [key]: draft } })),
      setReconResult: (key, result) => set(s => ({ reconResults: { ...s.reconResults, [key]: result } })),
      resetRecon: key =>
        set(s => {
          const next = { ...s.reconResults };
          delete next[key];
          return { reconResults: next };
        }),

      runAudit: () => {
        set({ auditRan: true, auditFindings: runAuditChecks(auditDataset) });
        get().logActivity('check', 'Audit verification executed — rule-based checks run on the synthetic audit dataset.');
      },
      setAuditFindings: (findings, ran = true) => set({ auditFindings: findings, auditRan: ran }),
      updateAuditFinding: (id, patch) =>
        set(s => ({ auditFindings: s.auditFindings.map(f => (f.id === id ? { ...f, ...patch } : f)) })),

      addTask: t => {
        const tempId = `t${Date.now()}`;
        const task: Task = {
          id: tempId, title: t.title ?? 'Untitled task', clientId: t.clientId ?? null,
          description: t.description ?? '', priority: t.priority ?? 'Medium',
          assignee: t.assignee ?? STAFF[0], dueDate: t.dueDate ?? todayISO(),
          status: t.status ?? 'To Do', findingKey: t.findingKey, createdAt: nowISO(),
        };
        set(s => ({ tasks: [task, ...s.tasks] }));
        get().logActivity('task', `Task created: "${task.title}".`, task.clientId);
        if (get().backendOnline) {
          const cid = task.clientId ?? get().selectedClientId;
          void apiCall<{ task?: Record<string, unknown> }>('/api/tasks', {
            method: 'POST',
            body: JSON.stringify({
              client_id: cid,
              title: task.title,
              description: task.description,
              priority: task.priority,
              assigned_person: task.assignee,
              due_date: task.dueDate,
              related_finding_id: task.findingKey,
            }),
          }).then(res => {
            if (res?.task) {
              const mapped = mapTaskFromBackend(res.task);
              set(s => ({ tasks: s.tasks.map(x => (x.id === tempId ? mapped : x)) }));
            }
          }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
        return task;
      },
      updateTask: (id, patch) => {
        set(s => ({ tasks: s.tasks.map(t => (t.id === id ? { ...t, ...patch } : t)) }));
        if (get().backendOnline) {
          void apiCall(`/api/tasks/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            body: JSON.stringify({
              title: patch.title,
              description: patch.description,
              assignee: patch.assignee,
              due_date: patch.dueDate,
              priority: patch.priority,
              status: patch.status ? TASK_STATUS_TO_BACKEND[patch.status] : undefined,
            }),
          }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },
      deleteTask: id => {
        set(s => ({ tasks: s.tasks.filter(t => t.id !== id) }));
        if (get().backendOnline) {
          void apiCall(`/api/tasks/${encodeURIComponent(id)}?confirm=true`, { method: 'DELETE' }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },

      addReview: r => {
        const tempId = `rev${Date.now()}`;
        const item: ReviewItem = {
          id: tempId, clientId: r.clientId ?? get().selectedClientId,
          finding: r.finding ?? '', evidence: r.evidence ?? '',
          recommendation: r.recommendation ?? '', proposedAction: r.proposedAction ?? '',
          status: 'Pending', reviewerComment: '', updatedAt: nowISO(),
          findingKey: r.findingKey,
        };
        set(s => ({ reviews: [item, ...s.reviews] }));
        if (get().backendOnline) {
          void apiCall<{ review?: Record<string, unknown> }>('/api/reviews', {
            method: 'POST',
            body: JSON.stringify({
              client_id: item.clientId,
              finding_id: item.findingKey,
              period: toBackendPeriod(get().taxMonth, get().financialYear),
              category: item.finding,
              evidence: item.evidence,
              proposed_action: item.proposedAction || item.finding,
              draft_content: item.recommendation || item.proposedAction || item.finding,
            }),
          }).then(res => {
            if (res?.review) {
              const mapped = mapReviewFromBackend(res.review);
              set(s => ({ reviews: s.reviews.map(x => (x.id === tempId ? mapped : x)) }));
            }
          }).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
        return item;
      },
      updateReview: (id, patch) =>
        set(s => ({
          reviews: s.reviews.map(r =>
            r.id === id ? { ...r, ...patch, updatedAt: nowISO() } : r,
          ),
        })),

      addCalendar: c => {
        const id = `cal${Date.now()}`;
        set(s => ({
          calendar: [...s.calendar, {
            id, date: c.date ?? todayISO(), title: c.title ?? 'Internal deadline',
            clientId: c.clientId ?? null, kind: 'Internal Deadline' as const,
            reminder: c.reminder ?? 'None',
          }],
        }));
      },
      updateCalendar: (id, patch) =>
        set(s => ({ calendar: s.calendar.map(c => (c.id === id ? { ...c, ...patch } : c)) })),
      deleteCalendar: id => set(s => ({ calendar: s.calendar.filter(c => c.id !== id) })),

      addConversation: () => {
        const id = `conv${Date.now()}`;
        set(s => ({
          conversations: [
            { id, title: 'New conversation', clientId: s.selectedClientId, period: toBackendPeriod(s.taxMonth, s.financialYear), mode: 'Client Records' as const, messages: [], createdAt: nowISO() },
            ...s.conversations,
          ],
        }));
        return id;
      },
      updateConversation: (id, patch) =>
        set(s => ({ conversations: s.conversations.map(c => (c.id === id ? { ...c, ...patch } : c)) })),
      deleteConversation: id => set(s => ({ conversations: s.conversations.filter(c => c.id !== id) })),

      setTheme: t => set({ theme: t }),
      setVoiceAutoPlay: v => set({ voiceAutoPlay: v }),
      setElevenlabsVoiceId: vid => set({ elevenlabsVoiceId: vid }),

      markException: (id, status) =>
        set(s => ({
          gstExceptionStatus: { ...s.gstExceptionStatus, [id]: status },
          investigatedExceptions: status === 'Investigating' && !s.investigatedExceptions.includes(id)
            ? [...s.investigatedExceptions, id]
            : s.investigatedExceptions,
        })),

      logActivity: (kind, message, clientId) =>
        set(s => ({
          activity: [{ id: `act${Date.now()}${Math.random()}`, at: nowISO(), kind, message, clientId: clientId ?? null }, ...s.activity].slice(0, 80),
        })),

      resetDemo: () => {
        set({ ...initial(), booted: true });
        if (get().backendOnline) {
          void apiCall('/api/demo/reset', {
            method: 'POST',
            body: JSON.stringify({ confirm: true }),
          }).then(() => get().syncWorkspace()).catch(() => {
            set({ backendOnline: false, backendChecked: true });
          });
        }
      },
    }),
    {
      name: isDemoMode() ? 'ca360-ai-demo-v1' : 'ca360-api-v2',
      partialize: s => ({
        clients: s.clients, selectedClientId: s.selectedClientId, financialYear: s.financialYear, taxMonth: s.taxMonth,
        documents: s.documents, reconDrafts: s.reconDrafts, reconResults: s.reconResults,
        auditFindings: s.auditFindings, auditRan: s.auditRan, tasks: s.tasks,
        reviews: s.reviews, calendar: s.calendar, conversations: s.conversations,
        activity: s.activity, theme: s.theme, gstExceptionStatus: s.gstExceptionStatus, elevenlabsVoiceId: s.elevenlabsVoiceId,
        investigatedExceptions: s.investigatedExceptions, booted: s.booted,
      }),
    },
  ),
);

// Selectors / helpers
export const useSelectedClient = () =>
  useStore(s => s.clients.find(c => c.id === s.selectedClientId) ?? null);

export const useDraftKey = () =>
  useStore(s => draftKey(s.selectedClientId, toBackendPeriod(s.taxMonth, s.financialYear)));

export { draftKey, engagementChecklist, p };

