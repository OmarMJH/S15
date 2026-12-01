import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState } from 'react'
import { Link } from 'react-router'

import { sendJson, type MacroRange, type Market, type MacroSeriesView } from '../api/client'
import { useMarket } from '../api/hooks'
import { EChart } from '../components/charts/EChart'
import { LoadProgress } from '../components/compare/parts'
import { GlossaryLink } from '../components/glossary'
import { Sparkline } from '../components/indicators'
import { curveOption, macroFormat, macroOption } from '../components/market/charts'
import { Card, ErrorState, Loading, Segmented } from '../components/ui'
import { Change, DateText } from '../components/values'
import { divergingColor, readableOn } from '../lib/color'
import { cx } from '../lib/cx'
import { formatChange, formatDate, formatValue } from '../lib/format'
import { useChartColors } from '../lib/theme-context'
import { useSequentialLoader, useTickerLoader } from '../lib/useTickerLoader'

const PERIODS: { key: string; label: string; bound: number }[] = [
  { key: '1D', label: '1D', bound: 0.03 },
  { key: '1S', label: '1S', bound: 0.05 },
  { key: '1M', label: '1M', bound: 0.1 },
  { key: '3M', label: '3M', bound: 0.15 },
  { key: 'YTD', label: 'YTD', bound: 0.25 },
  { key: '1A', label: '1A', bound: 0.4 },
]
const GROUPS: Record<string, string> = {
  tasas: 'Tasas de interés',
  economia: 'Economía',
  riesgo: 'Riesgo y dólar',
}
const RANGES: { value: MacroRange; label: string }[] = [
  { value: '1A', label: '1A' },
  { value: '5A', label: '5A' },
  { value: '20A', label: '20A' },
]

async function loadSeries(id: string): Promise<string | null> {
  await sendJson('POST', `/market/series/${encodeURIComponent(id)}`)
  return null
}

/** Dashboard de mercado (PLAN.md 1.14 y 1.18): la página de inicio. */
export function Home() {
  const [range, setRange] = useState<MacroRange>('5A')
  const { data, error, isPending } = useMarket(range)
  const client = useQueryClient()
  const refresh = useCallback(() => {
    void client.invalidateQueries({ queryKey: ['market'] })
  }, [client])
  const symbols = useTickerLoader(data?.pending_symbols ?? [], refresh)
  const series = useSequentialLoader(data?.pending_series ?? [], refresh, loadSeries)

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">Mercado</h1>
          <p className="text-sm text-ink-2">
            {data?.as_of ? (
              <>
                Al cierre del <DateText iso={data.as_of} />. Rendimientos totales (con dividendos).
              </>
            ) : (
              'Índices, sectores, tasas y tu lista de interés.'
            )}
          </p>
        </div>
      </header>
      {error && <ErrorState error={error} />}
      {isPending && <Loading label="Cargando el mercado…" />}
      {data && (
        <>
          <LoadProgress
            pending={data.pending_symbols}
            total={data.pending_symbols.length + data.indices.length + data.sectors.length}
            loader={symbols}
          />
          <LoadProgress
            pending={data.pending_series}
            total={data.pending_series.length + data.macro.filter((m) => m.last).length}
            loader={series}
          />
          <Indices data={data} />
          <div className="grid gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
            <Sectors data={data} />
            <WatchlistSummary data={data} />
          </div>
          <Macro data={data} range={range} onRange={setRange} />
        </>
      )}
    </div>
  )
}

function Indices({ data }: { data: Market }) {
  if (!data.indices.length) return null
  return (
    <section aria-label="Índices" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {data.indices.map((q) => (
        <Link
          key={q.symbol}
          to={`/empresa/${q.symbol}/resumen`}
          className="rounded-lg border border-line bg-surface p-3 hover:border-accent"
        >
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-sm font-medium text-ink">{q.name}</span>
            <span className="text-xs text-ink-muted">{q.symbol}</span>
          </div>
          <div className="mt-1 flex items-end justify-between gap-2">
            <div>
              <p className="text-lg font-semibold text-ink">{formatValue(q.price, 'per_share')}</p>
              <p className="text-sm">
                <Change value={q.returns['1D']} />{' '}
                <span className="text-xs text-ink-muted">hoy</span>
              </p>
            </div>
            <Sparkline values={q.spark} label={`${q.name}: último año`} width={88} height={32} />
          </div>
          <p className="mt-1 text-xs text-ink-2">
            YTD {formatChange(q.returns.YTD)} · 1A {formatChange(q.returns['1A'])}
          </p>
        </Link>
      ))}
    </section>
  )
}

