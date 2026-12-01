import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router'

import type { WatchlistItem } from '../../api/client'
import { divergingColor, readableOn } from '../../lib/color'
import { formatChange, formatValue } from '../../lib/format'
import { escapeHtml } from '../../lib/html'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import { EChart, type ChartClick } from '../charts/EChart'
import { baseOption, type ChartOption } from '../charts/options'
import { Segmented } from '../ui'

/** Periodo del color y su límite de la escala: más allá, el color se satura. */
const PERIODS = [
  { value: 'change_1d', label: '1D', bound: 0.03 },
  { value: 'return_1m', label: '1M', bound: 0.1 },
  { value: 'return_3m', label: '3M', bound: 0.2 },
  { value: 'return_ytd', label: 'YTD', bound: 0.3 },
  { value: 'return_1y', label: '1A', bound: 0.4 },
] as const
type Period = (typeof PERIODS)[number]['value']

interface Leaf {
  name: string
  value: number
  ticker: string
  company: string
  sector: string
  ret: number | null
  itemStyle: { color: string }
  label: { color: string }
}

function treemapOption(
  colors: ChartColors,
  items: WatchlistItem[],
  period: Period,
  bound: number,
): ChartOption {
  const bySector = new Map<string, Leaf[]>()
  for (const item of items) {
    const cap = item.values.market_cap
    if (cap == null || cap <= 0) continue
    const sector = item.sector ?? 'Sin sector'
    const ret = item.values[period] ?? null
    const color =
      ret == null
        ? colors.grid
        : divergingColor(ret, bound, colors.divNeg, colors.divMid, colors.divPos)
    const leaf: Leaf = {
      name: item.ticker,
      value: cap,
      ticker: item.ticker,
      company: item.name ?? '',
      sector,
      ret,
      itemStyle: { color },
      label: { color: readableOn(color, colors.ink, '#ffffff') },
    }
    bySector.set(sector, [...(bySector.get(sector) ?? []), leaf])
  }
  return {
    ...baseOption(colors),
    legend: { show: false },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      formatter: (p: { data?: Partial<Leaf> }) => {
        const d = p.data
        if (!d?.ticker) return ''
        const ret = d.ret == null ? 'N/A' : formatChange(d.ret)
        return `<b>${escapeHtml(d.ticker)}</b> · ${escapeHtml(d.company ?? '')}<br/>${escapeHtml(d.sector ?? '')}<br/>Market cap ${formatValue(d.value ?? null, 'currency')}<br/>Rendimiento ${ret}`
      },
    },
    series: [
      {
        type: 'treemap',
        roam: false,
        nodeClick: false,
        breadcrumb: { show: false },
        width: '100%',
        height: '100%',
        top: 0,
        left: 0,
        label: {
          show: true,
          // Solo las hojas (tickers) llevan esta etiqueta; los sectores van en `upperLabel`.
          formatter: (p: { name: string; data?: Partial<Leaf> }) =>
            p.data?.ticker
              ? `{t|${p.data.ticker}}\n${p.data.ret == null ? 'N/A' : formatChange(p.data.ret)}`
              : p.name,
          fontSize: 11,
          lineHeight: 15,
          overflow: 'truncate',
          rich: { t: { fontWeight: 600, fontSize: 13, lineHeight: 18 } },
        },
        upperLabel: { show: false },
        levels: [
          { itemStyle: { borderColor: colors.surface, borderWidth: 0, gapWidth: 3 } },
          {
            itemStyle: { borderColor: colors.surface, borderWidth: 3, gapWidth: 2 },
            upperLabel: {
              show: true,
              height: 20,
              color: colors.ink2,
              fontSize: 11,
              formatter: '{b}',
            },
          },
          { itemStyle: { borderColor: colors.surface, borderWidth: 0 } },
        ],
        data: [...bySector.entries()].map(([sector, children]) => ({
          name: sector,
          itemStyle: { color: colors.surface },
          children,
        })),
      },
    ],
  }
}

/** Mapa de la lista: sector → tickers, tamaño = market cap, color = rendimiento. */
export function WatchlistTreemap({ items }: { items: WatchlistItem[] }) {
  const colors = useChartColors()
  const navigate = useNavigate()
  const [period, setPeriod] = useState<Period>('return_1m')
  const bound = PERIODS.find((p) => p.value === period)?.bound ?? 0.1
  const option = useMemo(
    () => treemapOption(colors, items, period, bound),
    [colors, items, period, bound],
  )
  const missing = items.filter((i) => i.values.market_cap == null).length
  const label = PERIODS.find((p) => p.value === period)?.label ?? ''

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-ink-2">
          Tamaño: market cap. Color: rendimiento total {label}. Clic en un ticker para abrir su
          ficha.
        </p>
        <Segmented
          label="Periodo del color"
          value={period}
          options={PERIODS.map((p) => ({ value: p.value, label: p.label }))}
          onChange={setPeriod}
        />
      </div>
      <EChart
        option={option}
        height={460}
        label={`Mapa de la lista por sector, color según el rendimiento ${label}`}
        onClick={(p: ChartClick) => {
          const ticker = (p.data as Partial<Leaf> | undefined)?.ticker
          if (ticker) void navigate(`/empresa/${encodeURIComponent(ticker)}/resumen`)
        }}
      />
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
        <div className="flex items-center gap-2" aria-hidden>
          <span>{formatChange(-bound)}</span>
          <span
            className="h-2 w-40 rounded-full"
            style={{
              background: `linear-gradient(to right, ${colors.divNeg}, ${colors.divMid}, ${colors.divPos})`,
            }}
          />
          <span>{formatChange(bound)}</span>
        </div>
        {missing > 0 && (
          <span>
            {missing === 1 ? '1 ticker' : `${String(missing)} tickers`} sin market cap (ETFs o sin
            fundamentales) no aparecen en el mapa.
          </span>
        )}
      </div>
    </div>
  )
}
