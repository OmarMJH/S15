import type { CSSProperties } from 'react'

import type { CompareMetric, CompareRow } from '../api/client'
import { divergingColor, readableOn } from './color'
import { formatValue } from './format'
import type { ChartColors } from './theme-context'

/** Fondo de una celda según su percentil (azul = el mejor del grupo, rojo = el peor). */
export function percentileStyle(
  pct: number | null | undefined,
  colors: ChartColors,
): CSSProperties | undefined {
  if (pct == null) return undefined
  const background = divergingColor(pct - 50, 50, colors.divNeg, colors.divMid, colors.divPos)
  return { backgroundColor: background, color: readableOn(background, colors.ink, colors.surface) }
}

export function percentileTitle(pct: number | null | undefined): string | undefined {
  return pct == null ? undefined : `Percentil ${pct.toFixed(0)} en el grupo (100 = el mejor)`
}

export function formatMetric(row: CompareRow, metric: CompareMetric): string {
  return formatValue(row.values[metric.key], metric.format)
}
