/** Transformaciones de la tabla de estados financieros (PLAN.md 1.5). */

export type Values = (number | null)[]

/**
 * Cambio contra `lag` periodos atrás: 1 en anual; 4 en trimestral (mismo trimestre del año
 * anterior) y en TTM. N/A si la base es ≤ 0.
 */
export function yoy(values: Values, lag: number): Values {
  return values.map((value, i) => {
    const base = i >= lag ? values[i - lag] : null
    if (value === null || base === null || base <= 0) return null
    return value / base - 1
  })
}

/** CAGR del último valor contra `years` periodos anuales atrás; null si falta historia o hay ≤ 0. */
export function cagr(values: Values, years: number): number | null {
  if (values.length <= years) return null
  const end = values[values.length - 1]
  const start = values[values.length - 1 - years]
  if (end === null || start === null) return null
  if (start <= 0 || end <= 0) return null
  return (end / start) ** (1 / years) - 1
}

/** Vista common-size: cada valor como fracción de la base del mismo periodo. */
export function commonSize(values: Values, base: Values): Values {
  return values.map((value, i) => {
    const b = base[i]
    if (value === null || b === null || b === 0) return null
    return value / b
  })
}

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value
}

/** CSV con periodos en columnas y partidas en filas (valores crudos, sin abreviar). */
export function toCsv(headers: string[], rows: { label: string; values: Values }[]): string {
  const lines = [['Partida', ...headers].map(csvCell).join(',')]
  for (const row of rows) {
    lines.push(
      [row.label, ...row.values.map((v) => (v === null ? '' : String(v)))].map(csvCell).join(','),
    )
  }
  return lines.join('\n') + '\n'
}

export function downloadText(
  filename: string,
  text: string,
  mime = 'text/csv;charset=utf-8',
): void {
  const blob = new Blob(['\uFEFF', text], { type: mime })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

/** Media y desviación estándar de una serie (para la banda ±1σ de la historia de un ratio). */
export function meanStd(values: Values): { mean: number; std: number } | null {
  const xs = values.filter((v): v is number => v !== null)
  if (xs.length < 2) return null
  const mean = xs.reduce((a, b) => a + b, 0) / xs.length
  const variance = xs.reduce((a, b) => a + (b - mean) ** 2, 0) / (xs.length - 1)
  return { mean, std: Math.sqrt(variance) }
}
