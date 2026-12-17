import { ExternalLink, Info, Landmark, ScrollText } from 'lucide-react';
import { useMemo, useState } from 'react';
import { PageHeader } from '@/components/AppLayout';
import { Badge, EmptyState, Modal } from '@/components/ui';
import { useStore } from '@/store/useStore';

const CATEGORIES = ['GST', 'Income Tax', 'Corporate Law', 'ICAI', 'Accounting Standards', 'Auditing Standards'];
const AUTHORITIES = ['GST Portal', 'CBIC', 'Income Tax Department', 'MCA', 'ICAI'];

const SOURCES = [
  { name: 'GST Portal • IMS FAQs', url: 'https://tutorial.gst.gov.in/downloads/news/final_faqs_on_ims_22_09_2024.pdf', desc: 'Historical FAQ from September 2024. Check later updates for the selected period.' },
  { name: 'GST Portal', url: 'https://www.gst.gov.in', desc: 'Goods and Services Tax portal — returns, notices and taxpayer services.' },
  { name: 'CBIC', url: 'https://cbic-gst.gov.in', desc: 'Central Board of Indirect Taxes & Customs — circulars and notifications.' },
  { name: 'Income Tax Department', url: 'https://www.incometax.gov.in', desc: 'e-Filing portal, notifications and taxpayer information.' },
  { name: 'Ministry of Corporate Affairs', url: 'https://www.mca.gov.in', desc: 'Company law, ROC filings and MCA circulars.' },
  { name: 'ICAI', url: 'https://www.icai.org', desc: 'Institute of Chartered Accountants of India — standards and guidance notes.' },
];

export default function Regulatory() {
  const s = useStore();
  const [category, setCategory] = useState('All');
  const [authority, setAuthority] = useState('All');
  const [dirOpen, setDirOpen] = useState(false);

  const records = s.regulations;

  const filtered = useMemo(() => {
    return records.filter(r => {
      const authOk =
        authority === 'All' ||
        r.issuingAuthority.toLowerCase().includes(authority.toLowerCase()) ||
        r.source.toLowerCase().includes(authority.toLowerCase());
      const catOk =
        category === 'All' ||
        `${r.title} ${r.provision} ${r.documentType}`.toLowerCase().includes(category.toLowerCase());
      return authOk && catOk;
    });
  }, [records, authority, category]);

  return (
    <div className="animate-fade-in">
      <PageHeader
        title="Regulatory Updates"
        subtitle="Evidence-backed regulatory research for professional review. Records appear here only when connected to a verified regulatory source."
        actions={<button className="btn-secondary" onClick={() => setDirOpen(true)}><Landmark size={15} /> Open Source Directory</button>}
      />

      <div className="card p-4 flex flex-wrap gap-2 items-center">
        <select value={category} onChange={e => setCategory(e.target.value)} className="input !w-auto">
          <option>All</option>
          {CATEGORIES.map(c => <option key={c}>{c}</option>)}
        </select>
        <select value={authority} onChange={e => setAuthority(e.target.value)} className="input !w-auto">
          <option>All</option>
          {AUTHORITIES.map(a => <option key={a}>{a}</option>)}
        </select>
        <select className="input !w-auto" defaultValue="FY 2026–27" aria-label="Financial year">
          <option>FY 2026–27</option>
          <option>FY 2025–26</option>
        </select>
        <input type="date" className="input !w-auto" aria-label="Publication date from" />
        <span className="text-[12px] text-ink-500">to</span>
        <input type="date" className="input !w-auto" aria-label="Effective date to" />
      </div>

      {filtered.length === 0 ? (
        <div className="card mt-4">
          <EmptyState
            icon={<ScrollText size={24} />}
            title="Connect a verified regulatory source to retrieve current updates."
            body="CA360 does not generate or guess government notifications, circulars, tax rates, legal provisions or deadlines. Once the backend research pipeline is connected, each record will carry its notification number, publication and effective dates, official source link and verification status."
            action={<button className="btn-primary" onClick={() => setDirOpen(true)}><ExternalLink size={15} /> Browse official sources</button>}
          />
        </div>
      ) : (
        <div className="mt-4 space-y-3">
          {filtered.map(r => (
            <div key={r.id} className="card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="green">{r.verificationStatus}</Badge>
                <Badge tone="blue">{r.issuingAuthority}</Badge>
                <span className="text-[12px] font-semibold text-ink-700 dark:text-ink-200">{r.referenceNumber}</span>
                <span className="ml-auto text-[11.5px] text-ink-500">Effective: {r.effectiveDate || 'Active'}</span>
              </div>
              <h3 className="mt-2 text-[14.5px] font-semibold text-ink-900 dark:text-white">{r.title}</h3>
              <p className="mt-1 text-[12.5px] text-ink-600 dark:text-ink-300">{r.passage}</p>
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-ink-500">
                <span>Provision: {r.provision} • Published: {r.publicationDate || '—'}</span>
                <a href={r.url} target="_blank" rel="noopener noreferrer" className="text-primary-600 hover:underline inline-flex items-center gap-1">
                  Official Source <ExternalLink size={12} />
                </a>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="card p-4 mt-4 flex items-start gap-3">
        <Info size={16} className="text-primary-500 shrink-0 mt-0.5" />
        <p className="text-[12.5px] text-ink-600 dark:text-ink-300">
          Each future record will support: title, issuing authority, notification/circular number, publication date, effective date,
          applicable period, official source link, summary, verification status and relevant client impact — so every answer in the
          assistant can cite its evidence. Filtered view: {category === 'All' ? 'all categories' : category}, {authority === 'All' ? 'all authorities' : authority}.
        </p>
      </div>

      <Modal open={dirOpen} onClose={() => setDirOpen(false)} title="Official Source Directory" width="max-w-xl">
        <div className="space-y-2">
          {SOURCES.map(src => (
            <a
              key={src.name}
              href={src.url}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-start gap-3 rounded-[10px] border border-ink-200 dark:border-navy-600 p-3.5 hover:border-primary-500 transition group"
            >
              <Landmark size={17} className="text-primary-500 mt-0.5 shrink-0" />
              <span className="flex-1">
                <span className="block text-[13.5px] font-semibold text-ink-900 dark:text-white group-hover:text-primary-600">{src.name} <ExternalLink size={12} className="inline text-ink-400" /></span>
                <span className="block text-[12px] text-ink-500 mt-0.5">{src.desc}</span>
              </span>
            </a>
          ))}
        </div>
        <p className="mt-3 text-[11px] text-ink-400">Links open the official public websites in a new tab.</p>
      </Modal>
    </div>
  );
}
