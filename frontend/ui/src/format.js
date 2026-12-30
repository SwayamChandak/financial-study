export const dateTime = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
})
export const money = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const wholeNumber = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const RUPEE = '₹'

function finite(value) {
  return typeof value === 'number' && Number.isFinite(value)
}

export function inr(value) {
  if (!finite(value)) return '—'
  const text = `${RUPEE}${money.format(Math.abs(value))}`
  return value < 0 && money.format(Math.abs(value)) !== '0.00' ? `-${text}` : text
}

export function inrWhole(value) {
  return finite(value) ? `${RUPEE}${wholeNumber.format(value)}` : '—'
}

export function signedInr(value) {
  if (!finite(value)) return '—'
  const formatted = money.format(Math.abs(value))
  if (formatted === '0.00') return `${RUPEE}0.00`
  return `${value < 0 ? '-' : '+'}${RUPEE}${formatted}`
}

export function percent(value, digits = 2) {
  return finite(value) ? `${value.toFixed(digits)}%` : '—'
}

export function signedPercent(value, digits = 2) {
  if (!finite(value)) return '—'
  const text = Math.abs(value).toFixed(digits)
  if (Number(text) === 0) return `${text}%`
  return `${value < 0 ? '-' : '+'}${text}%`
}

export function pnlClass(value) {
  if (!finite(value) || money.format(Math.abs(value)) === '0.00') return 'trade-flat'
  return value > 0 ? 'trade-gain' : 'trade-loss'
}

/** Percentage move from the first candle's open to the latest price. */
export function rangeChange(candles, price) {
  const start = candles?.[0]?.open
  return finite(price) && finite(start) && start > 0 ? ((price - start) / start) * 100 : null
}

export function duration(seconds) {
  if (!finite(seconds) || seconds < 0) return '—'
  const total = Math.floor(seconds)
  if (total < 60) return `${total}s`
  const minutes = Math.floor(total / 60)
  if (minutes < 60) return `${minutes}m`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return minutes % 60 ? `${hours}h ${minutes % 60}m` : `${hours}h`
  const days = Math.floor(hours / 24)
  return hours % 24 ? `${days}d ${hours % 24}h` : `${days}d`
}

const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i

export function istDateTime(value) {
  if (value == null || value === '') return '—'
  let date
  if (typeof value === 'number') date = new Date(value * 1000)
  else date = new Date(HAS_ZONE.test(value) || !value.includes('T') ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? '—' : dateTime.format(date)
}
