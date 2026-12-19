import { useState } from 'react'
import type { ReviewData } from '@/lib/reviewData'
import { formatInr } from './formatInr'

type Props = {
  data: ReviewData | null
  loading: boolean
  error: string | null
  onSelect: (findingId: string) => void
}

const LABELS: Record<string, string> = {
  VALUE_MISMATCH: 'Value mismatch',
  MISSING_IN_2B: 'Missing in GSTR-2B',
  MISSING_IN_BOOKS: 'Missing in purchase register',
  INVALID_RECORD: 'Invalid record',
  DUPLICATE_IN_BOOKS: 'Duplicate in books',
  DUPLICATE_IN_2B: 'Duplicate in GSTR-2B',
  AMBIGUOUS_MATCH: 'Ambiguous match',
}
function label(status: string) {
  return Object.prototype.hasOwnProperty.call(LABELS, status) ? LABELS[status] : status
}
export default function ReviewPanel({data, loading, error, onSelect}: Props) {
  if (loading) return <div className="card p-4 mt-4" role="status">Preparing reconciliation review…</div>
  if (error) return <div className="card p-4 mt-4" role="alert">{error}</div>
  if (!data) return <div className="card p-4 mt-4" role="status">Run reconciliation to review findings.</div>
  return <ReviewRun key={data.runId} data={data} onSelect={onSelect} />
}
function ReviewRun({data, onSelect}: {data: ReviewData; onSelect: Props['onSelect']}) {
  const [filter, setFilter] = useState('')
  const statuses = [...new Set(data.findings.map(f => f.status))].sort()
  const visible = data.findings.filter(f => !filter || f.status === filter)
  const amounts = [
    ['Purchase register', data.books],
    ['GSTR-2B', data.twoB],
    ['Taxable-value difference', data.variance],
  ]
  const counts = [
    ['Matched', data.matched], ['Mismatched', data.mismatched],
    ['Missing in GSTR-2B', data.missingIn2B], ['Missing in books', data.missingInBooks],
    ['Duplicate rows', data.duplicates], ['Unique exceptions', data.exceptions],
  ] as const
  return (
    <section aria-label="Reconciliation review" className="mt-4 space-y-3 min-w-0">
      <div className="card p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold text-ink-900 dark:text-white">Reconciliation review</h2>
          <p className="text-xs text-ink-500 break-all">Client {data.clientId} · {data.period}</p>
        </div>
        <div className="grid sm:grid-cols-3 gap-3 mt-3">
          {amounts.map(([name, value]) => <div key={name} className="rounded-lg border border-ink-200 dark:border-navy-600 p-3 min-w-0">
            <p className="text-xs text-ink-500">{name}</p>
            <p className="font-bold text-lg tabular break-all">{formatInr(value)}</p>
          </div>)}
        </div>
        <dl className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3 mt-4">
          {counts.map(([name, value]) => <div key={name}><dt className="text-xs text-ink-500">{name}</dt><dd className="font-semibold tabular">{value}</dd></div>)}
        </dl>
        <p className="mt-3 text-xs text-ink-500">Counts and taxable values describe the comparison. Professional verification is required before any filing or credit decision.</p>
      </div>
      <div className="card p-4">
        <div className="flex justify-between flex-wrap items-center gap-3">
          <h3 className="font-semibold">Findings ({data.findings.length})</h3>
          <label className="text-xs text-ink-500">Filter by status
            <select aria-label="Filter by status" className="input mt-1 !w-auto max-w-full" value={filter} onChange={e => setFilter(e.target.value)}>
              <option value="">All ({data.findings.length})</option>
              {statuses.map(s => <option key={s} value={s}>{label(s)}</option>)}
            </select>
          </label>
        </div>
        <p className="text-xs text-ink-500 mt-2" role="status">{visible.length} of {data.findings.length} findings</p>
        {visible.length === 0 && <p className="py-4 text-sm text-ink-500">{data.findings.length === 0 ? 'No findings returned for this run.' : 'No findings match the selected filter.'}</p>}
        <ul className="mt-3 space-y-3">
          {visible.map(f => <li key={f.id} className="border border-ink-200 dark:border-navy-600 rounded-lg p-3 min-w-0">
            <div className="flex items-start justify-between flex-wrap gap-2">
              <div className="min-w-0"><p className="font-semibold break-all">{f.invoice}</p><p className="text-xs break-words text-ink-500">{label(f.status)}{f.severity ? ` · ${f.severity}` : ''}</p></div>
              <button type="button" className="btn-secondary focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-500" onClick={() => onSelect(f.id)} aria-label={`Review ${f.invoice} (${f.id})`}>Review evidence</button>
            </div>
            <dl className="grid grid-cols-1 sm:grid-cols-3 gap-2 mt-3 text-sm">
              <div><dt className="text-xs text-ink-500">Books</dt><dd className="tabular break-all">{formatInr(f.booksValue)}</dd></div>
              <div><dt className="text-xs text-ink-500">GSTR-2B</dt><dd className="tabular break-all">{formatInr(f.twoBValue)}</dd></div>
              <div><dt className="text-xs text-ink-500">Difference</dt><dd className="tabular break-all">{formatInr(f.difference)}</dd></div>
            </dl>
            {f.explanation && <p className="mt-3 text-sm break-words">{f.explanation}</p>}
            {f.recommendedAction && <p className="mt-2 text-xs text-ink-500 break-words">Next step — {f.recommendedAction}</p>}
            {(f.supplierId || f.sourceRow !== null) && <p className="mt-2 text-xs text-ink-500 break-all">{f.supplierId && `Supplier ${f.supplierId}`}{f.sourceRow !== null && ` · Source row ${f.sourceRow}`}</p>}
          </li>)}
        </ul>
      </div>
    </section>
  )
}
