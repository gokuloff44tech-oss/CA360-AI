import { Bot, Keyboard, Scale, ShieldCheck, Workflow } from 'lucide-react';
import { PageHeader } from '@/components/AppLayout';

const FAQ = [
  {
    icon: Scale, title: 'How does the GST reconciliation work?',
    body: 'Purchase register records and GSTR-2B records are matched on normalized supplier identifier and invoice number within the selected period. Taxable values are compared in integer paise to avoid floating-point errors. Exceptions are classified as matched, value mismatch, missing in GSTR-2B, missing in purchase register, duplicate or invalid — never as tax loss or credit eligibility conclusions.',
  },
  {
    icon: Bot, title: 'What can the CA360 Assistant answer?',
    body: 'In demo mode the assistant is rule-based and answers only from your workspace data: reconciliation results, documents, tasks and audit findings. If the answer is not supported by local data, it says so rather than inventing one. Regulatory citations are never fabricated.',
  },
  {
    icon: ShieldCheck, title: 'What does the review queue do?',
    body: 'Findings sent for CA review stay in draft until a Chartered Accountant approves, rejects, requests more evidence or returns them for correction. Every decision is timestamped in the activity log.',
  },
  {
    icon: Workflow, title: 'How do tasks connect to findings?',
    body: 'Use "Create Follow-up Task" on a GST exception or approve an audit finding, and a task is created on the board automatically. Duplicate tasks for the same finding are prevented.',
  },
  {
    icon: Keyboard, title: 'Is there a search shortcut?',
    body: 'Press Ctrl + K (or Cmd + K on Mac) anywhere in the workspace to search clients, invoices, documents, tasks and findings.',
  },
];

export default function Help() {
  return (
    <div className="animate-fade-in max-w-3xl">
      <PageHeader
        title="Help"
        subtitle="How the CA360 AI demo workspace works, and what is intentionally out of scope for a frontend prototype."
      />

      <div className="space-y-3">
        {FAQ.map(f => (
          <div key={f.title} className="card p-5 flex gap-4">
            <span className="h-9 w-9 rounded-lg bg-primary-50 dark:bg-navy-700 text-primary-600 flex items-center justify-center shrink-0"><f.icon size={17} /></span>
            <div>
              <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">{f.title}</h3>
              <p className="mt-1 text-[13px] text-ink-600 dark:text-ink-300 leading-relaxed">{f.body}</p>
            </div>
          </div>
        ))}
      </div>

      <div className="card p-5 mt-4">
        <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Recommended demo flow (HackNorth 2026)</h3>
        <ol className="mt-2.5 space-y-2 text-[13px] text-ink-600 dark:text-ink-300 list-decimal pl-5">
          <li>From the welcome screen, choose <strong>Load GST Demo</strong> to load the primary case: Kovai Precision Components, November 2026.</li>
          <li>Open <strong>GST Reconciliation</strong> and press <strong>Run Reconciliation</strong> — 1 match, 1 mismatch of ₹500, 1 missing in GSTR-2B.</li>
          <li>Click <strong>INV-002</strong> and <strong>INV-003</strong> to inspect the evidence drawer, then <strong>Send for CA Review</strong>.</li>
          <li>Open <strong>CA360 Assistant</strong> and ask <strong>"Which invoices require my attention?"</strong> — the answer reflects exactly those findings, with clickable evidence.</li>
          <li>Approve the items in the <strong>Review Queue</strong>, watch them update in <strong>Tasks</strong> and the <strong>Activity Log</strong>, then print the <strong>Report</strong>.</li>
        </ol>
      </div>

      <div className="card p-5 mt-4">
        <h3 className="text-[14px] font-semibold text-ink-900 dark:text-white">Scope notes</h3>
        <ul className="mt-2 space-y-1.5 text-[12.5px] text-ink-600 dark:text-ink-300 list-disc pl-5">
          <li>PDF, image and XLSX extraction requires the backend OCR pipeline; the frontend shows previews and marks those files "Processing Unavailable".</li>
          <li>Regulatory updates stay empty until a verified regulatory source is connected — no notifications, rates or deadlines are invented.</li>
          <li>Rule-based verification checks are not a statutory audit or certified audit opinion.</li>
          <li>Voice input uses your browser's speech services; a text alternative is always available.</li>
        </ul>
      </div>
    </div>
  );
}
