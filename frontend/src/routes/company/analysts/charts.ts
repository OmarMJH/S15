import type { Analysts, CompanyEvents, Ownership } from '../../../api/client'
import { axisStyle, baseOption, type ChartOption } from '../../../components/charts/options'
import { mix } from '../../../lib/color'
import { abbreviate, formatChange, formatValue } from '../../../lib/format'
import type { ChartColors } from '../../../lib/theme-context'

const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']

export function monthLabel(iso: string): string {
  const [y, m] = iso.split('-')
  return `${MONTHS[Number(m) - 1]} ${y.slice(2)}`
}

function axisTooltip(colors: ChartColors) {
  return { ...(baseOption(colors).tooltip as object), trigger: 'axis' }
}

/** Recomendaciones por mes: barras apiladas de "compra fuerte" (azul) a "venta fuerte" (rojo). */
export function recommendationsOption(
  colors: ChartColors,
  recs: Analysts['recommendations'],
): ChartOption {
  const levels: { key: keyof (typeof recs)[number]; name: string; color: string }[] = [
    { key: 'strong_sell', name: 'Venta fuerte', color: colors.divNeg },
    { key: 'sell', name: 'Venta', color: mix(colors.divNeg, colors.surface, 0.45) },
    { key: 'hold', name: 'Mantener', color: colors.axis },
    { key: 'buy', name: 'Compra', color: mix(colors.divPos, colors.surface, 0.45) },
    { key: 'strong_buy', name: 'Compra fuerte', color: colors.divPos },
  ]
  return {
    ...baseOption(colors),
    tooltip: axisTooltip(colors),
    grid: { left: 8, right: 8, top: 36, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: recs.map((r) => monthLabel(r.period)),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: { type: 'value', ...axisStyle(colors) },
    series: levels.map((l) => ({
      name: l.name,
      type: 'bar',
      stack: 'total',
      barMaxWidth: 36,
      data: recs.map((r) => r[l.key]),
      itemStyle: { color: l.color, borderColor: colors.surface, borderWidth: 1 },
    })),
  }
}

export function quarterLabel(s: Analysts['surprises'][number]): string {
  return s.fiscal_quarter && s.fiscal_year
    ? `T${String(s.fiscal_quarter)} ${String(s.fiscal_year)}`
    : s.period_end
}

/** EPS real contra estimado por trimestre; la etiqueta dice la sorpresa con signo y flecha. */
export function surprisesOption(
  colors: ChartColors,
  surprises: Analysts['surprises'],
): ChartOption {
  const usd = (v: number) => formatValue(v, 'per_share')
  return {
    ...baseOption(colors),
    tooltip: {
      ...axisTooltip(colors),
      valueFormatter: (v: unknown) => (typeof v === 'number' ? usd(v) : '—'),
    },
    grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: surprises.map(quarterLabel),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      scale: true,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: usd },
    },
    series: [
      {
        name: 'Estimado',
        type: 'scatter',
        symbol: 'emptyCircle',
        symbolSize: 12,
        data: surprises.map((s) => s.eps_estimate),
        itemStyle: { color: colors.muted, borderWidth: 2 },
      },
      {
        name: 'Real',
        type: 'scatter',
        symbolSize: 12,
        data: surprises.map((s) => ({
          value: s.eps_actual,
          label: {
            show: s.surprise_pct != null,
            position: 'top',
            color: colors.ink2,
            fontSize: 11,
            formatter: () => (s.surprise_pct == null ? '' : formatChange(s.surprise_pct)),
          },
        })),
        itemStyle: { color: colors.series[0], borderColor: colors.surface, borderWidth: 2 },
      },
    ],
  }
}

/** Compras (arriba) y ventas (abajo) en mercado por mes, en dólares. */
export function insiderMonthsOption(
  colors: ChartColors,
  months: Ownership['insider_months'],
): ChartOption {
  const money = (v: number) => `$${abbreviate(Math.abs(v))}`
  return {
    ...baseOption(colors),
    tooltip: {
      ...axisTooltip(colors),
      valueFormatter: (v: unknown) => (typeof v === 'number' ? money(v) : '—'),
    },
    grid: { left: 8, right: 8, top: 36, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: months.map((m) => monthLabel(m.month)),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: money },
    },
    series: [
      {
        name: 'Compras',
        type: 'bar',
        stack: 'neto',
        data: months.map((m) => m.bought),
        itemStyle: { color: colors.up },
        barMaxWidth: 18,
      },
      {
        name: 'Ventas',
        type: 'bar',
        stack: 'neto',
        data: months.map((m) => -m.sold),
        itemStyle: { color: colors.down },
        barMaxWidth: 18,
      },
    ],
  }
}

/** Acciones en corto en cada fecha de liquidación (la historia se acumula). */
export function shortInterestOption(
  colors: ChartColors,
  shorts: Ownership['short_interest'],
): ChartOption {
  return {
    ...baseOption(colors),
    legend: { show: false },
    tooltip: {
      ...axisTooltip(colors),
      valueFormatter: (v: unknown) => (typeof v === 'number' ? formatValue(v, 'shares') : '—'),
    },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: shorts.map((s) => s.settlement_date),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      scale: true,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: (v: number) => abbreviate(v) },
    },
    series: [
      {
        name: 'Acciones en corto',
        type: 'line',
        data: shorts.map((s) => s.short_shares),
        symbolSize: 8,
        lineStyle: { width: 2, color: colors.series[0] },
        itemStyle: { color: colors.series[0] },
      },
    ],
  }
}

/** DPS por año; el año en curso va más claro porque aún pueden faltar pagos. */
export function dividendsOption(
  colors: ChartColors,
  years: CompanyEvents['dividends_by_year'],
): ChartOption {
  const usd = (v: number) => formatValue(v, 'per_share')
  return {
    ...baseOption(colors),
    legend: { show: false },
    tooltip: {
      ...axisTooltip(colors),
      valueFormatter: (v: unknown) => (typeof v === 'number' ? usd(v) : '—'),
    },
    grid: { left: 8, right: 8, top: 24, bottom: 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: years.map((y) => (y.partial ? `${String(y.year)} (en curso)` : String(y.year))),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: usd },
    },
    series: [
      {
        name: 'Dividendo por acción',
        type: 'bar',
        barMaxWidth: 36,
        data: years.map((y) => ({
          value: y.dps,
          itemStyle: {
            color: y.partial ? mix(colors.series[0], colors.surface, 0.55) : colors.series[0],
            borderRadius: [4, 4, 0, 0],
          },
          label: {
            show: y.growth != null,
            position: 'top',
            color: colors.ink2,
            fontSize: 11,
            formatter: () => (y.growth == null ? '' : formatChange(y.growth)),
          },
        })),
      },
    ],
  }
}
