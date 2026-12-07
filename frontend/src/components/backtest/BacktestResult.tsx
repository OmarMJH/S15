import { useMemo, useState, type ReactNode } from 'react'
import { Link } from 'react-router'

import type { Backtest, BacktestRebalance, BacktestTrade, FieldDef } from '../../api/client'
import { bestLine, newestFirst, RESULT_ROWS } from '../../lib/backtest'
import { cx } from '../../lib/cx'
import { formatDate, formatFull, formatValue } from '../../lib/format'
import { useChartColors } from '../../lib/theme-context'
import { EChart } from '../charts/EChart'
import { lineChart } from '../charts/lines'
import type { ChartOption } from '../charts/options'
import { GlossaryLink } from '../glossary'
import { Card, Notices, Segmented } from '../ui'
import { Change, DateText } from '../values'

type Scale = 'linear' | 'log'
const SCALES: { value: Scale; label: string }[] = [
  { value: 'linear', label: 'Lineal' },
  { value: 'log', label: 'Logarítmica' },
]
const PREVIEW = 12

/** "Ver todos (N)" / "Ver menos" para listas largas. */
function useExpandable<T>(rows: T[]): [T[], ReactNode] {
  const [all, setAll] = useState(false)
  if (rows.length <= PREVIEW) return [rows, null]
  const toggle = (
    <button
      type="button"
      className="mt-2 text-xs text-accent underline"
      onClick={() => {
        setAll(!all)
      }}
    >
      {all ? 'Ver menos' : `Ver todos (${String(rows.length)})`}
    </button>
  )
  return [all ? rows : rows.slice(0, PREVIEW), toggle]
}

function Titled({ children, metric }: { children: ReactNode; metric: string }) {
  return (
    <>
      {children}
      <GlossaryLink metric={metric} />
    </>
  )
}

