import { useMemo, useState } from 'react'

import type { Financials, PeriodKind } from '../../api/client'
import { useFinancials } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { GlossaryLink } from '../../components/glossary'
import { axisStyle, baseOption, type ChartOption } from '../../components/charts/options'
import {
  Button,
  Card,
  ErrorState,
  Loading,
  Notices,
  Segmented,
  Unavailable,
} from '../../components/ui'
import { cx } from '../../lib/cx'
import { MetricValue, Sources } from '../../components/values'
import { cagr, commonSize, downloadText, toCsv, yoy, type Values } from '../../lib/financials'
import { abbreviate, formatFull, formatValue } from '../../lib/format'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import { useTicker } from '../useTicker'

type View = 'values' | 'yoy' | 'common'

const PERIODS: { value: PeriodKind; label: string }[] = [
  { value: 'annual', label: 'Anual' },
  { value: 'quarterly', label: 'Trimestral' },
  { value: 'ttm', label: 'TTM' },
]
const VIEWS: { value: View; label: string }[] = [
  { value: 'values', label: 'Valores' },
  { value: 'yoy', label: '% YoY' },
  { value: 'common', label: 'Common-size' },
]
const COMMON_BASE: Record<string, string> = {
  income: 'revenue',
  cashflow: 'revenue',
  balance: 'total_assets',
}

type Row = Financials['statements'][number]['rows'][number]

function find(data: Financials, concept: string): Values {
  for (const s of data.statements) {
    const row = s.rows.find((r) => r.concept === concept)
    if (row) return row.values
  }
  return data.periods.map(() => null)
}

function barOption(
  colors: ChartColors,
  labels: string[],
  values: Values,
  name: string,
  color: string,
): ChartOption {
  return {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 8, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      trigger: 'axis',
      valueFormatter: (v: number) => formatFull(v),
    },
    xAxis: { type: 'category', data: labels, ...axisStyle(colors), splitLine: { show: false } },
    yAxis: {
      type: 'value',
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: (v: number) => abbreviate(v, 0) },
    },
    series: [
      {
        name,
        type: 'bar',
        data: values,
        itemStyle: { color, borderRadius: [4, 4, 0, 0] },
        barMaxWidth: 28,
      },
    ],
  }
}

export function FinancialsTab() {
  const ticker = useTicker()
  const colors = useChartColors()
  const [period, setPeriod] = useState<PeriodKind>('annual')
  const [view, setView] = useState<View>('values')
  const { data, error, isPending } = useFinancials(ticker, period)

  const charts = useMemo(() => {
    if (!data?.available) return null
    const labels = data.periods.map((p) => p.label)
    const revenue = find(data, 'revenue')
    const margin = (concept: string) => commonSize(find(data, concept), revenue)
    const marginSeries = [
      { name: 'Margen bruto', data: margin('gross_profit') },
      { name: 'Margen operativo', data: margin('operating_income') },
      { name: 'Margen neto', data: margin('net_income') },
    ]
    const uses = [
      { name: 'Dividendos', concept: 'dividends_paid' },
      { name: 'Recompras', concept: 'buybacks' },
      { name: 'CapEx', concept: 'capex' },
      { name: 'Adquisiciones', concept: 'acquisitions' },
    ]
    const marginsOption: ChartOption = {
      ...baseOption(colors),
      tooltip: {
        ...(baseOption(colors).tooltip as object),
        trigger: 'axis',
        valueFormatter: (v: number) => formatValue(v, 'percent'),
      },
      xAxis: { type: 'category', data: labels, ...axisStyle(colors), splitLine: { show: false } },
      yAxis: {
        type: 'value',
        ...axisStyle(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (v: number) => `${String(Math.round(v * 100))} %`,
        },
      },
      series: marginSeries.map((s, i) => ({
        ...s,
        type: 'line',
        connectNulls: false,
        showSymbol: labels.length <= 12,
        symbolSize: 8,
        lineStyle: { width: 2, color: colors.series[i] },
        itemStyle: { color: colors.series[i] },
        endLabel: { show: true, formatter: '{a}', color: colors.ink2, fontSize: 11 },
      })),
      grid: { left: 8, right: 110, top: 28, bottom: 8, containLabel: true },
    }
    const usesOption: ChartOption = {
      ...baseOption(colors),
      tooltip: {
        ...(baseOption(colors).tooltip as object),
        trigger: 'axis',
        valueFormatter: (v: number) => formatFull(v),
      },
      xAxis: { type: 'category', data: labels, ...axisStyle(colors), splitLine: { show: false } },
      yAxis: {
        type: 'value',
        ...axisStyle(colors),
        axisLabel: {
          color: colors.muted,
          fontSize: 11,
          formatter: (v: number) => abbreviate(v, 0),
        },
      },
      series: uses.map((u, i) => ({
        name: u.name,
        type: 'bar',
        stack: 'usos',
        data: find(data, u.concept),
        barMaxWidth: 28,
        itemStyle: { color: colors.series[i], borderColor: colors.surface, borderWidth: 1 },
      })),
    }
    return {
      revenue: barOption(colors, labels, revenue, 'Ingresos', colors.series[0]),
      netIncome: barOption(
        colors,
        labels,
        find(data, 'net_income'),
        'Utilidad neta',
        colors.series[0],
      ),
      fcf: barOption(colors, labels, find(data, 'fcf'), 'FCF', colors.series[0]),
      margins: marginsOption,
      uses: usesOption,
    }
  }, [data, colors])

  if (isPending) return <Loading label="Cargando estados financieros…" />
  if (error) return <ErrorState error={error} />
  if (!data.available) return <Unavailable note={data.note} />

  const lag = period === 'annual' ? 1 : 4
  const labels = data.periods.map((p) => p.label)

  const exportCsv = () => {
    const rows = data.statements.flatMap((s) =>
      s.rows.map((r) => ({ label: `${s.label} · ${r.label}`, values: r.values })),
    )
    downloadText(`${ticker}_financieros_${period}.csv`, toCsv(labels, rows))
  }

  return (
    <div className="space-y-4">
      <Notices items={data.warnings} />
      <div className="flex flex-wrap items-center gap-2">
        <Segmented label="Periodo" value={period} options={PERIODS} onChange={setPeriod} />
        <Segmented label="Vista" value={view} options={VIEWS} onChange={setView} />
        <div className="ml-auto">
          <Button onClick={exportCsv}>Exportar CSV</Button>
        </div>
      </div>

      {charts && (
        <div className="grid gap-4 md:grid-cols-3">
          <Card title="Ingresos">
            <EChart option={charts.revenue} height={180} label="Ingresos por periodo" />
          </Card>
          <Card title="Utilidad neta">
            <EChart option={charts.netIncome} height={180} label="Utilidad neta por periodo" />
          </Card>
          <Card title="Flujo libre (FCF)">
            <EChart option={charts.fcf} height={180} label="Flujo libre por periodo" />
          </Card>
        </div>
      )}

      {data.statements.map((statement) => {
        const base = find(data, COMMON_BASE[statement.key])
        return (
          <Card key={statement.key} title={statement.label}>
            <StatementTable
              rows={statement.rows}
              labels={labels}
              view={view}
              lag={lag}
              base={base}
              showCagr={period === 'annual' && view === 'values'}
              baseLabel={statement.key === 'balance' ? 'activo total' : 'ingresos'}
            />
          </Card>
        )
      })}

      {charts && (
        <div className="grid gap-4 md:grid-cols-2">
          <Card title="Márgenes">
            <EChart
              option={charts.margins}
              height={240}
              label="Márgenes bruto, operativo y neto por periodo"
            />
          </Card>
          <Card title="Uso del flujo de efectivo">
            <EChart
              option={charts.uses}
              height={240}
              label="Dividendos, recompras, CapEx y adquisiciones por periodo"
            />
          </Card>
        </div>
      )}
      <p className="text-xs text-ink-muted">
        Cifras en USD de los 10-K/10-Q (SEC). En cursiva: valores derivados (Q4 = anual − 9 meses,
        trimestres desacumulados, EBITDA, FCF, deuda total). EPS y acciones ajustados por splits
        posteriores.
      </p>
      <Sources sources={data.sources} />
    </div>
  )
}

