import { useMemo, useState } from 'react'

import type { RatioMetric } from '../../api/client'
import { useRatios } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { axisStyle, baseOption, type ChartOption } from '../../components/charts/options'
import { GlossaryLink } from '../../components/glossary'
import { Sparkline } from '../../components/indicators'
import { Card, ErrorState, Loading, Notices, Unavailable } from '../../components/ui'
import { cx } from '../../lib/cx'
import { DateText, MetricValue, Sources } from '../../components/values'
import { meanStd } from '../../lib/financials'
import { formatDate, formatValue } from '../../lib/format'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import { useTicker } from '../useTicker'
import { ScoresSection } from './ScoresSection'

function historyOption(colors: ChartColors, metric: RatioMetric): ChartOption {
  const values = metric.history.map((h) => h.value)
  const stats = meanStd(values)
  const fmt = (v: number) => formatValue(v, metric.format)
  return {
    ...baseOption(colors),
    legend: { show: false },
    tooltip: { ...(baseOption(colors).tooltip as object), trigger: 'axis', valueFormatter: fmt },
    xAxis: {
      type: 'category',
      data: metric.history.map((h) => formatDate(h.period_end)),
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
        name: metric.label,
        type: 'line',
        data: values,
        showSymbol: values.length <= 16,
        symbolSize: 8,
        lineStyle: { width: 2, color: colors.series[0] },
        itemStyle: { color: colors.series[0] },
        markLine: stats
          ? {
              silent: true,
              symbol: 'none',
              lineStyle: { color: colors.muted, type: 'dashed', width: 1 },
              label: {
                color: colors.ink2,
                formatter: `Media ${fmt(stats.mean)}`,
                position: 'insideEndTop',
              },
              data: [{ yAxis: stats.mean }],
            }
          : undefined,
        markArea: stats
          ? {
              silent: true,
              itemStyle: { color: `${colors.series[0]}14` },
              data: [[{ yAxis: stats.mean - stats.std }, { yAxis: stats.mean + stats.std }]],
            }
          : undefined,
      },
    ],
  }
}

export function RatiosTab() {
  const ticker = useTicker()
  const colors = useChartColors()
  const { data, error, isPending } = useRatios(ticker)
  const [selected, setSelected] = useState<string | null>(null)

  const metric = useMemo(
    () => data?.groups.flatMap((g) => g.metrics).find((m) => m.key === selected) ?? null,
    [data, selected],
  )
  const option = useMemo(() => (metric ? historyOption(colors, metric) : null), [metric, colors])

  if (isPending) return <Loading label="Cargando ratios…" />
  if (error) return <ErrorState error={error} />
  if (!data.available) return <Unavailable note={data.note} />

  return (
    <div className="space-y-4">
      <Notices items={data.warnings} />
      <p className="text-xs text-ink-2">
        Valores actuales con el TTM al <DateText iso={data.period_end} /> y el precio del{' '}
        <DateText iso={data.price_date} />. Historia: 10 años (anual; los múltiplos, trimestral).
        Percentil contra su propia historia; la mediana del sector llega en la fase 2.
        {data.financial_company &&
          ' Empresa financiera: los ratios que no aplican se muestran como N/A.'}
      </p>
      <ScoresSection ticker={ticker} />
      {metric && option && (
        <Card
          title={`${metric.label}: historia con media y banda ±1σ`}
          actions={
            <button
              type="button"
              className="text-xs text-accent underline"
              onClick={() => {
                setSelected(null)
              }}
            >
              Cerrar
            </button>
          }
        >
          <EChart option={option} height={260} label={`Historia de ${metric.label}`} />
        </Card>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        {data.groups.map((group) => (
          <Card key={group.key} title={group.label}>
            <table className="w-full text-sm">
              <caption className="sr-only">{group.label}</caption>
              <thead>
                <tr className="border-b border-line text-left text-xs text-ink-2">
                  <th scope="col" className="py-1.5 font-medium">
                    Métrica
                  </th>
                  <th scope="col" className="py-1.5 text-right font-medium">
                    Actual
                  </th>
                  <th scope="col" className="py-1.5 pl-3 font-medium">
                    10 años
                  </th>
                  <th scope="col" className="py-1.5 text-right font-medium">
                    Percentil
                  </th>
                </tr>
              </thead>
              <tbody>
                {group.metrics.map((m) => (
                  <tr
                    key={m.key}
                    className={cx(
                      'border-b border-line/60 last:border-0',
                      m.history.length > 1 && 'cursor-pointer hover:bg-surface-2/60',
                      selected === m.key && 'bg-surface-2',
                    )}
                    onClick={() => {
                      if (m.history.length > 1) setSelected(m.key)
                    }}
                  >
                    <th scope="row" className="py-1.5 text-left font-normal">
                      {m.history.length > 1 ? (
                        <button
                          type="button"
                          className="text-left hover:underline"
                          onClick={() => {
                            setSelected(m.key)
                          }}
                        >
                          {m.label}
                        </button>
                      ) : (
                        m.label
                      )}
                      <GlossaryLink metric={m.key} />
                    </th>
                    <td className="py-1.5 text-right font-medium">
                      <MetricValue value={m.value} naReason={m.na_reason} format={m.format} />
                    </td>
                    <td className="py-1.5 pl-3">
                      <Sparkline
                        values={m.history.map((h) => h.value)}
                        label={`Tendencia de ${m.label}`}
                      />
                    </td>
                    <td className="py-1.5 text-right text-ink-2">
                      {m.percentile == null ? '—' : String(Math.round(m.percentile))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        ))}
      </div>
      <Sources sources={data.sources} />
    </div>
  )
}