export function BacktestResult({
  data,
  fields,
  sortField,
}: {
  data: Backtest
  fields: Map<string, FieldDef>
  /** Campo de orden de la petición: da el formato del valor de cada ticker elegido. */
  sortField: string | null
}) {
  const colors = useChartColors()
  const [scale, setScale] = useState<Scale>('linear')
  const best = bestLine(data.lines)
  const options = useMemo(() => {
    const currency = (v: number) => formatValue(v, 'currency')
    const lines = lineChart(
      colors,
      data.dates,
      data.lines.map((l) => ({ name: l.label, data: l.values })),
      currency,
    )
    // Tres nombres largos no caben en una línea a 390 px: la leyenda se desplaza.
    const equity: ChartOption = {
      ...lines,
      legend: { ...(lines.legend as object), type: 'scroll' },
    }
    return {
      equity:
        scale === 'log'
          ? { ...equity, yAxis: { ...(equity.yAxis as object), type: 'log', scale: false } }
          : equity,
      drawdown: lineChart(
        colors,
        data.dates,
        [{ name: 'Drawdown', data: data.drawdown, area: true }],
        (v) => formatValue(v, 'percent'),
        false,
      ),
    }
  }, [colors, data, scale])
  const strategy = data.lines[0]

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold text-ink">{data.title}</h2>
        <p className="text-sm text-ink-2">
          Del <DateText iso={data.start} /> al <DateText iso={data.end} /> ·{' '}
          {formatFull(data.capital)} iniciales · costo de{' '}
          {formatValue(data.cost_pct / 100, 'percent')} por operación
          {data.pit_computed > 0 &&
            ` · se calcularon ${String(data.pit_computed)} estados point-in-time nuevos`}
        </p>
      </div>
      <Notices items={data.warnings} />

      <Card title="Resultados">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Resultados del backtest comparados</caption>
            <thead>
              <tr className="border-b border-line text-xs text-ink-2">
                <td />
                {data.lines.map((l, i) => (
                  <th
                    key={l.key}
                    scope="col"
                    className="px-2 py-1.5 text-right align-bottom font-medium"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        aria-hidden
                        className="h-2 w-2 shrink-0 rounded-full"
                        style={{ background: colors.series[i] }}
                      />
                      {l.label}
                    </span>
                    {l.key === 'universe' && <GlossaryLink metric="backtest_universe" />}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {RESULT_ROWS.map((row) => (
                <tr key={row.key} className="border-b border-line/60 last:border-0">
                  <th scope="row" className="py-1.5 pr-3 text-left font-normal whitespace-nowrap">
                    {row.label}
                    <GlossaryLink metric={row.glossary} />
                  </th>
                  {data.lines.map((l) => (
                    <td
                      key={l.key}
                      className={cx(
                        'px-2 py-1.5 text-right whitespace-nowrap tabular-nums',
                        l.key === best && 'font-semibold',
                      )}
                      title={
                        row.key === 'final_value'
                          ? formatFull(l.final_value)
                          : row.key === 'max_drawdown' && l.max_drawdown_peak
                            ? `Del ${formatDate(l.max_drawdown_peak)} al ${formatDate(l.max_drawdown_trough)}`
                            : undefined
                      }
                    >
                      {formatValue(l[row.key], row.format)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {best && (
          <p className="mt-2 text-xs text-ink-muted">
            En negritas, el mejor CAGR. El pasado no garantiza el futuro.
          </p>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card
          title={<Titled metric="final_value">Crecimiento de {formatFull(data.capital)}</Titled>}
          actions={
            <Segmented label="Escala del eje" value={scale} options={SCALES} onChange={setScale} />
          }
        >
          <EChart
            option={options.equity}
            height={300}
            label={`Valor de ${data.lines.map((l) => l.label).join(', ')} en dólares`}
          />
        </Card>
        <Card title={<Titled metric="max_drawdown">Drawdown de la estrategia</Titled>}>
          <EChart
            option={options.drawdown}
            height={300}
            label={`Caída desde el máximo de ${strategy.label}`}
          />
        </Card>
      </div>

      <Card title="Operaciones">
        <Stats data={data} />
        <Trades trades={data.trades} />
      </Card>

      {data.kind === 'screen' && (
        <Card title={<Titled metric="point_in_time">Rebalanceos</Titled>}>
          <Rebalances
            rebalances={data.rebalances}
            field={sortField ? fields.get(sortField) : undefined}
          />
        </Card>
      )}
    </div>
  )
}

function Stat({
  label,
  metric,
  children,
}: {
  label: string
  metric?: string
  children: ReactNode
}) {
  return (
    <div>
      <dt className="text-xs text-ink-2">
        {label}
        {metric && <GlossaryLink metric={metric} />}
      </dt>
      <dd className="text-sm font-medium text-ink tabular-nums">{children}</dd>
    </div>
  )
}

function Stats({ data }: { data: Backtest }) {
  const s = data.stats
  const pct = (v: number | null) => formatValue(v, 'percent')
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Stat label="Operaciones (cerradas)">
        {s.trades} ({s.closed})
      </Stat>
      <Stat label="Aciertos" metric="win_rate">
        {pct(s.win_rate)}
      </Stat>
      <Stat label="Operación promedio" metric="average_trade">
        <Change value={s.average} />
      </Stat>
      <Stat label="Mejor / peor">
        {pct(s.best)} / {pct(s.worst)}
      </Stat>
      <Stat label="Exposición" metric="exposure">
        {pct(s.exposure)}
      </Stat>
      <Stat label="Invertido promedio" metric="average_invested">
        {pct(s.average_invested)}
      </Stat>
      <Stat label="Costos pagados" metric="backtest_cost">
        <span title={formatFull(s.costs)}>{formatValue(s.costs, 'currency')}</span>
      </Stat>
    </dl>
  )
}

function Trades({ trades }: { trades: BacktestTrade[] }) {
  const [shown, toggle] = useExpandable(newestFirst(trades))
  if (trades.length === 0)
    return <p className="mt-4 text-sm text-ink-2">La estrategia no hizo ninguna operación.</p>
  return (
    <div className="mt-4">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Operaciones, la más reciente primero</caption>
          <thead>
            <tr className="border-b border-line text-xs text-ink-2">
              {['Ticker', 'Entrada', 'Precio', 'Salida', 'Precio', 'Sesiones', 'Rendimiento'].map(
                (h, i) => (
                  <th
                    key={`${h}-${String(i)}`}
                    scope="col"
                    className={cx('px-2 py-1.5 font-medium', i === 0 ? 'text-left' : 'text-right')}
                  >
                    {h}
                  </th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {shown.map((t) => (
              <tr
                key={`${t.ticker}-${t.entry_date}`}
                className="border-b border-line/60 last:border-0"
              >
                <td className="px-2 py-1.5">
                  <Link to={`/empresa/${t.ticker}/resumen`} className="text-accent hover:underline">
                    {t.ticker}
                  </Link>
                </td>
                <td className="px-2 py-1.5 text-right whitespace-nowrap">
                  <DateText iso={t.entry_date} />
                </td>
                <td className="px-2 py-1.5 text-right tabular-nums">
                  {formatValue(t.entry_price, 'per_share')}
                </td>
                <td className="px-2 py-1.5 text-right whitespace-nowrap">
                  {t.exit_date ? <DateText iso={t.exit_date} /> : 'abierta'}
                </td>
                <td className="px-2 py-1.5 text-right tabular-nums">
                  {formatValue(t.exit_price, 'per_share')}
                </td>
                <td className="px-2 py-1.5 text-right tabular-nums">{t.sessions}</td>
                <td className="px-2 py-1.5 text-right whitespace-nowrap">
                  <Change value={t.return} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-ink-muted">
        Precios ajustados por dividendos y splits; las abiertas se valúan al último cierre.
      </p>
      {toggle}
    </div>
  )
}

function Rebalances({
  rebalances,
  field,
}: {
  rebalances: BacktestRebalance[]
  field: FieldDef | undefined
}) {
  const [shown, toggle] = useExpandable(newestFirst(rebalances))
  return (
    <div>
      <p className="mb-2 text-xs text-ink-2">
        En cada fecha, los que entran a la estrategia (se compran en la apertura siguiente)
        {field && <>, con su {field.label} de ese día</>}. Pasa el cursor sobre un ticker para ver
        de qué filing salieron sus fundamentales.
      </p>
      <ul className="divide-y divide-line/60" aria-label="Rebalanceos, el más reciente primero">
        {shown.map((r) => (
          <li key={r.signal} className="flex flex-col gap-1 py-2 sm:flex-row sm:gap-4">
            <div className="shrink-0 text-sm sm:w-44">
              <DateText iso={r.signal} />
              <p className="text-xs text-ink-muted">
                {r.passed} de {r.evaluated} pasan
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {r.picks.length === 0 ? (
                <span className="text-sm text-ink-2">En efectivo</span>
              ) : (
                r.picks.map((p) => (
                  <span
                    key={p.ticker}
                    title={
                      p.filed
                        ? `Fundamentales del filing presentado el ${formatDate(p.filed)}`
                        : undefined
                    }
                    className="rounded-full border border-line px-2 py-0.5 text-xs text-ink"
                  >
                    {p.ticker}
                    {p.value !== null && (
                      <span className="text-ink-2">
                        {' '}
                        · {formatValue(p.value, field?.format ?? 'ratio')}
                      </span>
                    )}
                  </span>
                ))
              )}
            </div>
          </li>
        ))}
      </ul>
      {toggle}
    </div>
  )
}
