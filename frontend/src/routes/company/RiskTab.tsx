import { useMemo, useState } from 'react'

import type { Risk } from '../../api/client'
import { useRisk } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { axisStyle, baseOption, type ChartOption } from '../../components/charts/options'
import { GlossaryLink } from '../../components/glossary'
import { KpiCard } from '../../components/indicators'
import { Card, ErrorState, Loading, Notices, Segmented } from '../../components/ui'
import { Change, DateText, Sources } from '../../components/values'
import { formatDate, formatValue } from '../../lib/format'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import { useTicker } from '../useTicker'

const YEARS = [
  { value: '1', label: '1A' },
  { value: '3', label: '3A' },
  { value: '5', label: '5A' },
  { value: '10', label: '10A' },
] as const
const PERIOD_KEYS = ['1D', '1S', '1M', '3M', '6M', 'YTD', '1A', '3A', '5A', '10A']
const MONTHS = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
const pct = (v: number) => formatValue(v, 'percent')

function timeAxis(colors: ChartColors, dates: string[]) {
  return {
    type: 'category' as const,
    data: dates,
    ...axisStyle(colors),
    splitLine: { show: false },
    axisLabel: { color: colors.muted, fontSize: 11, formatter: (d: string) => d.slice(0, 7) },
  }
}

function lineChart(
  colors: ChartColors,
  dates: string[],
  series: { name: string; data: (number | null)[]; area?: boolean }[],
  format: (v: number) => string,
  legend = true,
): ChartOption {
  return {
    ...baseOption(colors),
    legend: { ...(baseOption(colors).legend as object), show: legend },
    grid: { left: 8, right: 16, top: legend ? 28 : 12, bottom: 8, containLabel: true },
    tooltip: { ...(baseOption(colors).tooltip as object), trigger: 'axis', valueFormatter: format },
    xAxis: timeAxis(colors, dates),
    yAxis: {
      type: 'value',
      scale: true,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: format },
    },
    series: series.map((s, i) => ({
      name: s.name,
      type: 'line',
      data: s.data,
      showSymbol: false,
      lineStyle: { width: 2, color: colors.series[i] },
      itemStyle: { color: colors.series[i] },
      areaStyle: s.area ? { color: `${colors.series[i]}33` } : undefined,
    })),
  }
}