function StatementTable({
  rows,
  labels,
  view,
  lag,
  base,
  showCagr,
  baseLabel,
}: {
  rows: Row[]
  labels: string[]
  view: View
  lag: number
  base: Values
  showCagr: boolean
  baseLabel: string
}) {
  if (rows.length === 0) return <p className="text-sm text-ink-2">Sin partidas reportadas.</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-line text-xs text-ink-2">
            <th scope="col" className="sticky left-0 bg-surface py-1.5 pr-3 text-left font-medium">
              Partida
            </th>
            {labels.map((l) => (
              <th
                key={l}
                scope="col"
                className="px-2 py-1.5 text-right font-medium whitespace-nowrap"
              >
                {l}
              </th>
            ))}
            {showCagr && (
              <>
                <th scope="col" className="px-2 py-1.5 text-right font-medium">
                  CAGR 3A
                </th>
                <th scope="col" className="px-2 py-1.5 text-right font-medium">
                  CAGR 5A
                </th>
              </>
            )}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const shown: Values =
              view === 'yoy'
                ? yoy(row.values, lag)
                : view === 'common'
                  ? commonSize(row.values, base)
                  : row.values
            const format = view === 'values' ? row.format : 'percent'
            const commonNa = view === 'common' && row.format !== 'currency'
            return (
              <tr
                key={row.concept}
                className="border-b border-line/60 last:border-0 hover:bg-surface-2/50"
              >
                <th
                  scope="row"
                  className="sticky left-0 bg-surface py-1.5 pr-3 text-left font-normal whitespace-nowrap text-ink"
                >
                  {row.label}
                  <GlossaryLink metric={row.concept} />
                </th>
                {shown.map((v, i) => (
                  <td
                    key={labels[i]}
                    className={cx(
                      'px-2 py-1.5 text-right whitespace-nowrap',
                      row.derived[i] && view === 'values' && 'text-ink-2 italic',
                    )}
                    title={
                      row.derived[i] ? 'Derivado: calculado, no reportado directamente' : undefined
                    }
                  >
                    {commonNa ? (
                      <span className="text-ink-muted">—</span>
                    ) : (
                      <MetricValue
                        value={v}
                        format={format}
                        naReason={
                          view === 'yoy'
                            ? 'base ≤ 0 o sin periodo comparable'
                            : view === 'common'
                              ? `sin ${baseLabel}`
                              : 'no reportado'
                        }
                      />
                    )}
                  </td>
                ))}
                {showCagr && (
                  <>
                    <td className="px-2 py-1.5 text-right">
                      <MetricValue
                        value={cagr(row.values, 3)}
                        format="percent"
                        naReason="historia insuficiente o valores ≤ 0"
                      />
                    </td>
                    <td className="px-2 py-1.5 text-right">
                      <MetricValue
                        value={cagr(row.values, 5)}
                        format="percent"
                        naReason="historia insuficiente o valores ≤ 0"
                      />
                    </td>
                  </>
                )}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
