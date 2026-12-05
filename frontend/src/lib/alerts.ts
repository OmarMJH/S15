import type { AlertKind, AlertRule, AlertScope } from '../api/client'

export const KIND_LABELS: Record<AlertKind, string> = {
  price: 'Precio',
  sma_cross: 'Medias',
  rsi: 'RSI',
  score: 'Score',
  earnings: 'Resultados',
}

/** Con espacios no separables: en el selector cada opción va en una sola línea (390 px). */
export const SCOPE_LABELS: Record<AlertScope, string> = {
  ticker: 'Un\u00a0ticker',
  watchlist: 'Lista',
  portfolio: 'Portafolio',
  tracked: 'Lista\u00a0y\u00a0portafolio',
}

/** Glosario de cada tipo de alerta. */
export const KIND_GLOSSARY: Record<AlertKind, string> = {
  price: 'alert_price',
  sma_cross: 'alert_sma_cross',
  rsi: 'alert_rsi',
  score: 'alert_score',
  earnings: 'alert_earnings',
}

/** Umbral habitual del RSI según la dirección (sobrecompra o sobreventa). */
export const RSI_DEFAULT = { above: '70', below: '30' } as const

export const DEFAULT_DAYS = '7'

/** Tickers de la regla que cumplen hoy su condición (en scores no aplica). */
export function metStates(rule: AlertRule) {
  return rule.states.filter((s) => s.met === true)
}
