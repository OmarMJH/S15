import type { CompareMetric, CompareRow, Performance } from '../../api/client'
import { formatValue } from '../../lib/format'
import { escapeHtml } from '../../lib/html'
import type { ChartColors } from '../../lib/theme-context'
import { axisStyle, baseOption, type ChartOption } from '../charts/options'

export interface LineStyle {
  color: string
  width: number
  dashed?: boolean
  /** Sin entrada en la leyenda ni etiqueta al final (pares en gris). */
  quiet?: boolean
}

const pct = (v: number) => formatValue(v / 100 - 1, 'percent')

/** Rendimiento total en base 100: una línea por ticker con el estilo indicado. */
export function performanceOption(
  colors: ChartColors,
  perf: Performance,
  styles: Record<string, LineStyle>,
): ChartOption {
  const base = baseOption(colors)
  const styleOf = (ticker: string): LineStyle | undefined => styles[ticker]
  const quiet = (ticker: string) => styleOf(ticker)?.quiet ?? false
  const ordered = [...perf.series].sort((a, b) => Number(quiet(a.ticker)) - Number(quiet(b.ticker)))
  return {
    ...base,
    legend: {
      ...(base.legend as object),
      data: ordered.filter((s) => !quiet(s.ticker)).map((s) => s.ticker),
    },
    grid: { left: 8, right: 56, top: 32, bottom: 8, containLabel: true },
    tooltip: {
      ...(base.tooltip as object),
      trigger: 'axis',
      order: 'valueDesc',
      valueFormatter: (v: unknown) => (typeof v === 'number' ? pct(v) : '—'),
    },
    xAxis: {
      type: 'category',
      data: perf.dates,
      boundaryGap: false,
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      scale: true,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: (v: number) => pct(v) },
    },
    series: ordered.map((s) => {
      const style = styleOf(s.ticker) ?? { color: colors.muted, width: 1, quiet: true }
      return {
        name: s.ticker,
        type: 'line',
        data: s.values,
        showSymbol: false,
        connectNulls: true,
        z: style.quiet ? 1 : 3,
        lineStyle: {
          color: style.color,
          width: style.width,
          type: style.dashed ? 'dashed' : 'solid',
          opacity: style.quiet ? 0.55 : 1,
        },
        itemStyle: { color: style.color },
        emphasis: { focus: 'series', lineStyle: { width: Math.max(style.width, 2.5), opacity: 1 } },
        endLabel: style.quiet
          ? undefined
          : { show: true, formatter: '{a}', color: colors.ink2, fontSize: 11 },
        labelLayout: { moveOverlap: 'shiftY' },
        markLine:
          s === ordered[ordered.length - 1]
            ? {
                silent: true,
                symbol: 'none',
                lineStyle: { color: colors.axis, type: 'dashed', width: 1 },
                label: { show: false },
                data: [{ yAxis: 100 }],
              }
            : undefined,
      }
    }),
  }
}

/** Dispersión de dos métricas: tamaño del punto = market cap, la empresa resaltada. */
export function scatterOption(
  colors: ChartColors,
  rows: CompareRow[],
  highlight: string | null,
  x: CompareMetric,
  y: CompareMetric,
): ChartOption {
  const caps = rows.map((r) => r.values.market_cap ?? 0)
  const maxCap = Math.max(...caps, 1)
  const size = (cap: number | null | undefined) => 10 + 26 * Math.sqrt((cap ?? 0) / maxCap)
  const points = rows
    .filter((r) => r.values[x.key] != null && r.values[y.key] != null)
    .map((r) => ({
      name: r.ticker,
      value: [r.values[x.key], r.values[y.key], r.values.market_cap ?? null],
      symbolSize: size(r.values.market_cap),
    }))
  const fmtX = (v: number) => formatValue(v, x.format)
  const fmtY = (v: number) => formatValue(v, y.format)
  const base = baseOption(colors)
  const series = (name: string, data: typeof points, color: string, z: number) => ({
    name,
    type: 'scatter',
    data,
    z,
    itemStyle: { color, borderColor: colors.surface, borderWidth: 2, opacity: 0.9 },
    label: {
      show: true,
      formatter: '{b}',
      position: 'top',
      color: colors.ink2,
      fontSize: 11,
    },
  })
  return {
    ...base,
    legend: { show: false },
    grid: { left: 8, right: 24, top: 24, bottom: 28, containLabel: true },
    tooltip: {
      ...(base.tooltip as object),
      trigger: 'item',
      formatter: (p: { name: string; value: [number, number, number | null] }) =>
        `<strong>${escapeHtml(p.name)}</strong><br/>${escapeHtml(x.label)}: ${fmtX(
          p.value[0],
        )}<br/>${escapeHtml(y.label)}: ${fmtY(p.value[1])}<br/>Market cap: ${formatValue(
          p.value[2],
          'currency',
        )}`,
    },
    xAxis: {
      type: 'value',
      scale: true,
      name: x.label,
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: { color: colors.ink2 },
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: fmtX },
    },
    yAxis: {
      type: 'value',
      scale: true,
      name: y.label,
      nameTextStyle: { color: colors.ink2, align: 'left' },
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: fmtY },
    },
    series: [
      series(
        'Pares',
        points.filter((p) => p.name !== highlight),
        colors.series[1],
        2,
      ),
      series(
        highlight ?? '',
        points.filter((p) => p.name === highlight),
        colors.series[0],
        3,
      ),
    ],
  }
}
