/** Preserve every digit of a fixed-scale decimal string. */
export function formatInr(value: string | null): string {
  if (value === null) return 'Unavailable'
  if (!/^-?\d+\.\d{2}$/.test(value)) return 'Unavailable'
  const negative = value.startsWith('-')
  const [whole, decimals] = (negative ? value.slice(1) : value).split('.')
  const integer = whole.replace(/^0+(?=\d)/, '')
  const prefix = integer.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',')
  return `${negative ? '−' : ''}₹${prefix ? prefix + ',' : ''}${integer.slice(-3)}.${decimals}`
}
