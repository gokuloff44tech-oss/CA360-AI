function record(x: unknown, name = 'response'): Record<string, unknown> {
  if (!x || typeof x !== 'object' || Array.isArray(x)) throw Error(`Invalid ${name}: expected an object`)
  return x as Record<string, unknown>
}
function field(x: unknown) {
  if (typeof x !== 'string' || !x.trim()) throw Error('Required text missing')
  return x
}
function money(x: unknown) {
  if (typeof x !== 'string' || !/^-?\d+\.\d{2}$/.test(x)) throw Error('Invalid INR amount')
  return x
}
function nullableMoney(x: unknown) {
  return x == null ? null : money(x)
}
function optionalText(x: unknown) {
  return typeof x === 'string' && x.trim() ? x.trim() : null
}
function count(x: unknown) {
  if (typeof x !== 'number' || !Number.isSafeInteger(x) || x < 0) throw Error('Invalid count')
  return x
}
export function readReview(payload: unknown, clientId: string, period: string) {
  const root = record(payload)
  const r = 'reconciliation' in root ? record(root.reconciliation, 'reconciliation wrapper') : root
  // Identifiers and accounting periods must match the request exactly.
  if (field(r.client_id) !== clientId || field(r.period) !== period) throw Error('Client or period mismatch')
  const s = record(r.summary, 'summary')
  if (!Array.isArray(r.findings)) throw Error('Missing findings')
  const ids = new Set<string>()
  return {
    runId: field(r.run_id ?? r.id), clientId, period,
    books: money(s.purchase_total), twoB: money(s.gstr2b_total), variance: money(s.difference),
    matched: count(s.matched), mismatched: count(s.mismatched), missingIn2B: count(s.missing_in_2b),
    missingInBooks: count(s.missing_in_books), duplicates: count(s.duplicate_rows),
    exceptions: count(s.unique_exceptions),
    findings: r.findings.map(item => {
      const f = record(item, 'finding')
      const id = field(f.finding_id)
      if (ids.has(id)) throw Error('Duplicate finding identifier')
      ids.add(id)
      return {
        id, invoice: field(f.invoice_id), status: field(f.status).trim().toUpperCase(),
        difference: f.difference === null ? null : money(f.difference),
        booksValue: nullableMoney(f.books_value), twoBValue: nullableMoney(f.gstr2b_value),
        explanation: optionalText(f.explanation), recommendedAction: optionalText(f.recommended_action),
        severity: optionalText(f.severity), supplierId: optionalText(f.supplier_id),
        sourceRow: f.source_row_number == null ? null : count(f.source_row_number),
      }
    })
  }
}
export type ReviewData = ReturnType<typeof readReview>
