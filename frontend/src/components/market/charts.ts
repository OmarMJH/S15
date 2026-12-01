import type { Market, MacroSeriesView } from '../../api/client'
import { formatDate } from '../../lib/format'
import type { ChartColors } from '../../lib/theme-context'
import { axisStyle, baseOption, type ChartOption } from '../charts/options'

export function macroFormat(
  unit: MacroSeriesView['unit'],
  value: number | null | undefined,
): string {
  if (value == null) return '—'
  return unit === 'percent' ? `${value.toFixed(2)} %` : value.toFixed(2)
}

/** Historia de una serie macro; el PIB va en barras y las tasas con su línea de 0. */
export function macroOption(colors: ChartColors, series: MacroSeriesView): ChartOption {
  const fmt = (v: number) => macroFormat(series.unit, v)
  const bars = series.series_id === 'GDPC1'
  const crossesZero = series.history.some((p) => p.value < 0)
  return {
    ...baseOption(colors),
    legend: { show: false },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      trigger: 'axis',
      valueFormatter: (v: unknown) => (typeof v === 'number' ? fmt(v) : '—'),
    },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: series.history.map((p) => p.date),
      boundaryGap: bars,
      ...axisStyle(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (v: string) => formatDate(v),
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      scale: !bars,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: fmt },
    },
    series: [
      {
        name: series.label,
        type: bars ? 'bar' : 'line',
        data: series.history.map((p) => p.value),
        showSymbol: false,
        barMaxWidth: 10,
        lineStyle: { width: 2, color: colors.series[0] },
        itemStyle: bars
          ? {
              color: (p: { value: number }) => (p.value < 0 ? colors.down : colors.series[0]),
            }
          : { color: colors.series[0] },
        markLine:
          crossesZero || series.series_id === 'T10Y2Y'
            ? {
                silent: true,
                symbol: 'none',
                lineStyle: { color: colors.ink2, type: 'dashed', width: 1 },
                label: { show: false },
                data: [{ yAxis: 0 }],
              }
            : undefined,
      },
    ],
  }
}

/** Curva de rendimientos: hoy contra hace un año, por vencimiento. */
export function curveOption(colors: ChartColors, curve: Market['yield_curve']): ChartOption {
  const fmt = (v: number) => `${v.toFixed(2)} %`
  const base = baseOption(colors)
  return {
    ...base,
    tooltip: {
      ...(base.tooltip as object),
      trigger: 'axis',
      valueFormatter: (v: unknown) => (typeof v === 'number' ? fmt(v) : '—'),
    },
    grid: { left: 8, right: 16, top: 52, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: curve.today.map((p) => p.label),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      scale: true,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: fmt },
    },
    series: [
      {
        name: `Hoy (${curve.as_of ? formatDate(curve.as_of) : '—'})`,
        type: 'line',
        data: curve.today.map((p) => p.value),
        symbolSize: 8,
        lineStyle: { width: 2.5, color: colors.series[0] },
        itemStyle: { color: colors.series[0] },
        connectNulls: true,
      },
      {
        name: `Hace un año (${curve.year_ago_date ? formatDate(curve.year_ago_date) : '—'})`,
        type: 'line',
        data: curve.year_ago.map((p) => p.value),
        symbolSize: 6,
        lineStyle: { width: 2, color: colors.muted, type: 'dashed' },
        itemStyle: { color: colors.muted },
        connectNulls: true,
      },
    ],
  }
}
