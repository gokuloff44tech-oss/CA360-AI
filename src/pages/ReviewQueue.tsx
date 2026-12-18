import { CheckCircle2, Clock, FileQuestion, RotateCcw, XCircle } from 'lucide-react';
import { useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState } from '@/components/ui';
import { apiCall } from '@/lib/service';
import { useStore } from '@/store/useStore';
import type { ReviewItem } from '@/types';

const STATUS_TONE: Record<ReviewItem['status'], 'amber' | 'green' | 'red' | 'blue' | 'gray'> = {
  Pending: 'amber', Approved: 'green', Rejected: 'red', 'More Evidence Requested': 'blue', Returned: 'gray',
};

export default function ReviewQueue() {
  const s = useStore();
  const [comment, setComment] = useState<Record<string, string>>({});
  const [errMsg, setErrMsg] = useState('');

  const act = async (r: ReviewItem, status: ReviewItem['status']) => {
    const note = (comment[r.id] ?? r.reviewerComment).trim();
    if (status === 'Rejected' && s.backendOnline && !note) {
      setErrMsg('A reviewer comment is required when rejecting a review item.');
      return;
    }
    if (status === 'Approved' && !s.backendOnline && !note) {
      setErrMsg('Please add a brief reviewer comment before approving.');
      return;
    }
    setErrMsg('');
    if (s.backendOnline) {
      try {
        if (r.id.startsWith('ap-')) {
          const decision = status === 'Approved' ? 'approved' : status === 'More Evidence Requested' ? 'request_evidence' : status === 'Returned' ? 'return_for_correction' : 'rejected';
          await apiCall(`/api/approvals/${encodeURIComponent(r.id)}`, {
            method: 'POST',
            body: JSON.stringify({ decision, reviewer_comment: note, reviewer: 'Partner CA' }),
          });
        } else {
          const action =
            status === 'Approved'
              ? 'APPROVE_DRAFT'
              : status === 'Rejected'
                ? 'REJECT'
                : status === 'More Evidence Requested'
                  ? 'REQUEST_MORE_EVIDENCE'
                  : 'RETURN_FOR_CORRECTION';
          await apiCall(`/api/reviews/${encodeURIComponent(r.id)}/decision`, {
            method: 'POST',
            body: JSON.stringify({ action, reviewer: 'Partner CA', comment: note }),
          });
        }
        await s.syncWorkspace();
        return;
      } catch (err) {
        setErrMsg((err as Error).message);
        return;
      }
    }
    s.updateReview(r.id, { status, reviewerComment: note });
    s.logActivity('approval', `Review "${r.finding}" — ${status}.`, r.clientId);
    if (r.findingKey?.startsWith('audit:')) {
      const f = s.auditFindings.find(x => x.id === r.findingKey!.slice(6));
      if (f) s.updateAuditFinding(f.id, { reviewStatus: status === 'Approved' ? 'Approved' : status === 'Rejected' ? 'Rejected' : 'Open' });
    }
  };

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Review Queue"
        subtitle="Human-in-the-loop review. Findings and AI-prepared drafts remain drafts until a Chartered Accountant approves them."
      />
      {errMsg && (
        <div className="mb-3 rounded-[10px] border border-red-200 bg-red-50 px-3.5 py-2 text-[12.5px] text-red-700">
          {errMsg}
        </div>
      )}

      {s.reviews.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={<CheckCircle2 size={22} />}
            title="Nothing in the review queue"
            body="Send GST exceptions or audit findings for CA review and they will appear here for approval."
          />
        </div>
      ) : (
        <div className="space-y-3">
          {s.reviews.map(r => {
            const client = s.clients.find(c => c.id === r.clientId);
            return (
              <div key={r.id} className="card p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={STATUS_TONE[r.status]}>{r.status}</Badge>
                  <span className="text-[12px] text-ink-500">{client?.name ?? 'Workspace'} • updated {new Date(r.updatedAt).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', timeZoneName: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>
                </div>
                <h3 className="mt-2 text-[14px] font-semibold text-ink-900 dark:text-white">{r.finding}</h3>
                <dl className="mt-2.5 grid md:grid-cols-3 gap-2.5 text-[12.5px]">
                  <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                    <dt className="text-[10.5px] font-semibold uppercase text-ink-500">Supporting evidence</dt>
                    <dd className="mt-0.5 text-ink-600 dark:text-ink-300">{r.evidence}</dd>
                  </div>
                  <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                    <dt className="text-[10.5px] font-semibold uppercase text-ink-500">Generated recommendation</dt>
                    <dd className="mt-0.5 text-ink-600 dark:text-ink-300">{r.recommendation}</dd>
                  </div>
                  <div className="rounded-[10px] border border-ink-200 dark:border-navy-600 p-3">
                    <dt className="text-[10.5px] font-semibold uppercase text-ink-500">Proposed action</dt>
                    <dd className="mt-0.5 text-ink-600 dark:text-ink-300">{r.proposedAction}</dd>
                  </div>
                </dl>
                {r.status === 'Pending' || r.status === 'More Evidence Requested' || r.status === 'Returned' ? (
                  <div className="mt-3">
                    <input
                      className="input"
                      placeholder="Reviewer comments (required to approve)…"
                      value={comment[r.id] ?? r.reviewerComment}
                      onChange={e => setComment({ ...comment, [r.id]: e.target.value })}
                    />
                    <div className="mt-2 flex flex-wrap gap-2">
                      <button className="btn-success !h-8 !text-[12px]" onClick={() => act(r, 'Approved')} title="A reviewer comment is required to approve"><CheckCircle2 size={13} /> Approve Draft</button>
                      <button className="btn-danger !h-8 !text-[12px]" onClick={() => act(r, 'Rejected')}><XCircle size={13} /> Reject</button>
                      <button className="btn-secondary !h-8 !text-[12px]" onClick={() => act(r, 'More Evidence Requested')}><FileQuestion size={13} /> Request More Evidence</button>
                      <button className="btn-secondary !h-8 !text-[12px]" onClick={() => act(r, 'Returned')}><RotateCcw size={13} /> Return for Correction</button>
                    </div>
                  </div>
                ) : (
                  r.reviewerComment && (
                    <p className="mt-2.5 text-[12.5px] text-ink-600 dark:text-ink-300 bg-ink-100 dark:bg-navy-700 rounded-[10px] px-3 py-2">
                      Reviewer note: {r.reviewerComment}
                    </p>
                  )
                )}
              </div>
            );
          })}
        </div>
      )}

      <p className="mt-4 text-[12px] text-ink-400 flex items-center gap-1.5">
        <Clock size={13} /> All review decisions are timestamped and recorded in the activity log.
      </p>
    </div>
  );
}
