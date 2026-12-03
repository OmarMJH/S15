import { useMemo, useState } from 'react'

import type { PortfolioAnalysis } from '../../api/client'
import { usePortfolioAnalysis } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { lineChart } from '../../components/charts/lines'
import { GlossaryLink } from '../../components/glossary'
import { AllocationBars } from '../../components/portfolio/Allocation'
import { CorrelationMatrix } from '../../components/portfolio/Correlations'
import { EmptyPortfolio } from '../../components/portfolio/parts'
import { Card, ErrorState, Loading, Notices, Segmented } from '../../components/ui'
import { Change, DateText, MetricOut } from '../../components/values'
import { formatValue, type Format } from '../../lib/format'
import { rangeStart, rebase, type HistoryRange } from '../../lib/portfolio'
import { useChartColors } from '../../lib/theme-context'

const RANGES: { value: HistoryRange; label: string }[] = [
  { value: '6M', label: '6M' },
  { value: '1A', label: '1A' },
  { value: '3A', label: '3A' },
  { value: '5A', label: '5A' },
  { value: 'TODO', label: 'Todo' },
]
const PERIODS = ['1D', '1S', '1M', '3M', '6M', 'YTD', '1A', '3A', '5A', '10A', 'START'] as const

const RISK_ROWS: { key: string; label: string; format: Format; glossary: string }[] = [
  { key: 'return', label: 'Rendimiento de la ventana', format: 'percent', glossary: 'twr' },
  { key: 'volatility', label: 'Volatilidad anualizada', format: 'percent', glossary: 'volatility' },
  { key: 'sharpe', label: 'Sharpe', format: 'ratio', glossary: 'sharpe' },
  { key: 'sortino', label: 'Sortino', format: 'ratio', glossary: 'sortino' },
  { key: 'beta', label: 'Beta', format: 'ratio', glossary: 'beta' },
  { key: 'alpha', label: 'Alfa de Jensen', format: 'percent', glossary: 'alpha' },
  { key: 'max_drawdown', label: 'Máx. drawdown', format: 'percent', glossary: 'max_drawdown' },
  { key: 'var_95', label: 'VaR 95 % (1 día)', format: 'percent', glossary: 'var_95' },
  { key: 'cvar_95', label: 'CVaR 95 %', format: 'percent', glossary: 'cvar_95' },
  { key: 'correlation', label: 'Correlación', format: 'ratio', glossary: 'correlation' },
]

