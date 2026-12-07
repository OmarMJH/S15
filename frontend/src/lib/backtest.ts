/**
 * Backtesting (PLAN.md 3.3): el backend simula con los datos guardados; aquí se arma la petición
 * con lo que escribe el usuario y se ordenan las cifras del resultado.
 */
import type {
  BacktestFrequency,
  BacktestIn,
  BacktestLine,
  BacktestRebalance,
  BacktestTrade,
  ScreenFilter,
  ScreenSort,
} from '../api/client'
import type { Format } from './format'
import { parseDecimal } from './portfolio'

export type Strategy = 'sma_cross' | 'screen'
export type Universe = 'watchlist' | 'tickers'

export const STRATEGIES: { value: Strategy; label: string }[] = [
  { value: 'sma_cross', label: 'Cruce de medias' },
  { value: 'screen', label: 'Screener' },
]

export const UNIVERSES: { value: Universe; label: string }[] = [
  { value: 'watchlist', label: 'Mi lista de interés' },
  { value: 'tickers', label: 'Tickers que escribo' },
]

export const FREQUENCIES: { value: BacktestFrequency; label: string }[] = [
  { value: 'month', label: 'Mensual' },
  { value: 'quarter', label: 'Trimestral' },
  { value: 'year', label: 'Anual' },
]

export const MAX_TICKERS = 40
export const DEFAULT_YEARS = 10

/** Lo que el usuario escribe, tal cual (los números se validan al correr). */
export interface BacktestForm {
  strategy: Strategy
  ticker: string
  fast: string
  slow: string
  universe: Universe
  tickers: string
  /** Definición elegida: "preset:value", "saved:3" o "" (ninguna). */
  source: string
  label: string | null
  filters: ScreenFilter[]
  sort: ScreenSort | null
  /** Quedarse con los N primeros según el orden; vacío = todos los que pasan. */
  top: string
  frequency: BacktestFrequency
  start: string
  end: string
  capital: string
  /** Costo por operación, en %. */
  cost: string
}

/** Fecha local (no UTC: de noche en México ya es mañana en UTC). */
function isoDay(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${String(date.getFullYear())}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function initialForm(ticker: string | null, today = new Date()): BacktestForm {
  const start = new Date(today)
  start.setFullYear(start.getFullYear() - DEFAULT_YEARS)
  return {
    strategy: 'sma_cross',
    ticker: ticker?.toUpperCase() ?? '',
    fast: '50',
    slow: '200',
    universe: 'watchlist',
    tickers: '',
    source: '',
    label: null,
    filters: [],
    sort: null,
    top: '',
    frequency: 'quarter',
    start: isoDay(start),
    end: isoDay(today),
    capital: '10,000',
    cost: '0.1',
  }
}

/** "aapl, msft  nvda" → ["AAPL", "MSFT", "NVDA"], sin repetidos y en el orden escrito. */
export function parseTickers(text: string): string[] {
  return [
    ...new Set(
      text
        .toUpperCase()
        .split(/[\s,;]+/)
        .filter(Boolean),
    ),
  ]
}

function integer(text: string): number | null {
  const clean = text.trim()
  return /^\d+$/.test(clean) ? Number(clean) : null
}

function decimal(text: string): number | null {
  const clean = parseDecimal(text)
  return clean ? Number(clean) : null
}

/** Petición para la API, o el primer problema que impide correrla (en palabras del usuario). */
export function buildRequest(form: BacktestForm): { body: BacktestIn } | { error: string } {
  const capital = decimal(form.capital)
  if (capital === null || capital <= 0) return { error: 'El capital tiene que ser mayor que 0.' }
  const cost = decimal(form.cost.replace('%', ''))
  if (cost === null && form.cost.trim()) return { error: 'El costo es un porcentaje: 0.1, 0.25…' }
  if (cost !== null && cost > 5) return { error: 'El costo por operación es de 5 % como máximo.' }
  if (form.start && form.end && form.start >= form.end)
    return { error: 'El inicio tiene que ser anterior al fin.' }
  const common = {
    start: form.start || null,
    end: form.end || null,
    capital,
    cost_pct: cost ?? 0,
  }

  if (form.strategy === 'sma_cross') {
    const ticker = form.ticker.trim().toUpperCase()
    if (!ticker) return { error: 'Escribe el ticker.' }
    const fast = integer(form.fast)
    const slow = integer(form.slow)
    if (fast === null || slow === null) return { error: 'Las SMA son números de sesiones.' }
    if (fast < 2 || slow > 400 || fast >= slow)
      return { error: 'La SMA rápida tiene que ser más corta que la lenta (entre 2 y 400).' }
    return { body: { kind: 'sma_cross', ...common, ticker, fast, slow } }
  }

  if (form.filters.length === 0)
    return { error: 'Elige un preset o un filtro guardado: sin filtros es el universo completo.' }
  const tickers = form.universe === 'tickers' ? parseTickers(form.tickers) : []
  if (form.universe === 'tickers' && tickers.length === 0)
    return { error: 'Escribe al menos un ticker.' }
  if (tickers.length > MAX_TICKERS)
    return { error: `El universo admite hasta ${String(MAX_TICKERS)} tickers.` }
  let maxPositions: number | null = null
  if (form.top.trim()) {
    maxPositions = integer(form.top)
    if (maxPositions === null || maxPositions < 1 || maxPositions > 50)
      return { error: 'Los N primeros: un número entre 1 y 50.' }
    if (!form.sort) return { error: 'Para quedarse con los N primeros hace falta un orden.' }
  }
  return {
    body: {
      kind: 'screen',
      ...common,
      universe: form.universe,
      tickers,
      filters: form.filters,
      sort: form.sort,
      max_positions: maxPositions,
      frequency: form.frequency,
      label: form.label,
    },
  }
}

/** Filas de la tabla comparativa (una columna por línea del resultado). */
export const RESULT_ROWS: {
  key: 'final_value' | 'total_return' | 'cagr' | 'volatility' | 'sharpe' | 'max_drawdown'
  label: string
  format: Format
  glossary: string
}[] = [
  { key: 'final_value', label: 'Valor final', format: 'currency', glossary: 'final_value' },
  { key: 'total_return', label: 'Rendimiento total', format: 'percent', glossary: 'total_return' },
  { key: 'cagr', label: 'CAGR', format: 'percent', glossary: 'cagr_1y' },
  { key: 'volatility', label: 'Volatilidad anualizada', format: 'percent', glossary: 'volatility' },
  { key: 'sharpe', label: 'Sharpe', format: 'ratio', glossary: 'sharpe' },
  { key: 'max_drawdown', label: 'Máx. drawdown', format: 'percent', glossary: 'max_drawdown' },
]

/** La línea con mejor CAGR (para resaltarla); empates o sin dato, ninguna. */
export function bestLine(lines: BacktestLine[]): string | null {
  const ranked = lines.filter((l) => l.cagr !== null).sort((a, b) => (b.cagr ?? 0) - (a.cagr ?? 0))
  if (ranked.length < 2 || ranked[0].cagr === ranked[1].cagr) return null
  return ranked[0].key
}

/** Lo más reciente primero, como la bandeja de avisos. */
export function newestFirst<T extends BacktestTrade | BacktestRebalance>(rows: T[]): T[] {
  return [...rows].reverse()
}