function charts(colors: ChartColors, r: Risk) {
  const cumulative = lineChart(
    colors,
    r.cumulative.dates,
    [
      { name: r.ticker, data: r.cumulative.ticker },
      { name: r.benchmark, data: r.cumulative.benchmark },
    ],
    (v) => formatValue(v, 'ratio'),
  )
  const drawdown = lineChart(
    colors,
    r.drawdown.dates,
    [{ name: 'Drawdown', data: r.drawdown.values, area: true }],
    pct,
    false,
  )
  const histogram: ChartOption = {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 16, top: 12, bottom: 8, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      trigger: 'axis',
      formatter: (items: { dataIndex: number }[]) => {
        const bin = r.histogram.at(items[0]?.dataIndex ?? 0)
        return bin ? `${pct(bin.start)} a ${pct(bin.end)}: ${String(bin.count)} días` : ''
      },
    },
    xAxis: {
      type: 'category',
      data: r.histogram.map((b) => pct((b.start + b.end) / 2)),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: { type: 'value', ...axisStyle(colors) },
    series: [
      {
        type: 'bar',
        data: r.histogram.map((b) => b.count),
        barCategoryGap: '8%',
        itemStyle: {
          color: (p: { dataIndex: number }) => {
            const bin = r.histogram[p.dataIndex]
            return r.var_95 != null && bin.end <= r.var_95 ? colors.series[1] : colors.series[0]
          },
          borderRadius: [2, 2, 0, 0],
        },
        markLine:
          r.var_95 != null
            ? {
                silent: true,
                symbol: 'none',
                lineStyle: { color: colors.ink2, type: 'dashed' },
                label: { formatter: `VaR 95 % ${pct(r.var_95)}`, color: colors.ink2 },
                data: [
                  { xAxis: r.histogram.findIndex((b) => r.var_95 != null && b.end > r.var_95) },
                ],
              }
            : undefined,
      },
    ],
  }
  const vol = lineChart(
    colors,
    r.rolling.dates,
    [
      { name: 'Volatilidad 63 días', data: r.rolling.volatility_63 },
      { name: 'Volatilidad 252 días', data: r.rolling.volatility_252 },
    ],
    pct,
  )
  const beta = lineChart(
    colors,
    r.rolling.dates,
    [{ name: 'Beta 252 días', data: r.rolling.beta_252 }],
    (v) => formatValue(v, 'ratio'),
    false,
  )
  const sharpe = lineChart(
    colors,
    r.rolling.dates,
    [{ name: 'Sharpe 252 días', data: r.rolling.sharpe_252 }],
    (v) => formatValue(v, 'ratio'),
    false,
  )

  const cells = r.monthly.flatMap((row, y) =>
    row.months.map((v, m) => [m, y, v] as [number, number, number | null]),
  )
  const values = cells.map((c) => c[2]).filter((v): v is number => v !== null)
  const bound = Math.max(0.05, ...values.map((v) => Math.abs(v)))
  const heatmap: ChartOption = {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 8, top: 8, bottom: 48, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      formatter: (p: { value: [number, number, number | null] }) =>
        `${MONTHS[p.value[0]]} ${String(r.monthly[p.value[1]]?.year ?? '')}: ${p.value[2] == null ? '—' : pct(p.value[2])}`,
    },
    xAxis: { type: 'category', data: MONTHS, ...axisStyle(colors), splitLine: { show: false } },
    yAxis: {
      type: 'category',
      data: r.monthly.map((m) => String(m.year)),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    visualMap: {
      min: -bound,
      max: bound,
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 0,
      itemHeight: 120,
      textStyle: { color: colors.muted },
      formatter: (v: number) => pct(v),
      inRange: { color: [colors.divNeg, colors.divMid, colors.divPos] },
    },
    series: [
      {
        type: 'heatmap',
        data: cells.filter((c) => c[2] !== null),
        label: {
          show: true,
          fontSize: 10,
          color: colors.ink,
          formatter: (p: { value: [number, number, number] }) =>
            `${p.value[2] > 0 ? '+' : ''}${(p.value[2] * 100).toFixed(1)}`,
        },
        itemStyle: { borderColor: colors.surface, borderWidth: 2 },
      },
    ],
  }
  return { cumulative, drawdown, histogram, vol, beta, sharpe, heatmap }
}

