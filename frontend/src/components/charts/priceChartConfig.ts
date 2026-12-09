import type { PriceRange } from '../../api/client'

export type ChartType = 'candles' | 'line' | 'area'
export type PaneKey = 'volume' | 'rsi' | 'macd' | 'stochastic' | 'adx' | 'obv' | 'atr'

/** Superpuestos del panel de precio: clave de indicador → [etiqueta, índice de color]. */
export const OVERLAYS: Record<string, { label: string; color: number }> = {
  sma_20: { label: 'SMA 20', color: 2 },
  sma_50: { label: 'SMA 50', color: 1 },
  sma_200: { label: 'SMA 200', color: 3 },
  ema_12: { label: 'EMA 12', color: 4 },
  ema_26: { label: 'EMA 26', color: 5 },
  bb_upper: { label: 'Bollinger sup.', color: 0 },
  bb_middle: { label: 'Bollinger media', color: 0 },
  bb_lower: { label: 'Bollinger inf.', color: 0 },
}

export const PANES: Record<PaneKey, { label: string; series: string[] }> = {
  volume: { label: 'Volumen', series: [] },
  rsi: { label: 'RSI (14)', series: ['rsi_14'] },
  macd: { label: 'MACD (12, 26, 9)', series: ['macd', 'macd_signal', 'macd_hist'] },
  stochastic: { label: 'Estocástico (14, 3)', series: ['stoch_k', 'stoch_d'] },
  adx: { label: 'ADX (14)', series: ['adx', 'plus_di', 'minus_di'] },
  obv: { label: 'OBV', series: ['obv'] },
  atr: { label: 'ATR (14)', series: ['atr_14'] },
}

export const RANGES: { value: PriceRange; label: string }[] = [
  { value: '1D', label: '1D' },
  { value: '1S', label: '1S' },
  { value: '1M', label: '1M' },
  { value: '6M', label: '6M' },
  { value: 'YTD', label: 'YTD' },
  { value: '1A', label: '1A' },
  { value: '5A', label: '5A' },
  { value: 'MAX', label: 'Máx' },
]

/** Paneles que en 1D y 1S no se dibujan: el volumen de 15 min de Yahoo no es confiable. */
export const INTRADAY_HIDDEN_PANES: ReadonlySet<PaneKey> = new Set<PaneKey>(['volume', 'obv'])

/** Rangos con barras de 15 minutos (sin ajustar, en hora de Nueva York). */
export function isIntradayRange(range: PriceRange): boolean {
  return range === '1D' || range === '1S'
}

const nyParts = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/**
 * Hora de reloj de Nueva York como segundos "UTC": lightweight-charts muestra las marcas de
 * tiempo en UTC, así que el eje queda en hora del mercado ("2025-03-04T14:30:00Z" → 9:30).
 */
export function marketClockSeconds(iso: string): number {
  const parts = Object.fromEntries(
    nyParts.formatToParts(new Date(iso)).map((p) => [p.type, Number(p.value)]),
  )
  return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute) / 1000
}