function Sectors({ data }: { data: Market }) {
  const colors = useChartColors()
  const [sortBy, setSortBy] = useState('1D')
  const rows = useMemo(
    () =>
      [...data.sectors].sort(
        (a, b) => (b.returns[sortBy] ?? -Infinity) - (a.returns[sortBy] ?? -Infinity),
      ),
    [data.sectors, sortBy],
  )
  if (!rows.length) return null
  return (
    <Card
      className="min-w-0"
      title={
        <>
          Sectores (ETFs SPDR)
          <GlossaryLink metric="sector" />
        </>
      }
    >
      <div className="relative overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Rendimiento total de cada sector por periodo</caption>
          <thead>
            <tr className="text-xs text-ink-2">
              <th scope="col" className="py-1.5 pr-2 text-left font-medium">
                Sector
              </th>
              {PERIODS.map((p) => (
                <th key={p.key} scope="col" className="px-1 py-1.5 text-right font-medium">
                  <button
                    type="button"
                    onClick={() => {
                      setSortBy(p.key)
                    }}
                    aria-label={`Ordenar por ${p.label}`}
                    className={cx('hover:text-ink', sortBy === p.key && 'text-ink')}
                  >
                    {p.label}
                    {sortBy === p.key && ' ↓'}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.symbol} className="border-t border-surface">
                <th scope="row" className="py-1 pr-2 text-left font-normal">
                  <Link to={`/empresa/${s.symbol}/resumen`} className="hover:underline">
                    {s.sector}
                  </Link>{' '}
                  <span className="text-xs text-ink-muted">{s.symbol}</span>
                </th>
                {PERIODS.map((p) => {
                  const v = s.returns[p.key]
                  const bg =
                    v == null
                      ? undefined
                      : divergingColor(v, p.bound, colors.divNeg, colors.divMid, colors.divPos)
                  return (
                    <td
                      key={p.key}
                      className="whitespace-nowrap px-1.5 py-1 text-right text-xs"
                      style={
                        bg
                          ? {
                              backgroundColor: bg,
                              color: readableOn(bg, colors.ink, colors.surface),
                            }
                          : undefined
                      }
                    >
                      {formatChange(v)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-ink-muted">
        Azul: subió; rojo: bajó; la intensidad satura en ±3 % (1D) a ±40 % (1A).
      </p>
    </Card>
  )
}

function MoverList({ title, rows }: { title: string; rows: Market['gainers'] }) {
  return (
    <div>
      <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-2">{title}</h3>
      {rows.length ? (
        <ul className="mt-1 space-y-1 text-sm">
          {rows.map((m) => (
            <li key={m.ticker} className="flex items-center justify-between gap-2">
              <Link to={`/empresa/${m.ticker}/resumen`} className="truncate hover:underline">
                <strong className="font-medium">{m.ticker}</strong>{' '}
                <span className="text-xs text-ink-muted">{m.name}</span>
              </Link>
              <Change value={m.change_1d} className="shrink-0" />
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-sm text-ink-muted">Ninguna</p>
      )}
    </div>
  )
}

function WatchlistSummary({ data }: { data: Market }) {
  const empty = !data.gainers.length && !data.losers.length && !data.events.length
  return (
    <Card
      className="min-w-0"
      title="Tu lista de interés"
      actions={
        <Link to="/lista" className="text-xs text-accent underline">
          Ver lista
        </Link>
      }
    >
      {empty ? (
        <p className="text-sm text-ink-2">
          Agrega tickers a tu{' '}
          <Link to="/lista" className="underline">
            lista
          </Link>{' '}
          para ver aquí las que más suben y bajan y sus próximos reportes y dividendos.
        </p>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <MoverList title="Suben hoy" rows={data.gainers} />
            <MoverList title="Bajan hoy" rows={data.losers} />
          </div>
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-2">
              Próximos eventos (60 días)
              <GlossaryLink metric="events" />
            </h3>
            {data.events.length ? (
              <ul className="mt-1 space-y-1.5 text-sm">
                {data.events.map((e) => (
                  <li key={`${e.ticker}-${e.date}-${e.type}`} className="flex gap-2">
                    <span className="w-16 shrink-0 text-ink-2">{formatDate(e.date)}</span>
                    <span className="min-w-0">
                      <Link
                        to={`/empresa/${e.ticker}/analistas`}
                        className="font-medium hover:underline"
                      >
                        {e.ticker}
                      </Link>{' '}
                      {e.label}
                      {e.detail && <span className="block text-xs text-ink-muted">{e.detail}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-sm text-ink-muted">Sin eventos anunciados.</p>
            )}
          </div>
        </div>
      )}
    </Card>
  )
}

function delta(series: MacroSeriesView, other: MacroSeriesView['previous']): string | null {
  if (!series.last || !other) return null
  const diff = series.last.value - other.value
  const arrow = diff > 0 ? '▲' : diff < 0 ? '▼' : '■'
  if (series.unit === 'percent') {
    return `${arrow} ${diff >= 0 ? '+' : ''}${diff.toFixed(2)} pp`
  }
  return `${arrow} ${formatChange(series.last.value / other.value - 1).replace(/^[▲▼■]\s*/, '')}`
}

function Macro({
  data,
  range,
  onRange,
}: {
  data: Market
  range: MacroRange
  onRange: (range: MacroRange) => void
}) {
  const colors = useChartColors()
  const [selected, setSelected] = useState('T10Y2Y')
  const current = data.macro.find((m) => m.series_id === selected) ?? data.macro[0]
  const detail = useMemo(() => macroOption(colors, current), [colors, current])
  const curve = useMemo(() => curveOption(colors, data.yield_curve), [colors, data.yield_curve])
  const groups = Object.keys(GROUPS)
  return (
    <section aria-label="Macro" className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-3">
        {groups.map((g) => (
          <Card key={g} title={GROUPS[g]} className="min-w-0">
            <ul className="space-y-1">
              {data.macro
                .filter((m) => m.group === g)
                .map((m) => (
                  <li key={m.series_id}>
                    <button
                      type="button"
                      aria-pressed={m.series_id === current.series_id}
                      onClick={() => {
                        setSelected(m.series_id)
                      }}
                      className={cx(
                        'flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left hover:bg-surface-2',
                        m.series_id === current.series_id && 'bg-surface-2 ring-1 ring-accent',
                      )}
                    >
                      <span className="min-w-0">
                        <span className="block truncate text-sm text-ink">{m.label}</span>
                        <span className="block text-xs text-ink-muted">
                          {m.last ? formatDate(m.last.date) : 'sin datos'}
                          {delta(m, m.previous) && ` · ${delta(m, m.previous) ?? ''}`}
                        </span>
                      </span>
                      <span className="flex shrink-0 items-center gap-2">
                        <Sparkline
                          values={m.history.slice(-60).map((p) => p.value)}
                          label={`${m.label}: tendencia`}
                          width={56}
                          height={22}
                        />
                        <span className="w-20 text-right text-sm font-semibold text-ink">
                          {macroFormat(m.unit, m.last?.value)}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
            </ul>
          </Card>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <Card
          className="min-w-0"
          title={
            <>
              {current.label}
              <GlossaryLink metric={current.series_id} />
            </>
          }
          actions={<Segmented label="Periodo" value={range} options={RANGES} onChange={onRange} />}
        >
          {current.history.length ? (
            <EChart option={detail} height={260} label={`Historia de ${current.label}`} />
          ) : (
            <p className="py-8 text-sm text-ink-2">Sin datos todavía.</p>
          )}
          <p className="mt-2 text-xs text-ink-muted">
            {current.note && `${current.note} `}
            {current.year_ago && current.last && (
              <>
                Hace un año: {macroFormat(current.unit, current.year_ago.value)} (
                {delta(current, current.year_ago)}).{' '}
              </>
            )}
            Fuente: FRED ({current.series_id}).
          </p>
        </Card>
        <Card
          className="min-w-0"
          title={
            <>
              Curva de rendimientos del Treasury
              <GlossaryLink metric="yield_curve" />
            </>
          }
        >
          {data.yield_curve.today.some((p) => p.value != null) ? (
            <EChart option={curve} height={260} label="Curva de rendimientos hoy y hace un año" />
          ) : (
            <p className="py-8 text-sm text-ink-2">Sin datos todavía.</p>
          )}
          <p className="mt-2 text-xs text-ink-muted">
            Rendimiento por vencimiento. Si los plazos cortos pagan más que los largos, la curva
            está invertida.
          </p>
        </Card>
      </div>
    </section>
  )
}

export function NotFound() {
  return (
    <div className="py-12 text-center">
      <h1 className="text-xl font-semibold">Página no encontrada</h1>
      <Link to="/" className="mt-2 inline-block text-accent underline">
        Volver al inicio
      </Link>
    </div>
  )
}
