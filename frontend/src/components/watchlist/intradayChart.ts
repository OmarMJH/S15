import type { IntradayRange, IntradaySeries } from '../../api/client'
import { escapeHtml } from '../../lib/html'
import {
  formatChange,
  formatMarketMoment,
  formatMarketTime,
  formatMarketWeekday,
  formatValue,
} from '../../lib/format'
import type { ChartColors } from '../../lib/theme-context'
import { baseOption, type ChartOption } from '../charts/options'

const NBSP = ' '

const nyParts = new Intl.DateTimeFormat('en-US', {
  hour: 'numeric',
  minute: 'numeric',
  day: 'numeric',
  hourCycle: 'h23',
  timeZone: 'America/New_York',
})

function nyClock(iso: string): { day: number; hour: number; minute: number } {
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    Number(nyParts.formatToParts(new Date(iso)).find((p) => p.type === type)?.value ?? 0)
  return { day: part('day'), hour: part('hour'), minute: part('minute') }
}

/** Índices de la rejilla donde empieza cada sesión (en hora de Nueva York). */
export function sessionStarts(slots: string[]): Set<number> {
  const starts = new Set<number>()
  slots.forEach((slot, i) => {
    if (i === 0 || nyClock(slot).day !== nyClock(slots[i - 1]).day) starts.add(i)
  })
  return starts
}

/** Índices de las horas en punto (10:00, 11:00…): marcan el ritmo de las actualizaciones. */
export function hourMarks(slots: string[]): Set<number> {
  const marks = new Set<number>()
  slots.forEach((slot, i) => {
    if (nyClock(slot).minute === 0) marks.add(i)
  })
  return marks
}

/** Cambio de cada barra contra la base (el cierre anterior; si falta, la primera barra). */
export function toChanges(series: IntradaySeries): (number | null)[] {
  const base = series.reference ?? series.prices.find((p) => p != null) ?? null
  return series.prices.map((p) => (p == null || !base ? null : p / base - 1))
}

function signedPercent(value: number, digits: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '−' : ''
  return `${sign}${Math.abs(value * 100).toFixed(digits)}${NBSP}%`
}

/** Escala propia de cada gráfica, siempre con el cierre anterior (0 %) a la vista. */
export function changeBounds(changes: (number | null)[]): { min: number; max: number } {
  const values = changes.filter((v): v is number => v != null)
  const lo = Math.min(0, ...values)
  const hi = Math.max(0, ...values)
  const pad = (hi - lo) * 0.12 || 0.002
  return { min: lo - pad, max: hi + pad }
}

interface AxisParam {
  dataIndex: number
  seriesType?: string
}

/** Recorrido de un ticker: cambio contra el cierre anterior en barras de 15 minutos. */
export function intradayOption(
  colors: ChartColors,
  slots: string[],
  series: IntradaySeries,
  range: IntradayRange,
): ChartOption {
  const changes = toChanges(series)
  const { min, max } = changeBounds(changes)
  const digits = max - min < 0.02 ? 2 : 1
  const last = changes.findLastIndex((v) => v != null)
  const color =
    series.change == null || series.change === 0
      ? colors.ink2
      : series.change > 0
        ? colors.candleUp
        : colors.candleDown
  const starts = sessionStarts(slots)
  const hours = hourMarks(slots)
  const labelAt =
    range === '1D'
      ? (i: number) => hours.has(i) && nyClock(slots[i]).hour % 2 === 0
      : (i: number) => starts.has(i)
  const gridAt = range === '1D' ? (i: number) => hours.has(i) : (i: number) => starts.has(i)
  const base = baseOption(colors)

  return {
    ...base,
    legend: { show: false },
    grid: { left: 0, right: 4, top: 6, bottom: 0, containLabel: true },
    tooltip: {
      ...(base.tooltip as object),
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: colors.axis } },
      formatter: (params: AxisParam[]) => {
        const p = params.find((x) => x.seriesType === 'line')
        if (!p) return ''
        const price = series.prices[p.dataIndex]
        const change = changes[p.dataIndex]
        if (price == null) return ''
        return `${escapeHtml(formatMarketMoment(slots[p.dataIndex]))}<br/><b>${escapeHtml(
          formatValue(price, 'per_share'),
        )}</b> · ${escapeHtml(formatChange(change))}`
      },
    },
    xAxis: {
      type: 'category',
      data: slots,
      boundaryGap: false,
      axisLine: { lineStyle: { color: colors.axis } },
      axisTick: { show: false },
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        interval: (i: number) => labelAt(i),
        formatter: (iso: string) =>
          range === '1D' ? formatMarketTime(iso) : formatMarketWeekday(iso),
      },
      splitLine: {
        show: true,
        interval: (i: number) => gridAt(i),
        lineStyle: { color: colors.grid },
      },
    },
    yAxis: {
      type: 'value',
      position: 'right',
      min,
      max,
      splitNumber: 3,
      axisLabel: {
        color: colors.muted,
        fontSize: 10,
        showMinLabel: false,
        showMaxLabel: false,
        formatter: (v: number) => signedPercent(v, digits),
      },
      splitLine: { show: false },
    },
    series: [
      {
        type: 'line',
        data: changes,
        showSymbol: false,
        lineStyle: { width: 2, color },
        itemStyle: { color },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          lineStyle: { color: colors.muted, type: 'dashed', width: 1 },
          data: [{ yAxis: 0 }],
        },
      },
      {
        // La última actualización, marcada con un punto.
        type: 'scatter',
        data: changes.map((v, i) => (i === last ? v : null)),
        symbolSize: 8,
        itemStyle: { color, borderColor: colors.surface, borderWidth: 2 },
        silent: true,
        tooltip: { show: false },
      },
    ],
  }
}
