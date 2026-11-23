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
  { value: '1M', label: '1M' },
  { value: '6M', label: '6M' },
  { value: 'YTD', label: 'YTD' },
  { value: '1A', label: '1A' },
  { value: '5A', label: '5A' },
  { value: 'MAX', label: 'Máx' },
]