export function RiskTab() {
  const ticker = useTicker()
  const colors = useChartColors()
  const [years, setYears] = useState<(typeof YEARS)[number]['value']>('5')
  const { data, error, isPending } = useRisk(ticker, Number(years))
  const options = useMemo(() => (data ? charts(colors, data) : null), [colors, data])

  if (isPending) return <Loading label="Calculando riesgo…" />
  if (error) return <ErrorState error={error} />
  const k = data.kpis
  const dd = data.max_drawdown

  return (
    <div className="space-y-4">
      <Notices items={[...data.warnings, data.risk_free_note]} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-ink-2">
          KPIs del último año (beta: 5 años semanal) contra {data.benchmark}, al{' '}
          <DateText iso={data.as_of} />.
        </p>
        <Segmented
          label="Ventana de las gráficas"
          value={years}
          options={[...YEARS]}
          onChange={setYears}
        />
      </div>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
        <KpiCard
          label="Volatilidad anualizada"
          metric={k.volatility}
          format="percent"
          glossary="volatility"
        />
        <KpiCard label="Beta" metric={k.beta} format="ratio" glossary="beta" />
        <KpiCard label="Sharpe" metric={k.sharpe} format="ratio" glossary="sharpe" />
        <KpiCard label="Sortino" metric={k.sortino} format="ratio" glossary="sortino" />
        <KpiCard label="Alfa de Jensen" metric={k.alpha} format="percent" glossary="alpha" />
        <KpiCard
          label={`Máx. drawdown (${String(data.window_years)}A)`}
          metric={dd ? { value: dd.value } : { value: null, na_reason: 'historia insuficiente' }}
          format="percent"
          glossary="max_drawdown"
          hint={
            dd && (
              <>
                {formatDate(dd.peak)} → {formatDate(dd.trough)} ·{' '}
                {dd.recovery ? `recuperado en ${String(dd.recovery_days)} días` : 'sin recuperar'}
              </>
            )
          }
        />
        <KpiCard label="VaR 95 % (1 día)" metric={k.var_95} format="percent" glossary="var_95" />
        <KpiCard label="CVaR 95 %" metric={k.cvar_95} format="percent" glossary="cvar_95" />
        <KpiCard
          label={`Correlación con ${data.benchmark}`}
          metric={k.correlation}
          format="ratio"
          glossary="correlation"
        />
        <KpiCard label="CAGR 5A" metric={k.cagr_5y} format="percent" glossary="cagr_5y" />
      </dl>

      <Card title={<Titled entry="rendimientos-periodo">Rendimientos por periodo</Titled>}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-ink-2">
                <th scope="col" className="py-1.5 text-left font-medium" />
                {PERIOD_KEYS.map((p) => (
                  <th key={p} scope="col" className="px-2 py-1.5 text-right font-medium">
                    {p}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(
                [
                  [`${data.ticker} (precio)`, data.period_returns.price],
                  [`${data.ticker} (total, con dividendos)`, data.period_returns.total],
                  [`${data.benchmark} (total)`, data.period_returns.benchmark],
                ] as const
              ).map(([label, row]) => (
                <tr key={label} className="border-b border-line/60 last:border-0">
                  <th scope="row" className="py-1.5 pr-3 text-left font-normal whitespace-nowrap">
                    {label}
                  </th>
                  {PERIOD_KEYS.map((p) => (
                    <td key={p} className="px-2 py-1.5 text-right whitespace-nowrap">
                      {row[p] == null ? (
                        <span className="text-ink-muted" title="N/A: historia insuficiente">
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
      </Card>

      {options && (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card
              title={
                <Titled entry="rendimiento-acumulado">
                  Rendimiento acumulado (base 100) vs {data.benchmark}
                </Titled>
              }
            >
              <EChart
                option={options.cumulative}
                height={260}
                label="Rendimiento acumulado en base 100"
              />
            </Card>
            <Card title={<Titled entry="max-drawdown">Drawdown (caída desde el máximo)</Titled>}>
              <EChart option={options.drawdown} height={260} label="Gráfica de drawdown" />
            </Card>
            <Card
              title={
                <Titled entry="distribucion-rendimientos">
                  Distribución de rendimientos diarios (1 año)
                </Titled>
              }
            >
              <EChart
                option={options.histogram}
                height={240}
                label="Histograma de rendimientos diarios con VaR"
              />
            </Card>
            <Card title={<Titled entry="metricas-moviles">Volatilidad móvil</Titled>}>
              <EChart
                option={options.vol}
                height={240}
                label="Volatilidad móvil de 63 y 252 días"
              />
            </Card>
            <Card
              title={
                <Titled entry="metricas-moviles">Beta móvil (252 días) vs {data.benchmark}</Titled>
              }
            >
              <EChart option={options.beta} height={200} label="Beta móvil" />
            </Card>
            <Card title={<Titled entry="metricas-moviles">Sharpe móvil (252 días)</Titled>}>
              <EChart option={options.sharpe} height={200} label="Sharpe móvil" />
            </Card>
          </div>
          <Card title={<Titled entry="rendimientos-mensuales">Rendimientos mensuales (%)</Titled>}>
            <EChart
              option={options.heatmap}
              height={Math.max(180, 28 * data.monthly.length + 80)}
              label="Mapa de calor de rendimientos mensuales"
            />
          </Card>
        </>
      )}
      <Sources sources={data.sources} />
    </div>
  )
}

function Titled({ entry, children }: { entry: string; children: React.ReactNode }) {
  return (
    <>
      {children}
      <GlossaryLink entry={entry} />
    </>
  )
}