function PeriodsTable({ data }: { data: PortfolioAnalysis }) {
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Rendimientos por periodo</caption>
        <thead>
          <tr className="border-b border-line text-xs text-ink-2">
            <td />
            {PERIODS.map((p) => (
              <th key={p} scope="col" className="px-2 py-1.5 text-right font-medium">
                {p === 'START' ? 'Inicio' : p}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {(
            [
              ['Tu portafolio (TWR)', data.periods.portfolio],
              [`${data.benchmark} (con dividendos)`, data.periods.benchmark],
            ] as const
          ).map(([label, row]) => (
            <tr key={label} className="border-b border-line/60 last:border-0">
              <th scope="row" className="py-1.5 pr-3 text-left font-normal whitespace-nowrap">
                {label}
              </th>
              {PERIODS.map((p) => (
                <td key={p} className="px-2 py-1.5 text-right whitespace-nowrap">
                  {row[p] == null ? (
                    <span className="text-ink-muted" title="N/A: el portafolio es más reciente">
                      N/A
                    </span>
                  ) : (
                    <Change value={row[p]} />
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function RiskTable({ data }: { data: PortfolioAnalysis }) {
  const { history, current, benchmark } = data.risk
  const columns = [
    { title: 'Tu historial', column: history },
    ...(current ? [{ title: 'Composición de hoy', column: current }] : []),
    { title: data.benchmark, column: benchmark },
  ]
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Riesgo del portafolio</caption>
        <thead>
          <tr className="border-b border-line text-xs text-ink-2">
            <td />
            {columns.map(({ title, column }) => (
              <th key={title} scope="col" className="px-2 py-1.5 text-right align-top font-medium">
                {title}
                <p className="font-normal text-ink-muted">
                  desde <DateText iso={column.since} />
                </p>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {RISK_ROWS.map((row) => (
            <tr key={row.key} className="border-b border-line/60 last:border-0">
              <th scope="row" className="py-1.5 pr-3 text-left font-normal">
                {row.label}
                <GlossaryLink metric={row.glossary} />
              </th>
              {columns.map(({ title, column }) => (
                <td key={title} className="px-2 py-1.5 text-right whitespace-nowrap">
                  <MetricOut metric={column.metrics[row.key]} format={row.format} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AnalysisTab() {
  const { data, error, isPending } = usePortfolioAnalysis()
  const colors = useChartColors()
  const [range, setRange] = useState<HistoryRange>('TODO')
  const options = useMemo(() => {
    if (!data) return null
    const s = data.series
    const start = rangeStart(s.dates, range)
    const dates = s.dates.slice(start)
    return {
      performance: lineChart(
        colors,
        dates,
        [
          { name: 'Tu portafolio', data: rebase(s.portfolio, start) },
          { name: data.benchmark, data: rebase(s.benchmark, start) },
        ],
        (v) => formatValue(v, 'ratio'),
      ),
      value: lineChart(
        colors,
        dates,
        [
          { name: 'Valor', data: s.value.slice(start) },
          { name: 'Aportado neto', data: s.contributed.slice(start) },
        ],
        (v) => formatValue(v, 'currency'),
      ),
    }
  }, [colors, data, range])

  if (isPending) return <Loading label="Analizando el portafolio…" />
  if (error) return <ErrorState error={error} />
  if (!data || !options) return <EmptyPortfolio />
  const short = data.risk.short_history

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Segmented
          label="Rango de las gráficas"
          value={range}
          options={RANGES}
          onChange={setRange}
        />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card
          title={
            <>
              Rendimiento (base 100) vs {data.benchmark}
              <GlossaryLink metric="twr" />
            </>
          }
        >
          <EChart
            option={options.performance}
            height={280}
            label={`Rendimiento del portafolio y ${data.benchmark} en base 100`}
          />
        </Card>
        <Card
          title={
            <>
              Valor y aportaciones
              <GlossaryLink metric="portfolio_value" />
            </>
          }
        >
          <EChart
            option={options.value}
            height={280}
            label="Valor del portafolio y aportado neto en dólares"
          />
        </Card>
      </div>
      <Card
        title={
          <>
            Rendimientos por periodo
            <GlossaryLink entry="rendimientos-periodo" />
          </>
        }
      >
        <PeriodsTable data={data} />
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card
          title={
            <>
              Asignación por sector
              <GlossaryLink metric="allocation" />
            </>
          }
        >
          <AllocationBars rows={data.sectors} label="Asignación por sector" />
        </Card>
        <Card
          title={
            <>
              Asignación por posición
              <GlossaryLink metric="weight" />
            </>
          }
        >
          <AllocationBars rows={data.positions} label="Asignación por posición" />
        </Card>
      </div>

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        <Card
          title={
            <>
              Riesgo del último año
              <GlossaryLink entry="riesgo-portafolio" />
            </>
          }
        >
          <RiskTable data={data} />
          <div className="mt-3 space-y-2 text-xs text-ink-2">
            <p>
              «Composición de hoy» aplica tus pesos actuales, con efectivo, al último año: mide el
              riesgo de lo que tienes ahora, no lo que ganaste.
            </p>
            {short.length > 0 && (
              <p>
                Con menos de un año de precios: {short.join(', ')}. Antes de su primer cierre, su
                peso se reparte entre las demás.
              </p>
            )}
            <Notices items={[data.risk.risk_free_note]} />
          </div>
        </Card>
        <Card
          title={
            <>
              Correlación entre posiciones
              <GlossaryLink metric="position_correlation" />
            </>
          }
        >
          {data.correlations ? (
            <>
              <CorrelationMatrix data={data.correlations} />
              <p className="mt-3 text-xs text-ink-2">
                Rendimientos diarios del último año. Cerca de 1, se mueven juntas y diversifican
                poco; cerca de 0, son independientes.
              </p>
            </>
          ) : (
            <p className="text-sm text-ink-2">Hacen falta al menos dos posiciones abiertas.</p>
          )}
        </Card>
      </div>
    </div>
  )
}
