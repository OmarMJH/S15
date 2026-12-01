import type { ChartEvent } from '../api/client'

export type EventGroup = 'earnings' | 'dividend' | 'split' | 'insiders'

export const EVENT_GROUPS: { id: EventGroup; label: string; types: ChartEvent['type'][] }[] = [
  { id: 'earnings', label: 'Resultados', types: ['earnings', 'filing'] },
  { id: 'dividend', label: 'Dividendos', types: ['dividend'] },
  { id: 'split', label: 'Splits', types: ['split'] },
  { id: 'insiders', label: 'Compras y ventas de insiders', types: ['insider_buy', 'insider_sell'] },
]

/**
 * Fecha de la vela que contiene cada evento: la primera con fecha igual o posterior (las
 * velas semanales y mensuales llevan el último día hábil del periodo; un evento en fin de
 * semana cae en la siguiente sesión). `null` si es posterior a la última vela.
 */
export function barDateFor(barDates: string[], eventDate: string): string | null {
  let lo = 0
  let hi = barDates.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (barDates[mid] < eventDate) lo = mid + 1
    else hi = mid
  }
  return lo < barDates.length ? barDates[lo] : null
}
