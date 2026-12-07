/**
 * Formato numérico centralizado (PLAN.md 1.17 y 2.6).
 *
 * - Locale es-MX: punto decimal, como en los datos de EUA.
 * - Abreviaturas del mercado de EUA: B = miles de millones (en español "billón" es 10¹², por eso
 *   el tooltip muestra la cifra completa con `formatFull`).
 * - Porcentajes con 1 decimal, múltiplos con sufijo `x`, moneda USD.
 */

export type Format =
  'currency' | 'per_share' | 'shares' | 'percent' | 'multiple' | 'ratio' | 'days' | 'count'

export const EMPTY = '—'
/** Espacio no separable entre el número y su unidad: "30.7 %" nunca se parte en dos líneas. */
const NBSP = '\u00a0'
const LOCALE = 'es-MX'

const cache = new Map<string, Intl.NumberFormat>()
function nf(options: Intl.NumberFormatOptions): Intl.NumberFormat {
  const key = JSON.stringify(options)
  let formatter = cache.get(key)
  if (!formatter) {
    formatter = new Intl.NumberFormat(LOCALE, options)
    cache.set(key, formatter)
  }
  return formatter
}

const UNITS: [number, string][] = [
  [1e12, 'T'],
  [1e9, 'B'],
  [1e6, 'M'],
  [1e3, 'K'],
]

function isNumber(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

/** 1 234 567 890 → "1.2 B"; valores menores a mil van sin abreviar. */
export function abbreviate(value: number, digits = 1): string {
  const abs = Math.abs(value)
  for (const [size, suffix] of UNITS) {
    if (abs >= size) {
      return `${nf({ minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value / size)}${NBSP}${suffix}`
    }
  }
  return nf({ maximumFractionDigits: abs < 10 ? 2 : 0 }).format(value)
}

export function formatValue(value: number | null | undefined, format: Format): string {
  if (!isNumber(value)) return EMPTY
  switch (format) {
    case 'currency': {
      const sign = value < 0 ? '-' : ''
      const abs = Math.abs(value)
      if (abs < 1e4)
        return `${sign}$${nf({ minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(abs)}`
      return `${sign}$${abbreviate(abs)}`
    }
    case 'per_share':
      return `${value < 0 ? '-' : ''}$${nf({ minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Math.abs(value))}`
    case 'shares':
      return abbreviate(value)
    case 'percent':
      return `${nf({ minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value * 100)}${NBSP}%`
    case 'multiple':
      return `${nf({ minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)}x`
    case 'ratio':
      return nf({ minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)
    case 'days':
      return `${nf({ maximumFractionDigits: 0 }).format(value)}${NBSP}días`
    case 'count':
      return nf({ maximumFractionDigits: 0 }).format(value)
  }
}

/** Cifra completa para el tooltip: "1,234,567,890". */
export function formatFull(value: number | null | undefined, format: Format = 'currency'): string {
  if (!isNumber(value)) return EMPTY
  if (format === 'percent') return `${nf({ maximumFractionDigits: 4 }).format(value * 100)}${NBSP}%`
  const digits = format === 'per_share' || Math.abs(value) < 100 ? 4 : 0
  const body = nf({ maximumFractionDigits: digits }).format(value)
  return format === 'currency' || format === 'per_share' ? `$${body}` : body
}

/** Acciones con sus fracciones: "10", "0.3517", "1,250". */
export function formatQuantity(value: number | null | undefined): string {
  return isNumber(value) ? nf({ maximumFractionDigits: 6 }).format(value) : EMPTY
}

export type Trend = 'up' | 'down' | 'flat'

export function trend(value: number | null | undefined): Trend {
  if (!isNumber(value) || value === 0) return 'flat'
  return value > 0 ? 'up' : 'down'
}

const ARROWS: Record<Trend, string> = { up: '▲', down: '▼', flat: '■' }

/** Cambio con signo y flecha (nunca solo color, PLAN.md 1.17): "▲ +1.2 %". */
export function formatChange(value: number | null | undefined, format: Format = 'percent'): string {
  if (!isNumber(value)) return EMPTY
  const t = trend(value)
  const sign = value > 0 ? '+' : ''
  const body = format === 'percent' ? formatValue(value, 'percent') : formatValue(value, format)
  return `${ARROWS[t]} ${sign}${body}`
}

const dateFormat = new Intl.DateTimeFormat(LOCALE, {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
})
const dateTimeFormat = new Intl.DateTimeFormat(LOCALE, {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

const marketTimeFormat = new Intl.DateTimeFormat(LOCALE, {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: 'America/New_York',
})
const marketDayFormat = new Intl.DateTimeFormat(LOCALE, {
  weekday: 'long',
  day: 'numeric',
  month: 'short',
  timeZone: 'America/New_York',
})

/** Hora del mercado (Nueva York): "2026-12-07T16:00:00Z" → "11:00". */
export function formatMarketTime(iso: string | null | undefined): string {
  if (!iso) return EMPTY
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? EMPTY : marketTimeFormat.format(date)
}

const marketWeekdayFormat = new Intl.DateTimeFormat(LOCALE, {
  weekday: 'short',
  day: 'numeric',
  timeZone: 'America/New_York',
})

/** Día corto del mercado para ejes: "2025-02-26T14:30:00Z" → "mié 26". */
export function formatMarketWeekday(iso: string | null | undefined): string {
  if (!iso) return EMPTY
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? EMPTY : marketWeekdayFormat.format(date).replace(/\./g, '')
}

/** Sesión de NYSE por su fecha: "2025-03-04" → "martes 4 de mar". */
export function formatSessionDay(day: string | null | undefined): string {
  if (!day) return EMPTY
  // Mediodía UTC cae en el mismo día en Nueva York.
  const date = new Date(`${day}T17:00:00Z`)
  return Number.isNaN(date.getTime()) ? EMPTY : marketDayFormat.format(date).replace(/\./g, '')
}

/** Día y hora del mercado: "lunes 7 de dic, 11:00"; solo la hora si es el mismo día que `now`. */
export function formatMarketMoment(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return EMPTY
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return EMPTY
  const day = marketDayFormat.format(date).replace(/\./g, '')
  const time = marketTimeFormat.format(date)
  return day === marketDayFormat.format(now).replace(/\./g, '') ? time : `${day}, ${time}`
}

/** "2026-11-20" → "20 nov 2026". */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return EMPTY
  const date = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso)
  return Number.isNaN(date.getTime()) ? EMPTY : dateFormat.format(date).replace('.', '')
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return EMPTY
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? EMPTY : dateTimeFormat.format(date).replace('.', '')
}
