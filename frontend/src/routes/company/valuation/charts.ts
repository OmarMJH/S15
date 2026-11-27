import type { DcfOut, Valuation, ValuationRange } from '../../../api/client'
import { axisStyle, baseOption, type ChartOption } from '../../../components/charts/options'
import { divergingColor, readableOn } from '../../../lib/color'
import { formatValue } from '../../../lib/format'
import type { ChartColors } from '../../../lib/theme-context'

const usd = (v: number) => formatValue(v, 'per_share')
const pct = (v: number) => formatValue(v, 'percent')

/** FCF por año fiscal y su proyección (mismo color, la proyección más clara y punteada). */
export function fcfOption(colors: ChartColors, valuation: Valuation, dcf: DcfOut): ChartOption {
  const history = valuation.fcf_history
  const lastYear = history.at(-1)?.fiscal_year ?? new Date().getFullYear()
  const years = [
    ...history.map((h) => `FY${String(h.fiscal_year)}`),
    ...dcf.projection.map((p) => `FY${String(lastYear + p.year)}e`),
  ]
  const blank = (n: number) => Array<null>(n).fill(null)
  const money = (v: number) => formatValue(v, 'currency')
  return {
    ...baseOption(colors),
    grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      trigger: 'axis',
      valueFormatter: (v: number | null) => (v == null ? '—' : money(v)),
    },
    xAxis: { type: 'category', data: years, ...axisStyle(colors), splitLine: { show: false } },
    yAxis: {
      type: 'value',
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: money },
    },
    series: [
      {
        name: 'Histórico',
        type: 'bar',
        stack: 'fcf',
        data: [...history.map((h) => h.value), ...blank(dcf.projection.length)],
        barMaxWidth: 28,
        itemStyle: { color: colors.series[0], borderRadius: [4, 4, 0, 0] },
      },
      {
        name: 'Proyectado',
        type: 'bar',
        stack: 'fcf',
        data: [...blank(history.length), ...dcf.projection.map((p) => p.fcf)],
        barMaxWidth: 28,
        itemStyle: {
          color: `${colors.series[0]}55`,
          borderColor: colors.series[0],
          borderType: 'dashed',
          borderWidth: 1,
          borderRadius: [4, 4, 0, 0],
        },
      },
    ],
  }
}

/** Valor por acción para cada WACC × g, coloreado contra el precio actual. */
export function sensitivityOption(colors: ChartColors, dcf: DcfOut): ChartOption {
  const { waccs, growths, values } = dcf.sensitivity
  const center = Math.floor(waccs.length / 2)
  const data = values.flatMap((row, y) =>
    row.map((v, x) => {
      const color =
        v == null
          ? colors.grid
          : divergingColor(v / dcf.price - 1, 0.5, colors.divNeg, colors.divMid, colors.divPos)
      return {
        value: [x, y, v],
        itemStyle: {
          color,
          borderColor: x === center && y === center ? colors.ink : colors.surface,
          borderWidth: x === center && y === center ? 2 : 2,
        },
        label: { color: readableOn(color, colors.ink, '#ffffff') },
      }
    }),
  )
  return {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 8, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      formatter: (p: { value: [number, number, number | null] }) => {
        const [x, y, v] = p.value
        const value = v == null ? 'N/A (WACC ≤ g)' : usd(v)
        return `WACC ${pct(waccs[y])} · g ${pct(growths[x])}<br/>${value}`
      },
    },
    xAxis: {
      type: 'category',
      name: 'g',
      data: growths.map(pct),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'category',
      name: 'WACC',
      data: waccs.map(pct),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    series: [
      {
        type: 'heatmap',
        data,
        label: {
          show: true,
          fontSize: 11,
          formatter: (p: { value: [number, number, number | null] }) =>
            p.value[2] == null ? 'N/A' : usd(p.value[2]),
        },
      },
    ],
  }
}

/** Football field: rango de valor de cada método y el precio actual. */
export function footballOption(
  colors: ChartColors,
  ranges: ValuationRange[],
  price: number,
): ChartOption {
  const ordered = [...ranges].reverse() // el primero queda arriba
  const minWidth = price * 0.006 // un valor puntual (Graham) se ve como una raya
  return {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 72, top: 16, bottom: 8, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: (items: { dataIndex: number }[]) => {
        const r = ordered[items[0]?.dataIndex ?? 0]
        return r.low === r.high
          ? `${r.label}: ${usd(r.low)}`
          : `${r.label}: ${usd(r.low)} – ${usd(r.high)}`
      },
    },
    xAxis: {
      type: 'value',
      min: (v: { min: number }) => Math.min(0, v.min),
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: usd },
    },
    yAxis: {
      type: 'category',
      data: ordered.map((r) => r.label),
      ...axisStyle(colors),
      splitLine: { show: false },
      axisLabel: { color: colors.ink2, fontSize: 12 },
    },
    series: [
      {
        type: 'bar',
        stack: 'rango',
        data: ordered.map((r) => r.low),
        itemStyle: { color: 'transparent' },
        emphasis: { disabled: true },
        silent: true,
      },
      {
        type: 'bar',
        stack: 'rango',
        barMaxWidth: 18,
        data: ordered.map((r) => Math.max(r.high - r.low, minWidth)),
        itemStyle: {
          color: (p: { dataIndex: number }) =>
            ordered[p.dataIndex].key === 'range_52w' ? colors.muted : colors.series[0],
          borderRadius: 4,
        },
        label: {
          show: true,
          position: 'right',
          color: colors.ink2,
          fontSize: 11,
          formatter: (p: { dataIndex: number }) => {
            const r = ordered[p.dataIndex]
            return r.low === r.high ? usd(r.low) : `${usd(r.low)} – ${usd(r.high)}`
          },
        },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: colors.ink, type: 'dashed', width: 1.5 },
          label: { formatter: `Precio ${usd(price)}`, color: colors.ink, position: 'end' },
          data: [{ xAxis: price }],
        },
      },
    ],
  }
}
