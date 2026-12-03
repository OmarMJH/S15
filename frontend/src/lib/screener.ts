/**
 * Screener sobre la lista de interés (PLAN.md 1.11 y 2.5): el backend manda la foto completa y
 * aquí se filtra, ordena y exporta al instante. Las fórmulas viven en el backend; esto solo
 * compara valores ya calculados.
 */
import type { FieldDef, ScreenFilter, ScreenSort, Tag, WatchlistItem } from '../api/client'
import { formatValue } from './format'

/** Un cruce de la SMA 50 sobre la SMA 200 de las últimas N sesiones es "reciente". */
export const RECENT_CROSS = 20

export const ZONE_LABELS: Record<string, string> = {
  segura: 'segura',
  gris: 'gris',
  peligro: 'peligro',
}

/** Filtros rápidos de señales técnicas (PLAN.md 1.11): sí/no del snapshot o un rango fijo. */
export const QUICK_SIGNALS: { id: string; label: string; filter: ScreenFilter }[] = [
  {
    id: 'above_sma200',
    label: 'Precio > SMA 200',
    filter: { kind: 'flag', field: 'above_sma200' },
  },
  {
    id: 'golden_recent',
    label: `Golden cross reciente (≤ ${String(RECENT_CROSS)} sesiones)`,
    filter: { kind: 'range', field: 'golden_cross_days', max: RECENT_CROSS },
  },
  { id: 'rsi_oversold', label: 'RSI < 30', filter: { kind: 'range', field: 'rsi_14', max: 30 } },
  {
    id: 'macd_bullish',
    label: 'MACD sobre su señal',
    filter: { kind: 'flag', field: 'macd_bullish' },
  },
]

function itemCategory(item: WatchlistItem, field: 'sector' | 'altman_zone' | 'tags'): string[] {
  if (field === 'tags') return item.tags.map(String)
  const value = field === 'sector' ? item.sector : item.altman_zone
  return value ? [value] : []
}

export function matches(item: WatchlistItem, filter: ScreenFilter): boolean {
  switch (filter.kind) {
    case 'range': {
      const value = item.values[filter.field]
      if (value == null) return false // N/A nunca cumple un rango
      if (filter.min != null && value < filter.min) return false
      if (filter.max != null && value > filter.max) return false
      return true
    }
    case 'flag':
      return item.flags[filter.field] === true
    case 'in': {
      const have = itemCategory(item, filter.field)
      return filter.values.some((v) => have.includes(v))
    }
  }
}

export function applyFilters(items: WatchlistItem[], filters: ScreenFilter[]): WatchlistItem[] {
  return items.filter((item) => filters.every((f) => matches(item, f)))
}

/** Mismo filtro (para quitarlo o detectar si ya está). */
export function sameFilter(a: ScreenFilter, b: ScreenFilter): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function toggleFilter(filters: ScreenFilter[], filter: ScreenFilter): ScreenFilter[] {
  return filters.some((f) => sameFilter(f, filter))
    ? filters.filter((f) => !sameFilter(f, filter))
    : [...filters, filter]
}

/** Agrega o quita un valor de un filtro `in`; sin valores, el filtro desaparece. */
export function toggleInValue(
  filters: ScreenFilter[],
  field: 'sector' | 'altman_zone' | 'tags',
  value: string,
): ScreenFilter[] {
  const current = filters.find((f) => f.kind === 'in' && f.field === field)
  const values = current?.kind === 'in' ? current.values : []
  const next = values.includes(value) ? values.filter((v) => v !== value) : [...values, value]
  const rest = filters.filter((f) => !(f.kind === 'in' && f.field === field))
  return next.length ? [...rest, { kind: 'in', field, values: next }] : rest
}

export function inValues(
  filters: ScreenFilter[],
  field: 'sector' | 'altman_zone' | 'tags',
): string[] {
  const found = filters.find((f) => f.kind === 'in' && f.field === field)
  return found?.kind === 'in' ? found.values : []
}

/** Texto del filtro para su etiqueta: "P/E (TTM) ≤ 15.0x", "Sector: Salud o Energía". */
export function describeFilter(
  filter: ScreenFilter,
  fields: Map<string, FieldDef>,
  flags: Map<string, string>,
  tags: Map<number, Tag>,
): string {
  switch (filter.kind) {
    case 'range': {
      const quick = QUICK_SIGNALS.find((q) => sameFilter(q.filter, filter))
      if (quick) return quick.label
      const field = fields.get(filter.field)
      const label = field?.label ?? filter.field
      const fmt = (v: number) => (field ? formatValue(v, field.format) : String(v))
      if (filter.min != null && filter.max != null)
        return `${label} entre ${fmt(filter.min)} y ${fmt(filter.max)}`
      if (filter.min != null) return `${label} ≥ ${fmt(filter.min)}`
      if (filter.max != null) return `${label} ≤ ${fmt(filter.max)}`
      return `${label} con dato`
    }
    case 'flag':
      return flags.get(filter.field) ?? filter.field
    case 'in': {
      const names =
        filter.field === 'tags'
          ? filter.values.map((v) => tags.get(Number(v))?.name ?? `#${v}`)
          : filter.values
      const label =
        filter.field === 'sector' ? 'Sector' : filter.field === 'tags' ? 'Etiqueta' : 'Zona Z'
      return `${label}: ${names.join(' o ')}`
    }
  }
}

/** Valor para ordenar: número del snapshot, o el texto de ticker y sector. */
function sortValue(item: WatchlistItem, field: string): number | string | null {
  if (field === 'ticker') return item.ticker
  if (field === 'sector') return item.sector ?? (item.type === 'etf' ? 'ETF' : null)
  return item.values[field] ?? null
}

/** Orden con los N/A siempre al final, como la tabla. */
export function sortItems(items: WatchlistItem[], sort: ScreenSort | null): WatchlistItem[] {
  if (!sort) return items
  const dir = sort.desc ? -1 : 1
  return [...items].sort((a, b) => {
    const va = sortValue(a, sort.field)
    const vb = sortValue(b, sort.field)
    if (va === null || vb === null) return va === vb ? 0 : va === null ? 1 : -1
    if (typeof va === 'string' || typeof vb === 'string')
      return String(va).localeCompare(String(vb), 'es') * dir
    return (va - vb) * dir
  })
}

export function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value
}

/**
 * CSV de las filas visibles: ticker, nombre, sector y las columnas elegidas. Los porcentajes van
 * en puntos (12.3 = 12.3 %) y el encabezado lo indica; N/A queda vacío.
 */
export function toCsv(items: WatchlistItem[], columns: FieldDef[]): string {
  const header = [
    'Ticker',
    'Nombre',
    'Sector',
    ...columns.map((c) => (c.format === 'percent' ? `${c.label} (%)` : c.label)),
  ]
  const rows = items.map((item) => [
    item.ticker,
    item.name ?? '',
    item.sector ?? (item.type === 'etf' ? 'ETF' : ''),
    ...columns.map((c) => {
      const v = item.values[c.key]
      if (v == null) return ''
      return String(c.format === 'percent' ? Math.round(v * 1e6) / 1e4 : v)
    }),
  ])
  return [header, ...rows].map((r) => r.map(csvCell).join(',')).join('\n') + '\n'
}

/** Convierte lo que escribe el usuario a la escala del dato: en porcentajes, 15 → 0.15. */
export function parseBound(text: string, format: FieldDef['format']): number | null {
  const clean = text.trim().replace(',', '.')
  if (!clean) return null
  const n = Number(clean)
  if (!Number.isFinite(n)) return null
  return format === 'percent' ? n / 100 : n
}
