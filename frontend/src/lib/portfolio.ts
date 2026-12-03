/** Captura y CSV de transacciones del portafolio (PLAN.md 1.15). Los cálculos son del backend. */
import type { Transaction, TransactionKind } from '../api/client'
import { csvCell } from './screener'

export const TYPE_LABELS: Record<TransactionKind, string> = {
  buy: 'Compra',
  sell: 'Venta',
  dividend: 'Dividendo',
  deposit: 'Depósito',
  withdrawal: 'Retiro',
}

const CSV_TYPES: Record<TransactionKind, string> = {
  buy: 'compra',
  sell: 'venta',
  dividend: 'dividendo',
  deposit: 'deposito',
  withdrawal: 'retiro',
}

const HEADER = ['fecha', 'tipo', 'ticker', 'cantidad', 'precio', 'comision', 'monto', 'notas']

export const CSV_TEMPLATE =
  [
    HEADER.join(','),
    '2025-01-06,deposito,,,,,5000,',
    '2025-01-07,compra,AAPL,10,242.21,1.50,,',
    '2025-02-10,dividendo,AAPL,,,,2.50,solo si quieres corregir el calculado',
    '2025-03-03,venta,AAPL,4,238.03,1.50,,',
    '2025-03-04,retiro,,,,,500,',
  ].join('\n') + '\n'

export function isTrade(type: TransactionKind): boolean {
  return type === 'buy' || type === 'sell'
}

/** Número sin notación científica ni ceros de más: 1e-7 → "0.0000001". */
export function plainNumber(value: number): string {
  return value.toFixed(8).replace(/\.?0+$/, '')
}

/** CSV con el mismo formato que se importa: sirve de respaldo y para editar en Excel. */
export function transactionsToCsv(rows: Transaction[]): string {
  const num = (v: number | null) => (v === null ? '' : plainNumber(v))
  const lines = [...rows]
    .reverse() // la API manda primero lo más reciente
    .map((t) => [
      t.date,
      CSV_TYPES[t.type],
      t.ticker ?? '',
      num(t.quantity),
      num(t.price),
      isTrade(t.type) && t.fees > 0 ? num(t.fees) : '',
      num(t.amount),
      t.notes ?? '',
    ])
  return [HEADER, ...lines].map((r) => r.map(csvCell).join(',')).join('\n') + '\n'
}

/**
 * Lo que escribe el usuario ("$1,234.50") como texto numérico exacto para la API; `null` si está
 * vacío y `undefined` si no es un número ("1,5" es ambiguo y no se acepta).
 */
export function parseDecimal(text: string): string | null | undefined {
  const clean = text.replace(/[$\s]/g, '')
  if (!clean) return null
  if (!/^(\d+|\d{1,3}(,\d{3})+)?(\.\d+)?$/.test(clean)) return undefined
  return clean.replace(/,/g, '')
}

/** Texto de un archivo: UTF-8, o el Windows-1252 con el que Excel guarda un CSV simple. */
export function decodeCsv(bytes: ArrayBuffer): string {
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    return new TextDecoder('windows-1252').decode(bytes)
  }
}

/** Fecha local de hoy en ISO (la de `toISOString` es UTC: por la noche ya sería mañana). */
export function todayIso(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

// --- Series de rendimiento ----------------------------------------------------------------

export type HistoryRange = '6M' | '1A' | '3A' | '5A' | 'TODO'
const RANGE_MONTHS = { '6M': 6, '1A': 12, '3A': 36, '5A': 60 } as const

/**
 * Posición del último dato anterior o igual al inicio del rango (0 si la historia es más corta).
 * Es la misma base que usan los rendimientos por periodo del backend.
 */
export function rangeStart(dates: string[], range: HistoryRange): number {
  if (range === 'TODO' || dates.length === 0) return 0
  const [y, m, d] = dates[dates.length - 1].split('-').map(Number)
  const month = m - 1 - RANGE_MONTHS[range]
  const lastDay = new Date(Date.UTC(y, month + 1, 0)).getUTCDate() // 31 de mayo − 6 meses = 30 nov
  const start = new Date(Date.UTC(y, month, Math.min(d, lastDay))).toISOString().slice(0, 10)
  const next = dates.findIndex((day) => day > start)
  return Math.max(0, next - 1)
}

/** Serie desde `start`, en base 100 respecto de su primer valor. */
export function rebase(values: (number | null)[], start: number): (number | null)[] {
  const visible = values.slice(start)
  const base = visible.find((v) => v !== null)
  return base ? visible.map((v) => (v === null ? null : (100 * v) / base)) : visible
}
