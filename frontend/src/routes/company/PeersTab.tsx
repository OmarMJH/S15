import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useId, useMemo, useState } from 'react'
import { Link } from 'react-router'

import type { CompareMetric, CompareRow, Peers } from '../../api/client'
import { usePeers, useResetPeers, useSetPeers } from '../../api/hooks'
import type { LineStyle } from '../../components/compare/charts'
import {
  CategoryBars,
  LoadProgress,
  PercentileLegend,
  PerformanceCard,
  ScatterCard,
} from '../../components/compare/parts'
import { formatMetric, percentileStyle, percentileTitle } from '../../lib/compare'
import { GlossaryLink } from '../../components/glossary'
import { Button, Card, ErrorState, Loading, Notices, Segmented } from '../../components/ui'
import { cx } from '../../lib/cx'
import { formatValue } from '../../lib/format'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import { useTickerLoader } from '../../lib/useTickerLoader'
import { useTicker } from '../useTicker'

const SYMBOL = /^[A-Za-z0-9][A-Za-z0-9.-]{0,9}$/

export function PeersTab() {
  const ticker = useTicker()
  const client = useQueryClient()
  const { data, error, isPending } = usePeers(ticker)
  const refresh = useCallback(() => {
    void client.invalidateQueries({ queryKey: ['peers', ticker] })
  }, [client, ticker])
  const loader = useTickerLoader(data?.pending ?? [], refresh)

  if (isPending) return <Loading label="Buscando pares…" />
  if (error) return <ErrorState error={error} />
  return <PeersView data={data} loader={loader} />
}

function PeersView({ data, loader }: { data: Peers; loader: ReturnType<typeof useTickerLoader> }) {
  const company = data.company
  const rows = useMemo(() => (company ? [company, ...data.rows] : data.rows), [company, data.rows])
  const [editing, setEditing] = useState(false)
  const compareLink = `/comparar?t=${[data.ticker, ...data.peers.slice(0, 4)].join(',')}`
  const styles = useCallback(
    (colors: ChartColors): Record<string, LineStyle> => {
      const out: Record<string, LineStyle> = {
        [data.ticker]: { color: colors.series[0], width: 2.5 },
      }
      if (data.sector_etf)
        out[data.sector_etf] = { color: colors.series[1], width: 2, dashed: true }
      for (const r of data.rows) out[r.ticker] = { color: colors.muted, width: 1, quiet: true }
      return out
    },
    [data.ticker, data.sector_etf, data.rows],
  )

  return (
    <div className="space-y-4">
      <Notices items={data.warnings} />
      <Card
        title={
          <>
            Pares de {data.ticker}
            <GlossaryLink metric="peers" />
          </>
        }
        actions={
          <div className="flex flex-wrap gap-2">
            {data.peers.length > 0 && (
              <Link
                to={compareLink}
                className="rounded-md border border-line px-3 py-1 text-xs hover:bg-surface-2"
              >
                Abrir en el comparador
              </Link>
            )}
            <Button
              onClick={() => {
                setEditing((v) => !v)
              }}
            >
              {editing ? 'Cerrar edición' : 'Editar pares'}
            </Button>
          </div>
        }
      >
        <p className="text-sm text-ink-2">
          {data.industry && (
            <>
              Industria: <strong className="text-ink">{data.industry}</strong>
            </>
          )}
          {data.sector && (
            <>
              {' · '}Sector: <strong className="text-ink">{data.sector}</strong>
              {data.sector_etf && ` (ETF ${data.sector_etf})`}
            </>
          )}
        </p>
        <p className="mt-1 text-xs text-ink-muted">
          {data.source === 'manual'
            ? 'Lista editada a mano: el job ya no la reemplaza.'
            : data.source === 'proveedor'
              ? 'Pares de Finnhub: empresas de la misma industria. Edítalos si alguno no aplica.'
              : 'Sin pares: agrégalos a mano.'}
        </p>
        {editing && (
          <PeerEditor
            ticker={data.ticker}
            peers={data.peers}
            manual={data.source === 'manual'}
            onDone={() => {
              setEditing(false)
            }}
          />
        )}
      </Card>

      <LoadProgress pending={data.pending} total={data.peers.length} loader={loader} />

      {company && rows.length > 1 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
          <Card
            title={
              <>
                Posición frente a sus pares
                <GlossaryLink metric="category_score" />
              </>
            }
          >
            <CategoryBars row={company} groups={data.groups} />
            <p className="mt-3 text-xs text-ink-muted">
              Promedio de los percentiles de {data.ticker} en cada categoría: 100 = mejor que todos
              sus pares, 0 = peor que todos.
            </p>
          </Card>
          <ScatterCard rows={rows} metrics={data.metrics} highlight={data.ticker} />
        </div>
      )}

      {rows.length > 0 && <PeerTable data={data} rows={rows} />}

      <PerformanceCard
        tickers={[
          data.ticker,
          ...(data.sector_etf ? [data.sector_etf] : []),
          ...data.rows.map((r) => r.ticker),
        ]}
        styles={styles}
        note={`${data.ticker} en azul; ${data.sector_etf ? `su ETF sectorial (${data.sector_etf}) punteado; ` : ''}cada par en gris (pasa el cursor para ver cuál).`}
      />
    </div>
  )
}

function PeerTable({ data, rows }: { data: Peers; rows: CompareRow[] }) {
  const colors = useChartColors()
  const [group, setGroup] = useState(data.groups[1]?.key ?? data.groups[0].key)
  const [sortKey, setSortKey] = useState<string | null>(null)
  const metrics = data.metrics.filter((m) => m.group === group)
  const company = rows[0]
  const peers = useMemo(() => {
    const list = rows.slice(1)
    if (!sortKey) return list
    return [...list].sort(
      (a, b) => (b.values[sortKey] ?? -Infinity) - (a.values[sortKey] ?? -Infinity),
    )
  }, [rows, sortKey])

  const cell = (row: CompareRow, metric: CompareMetric) => {
    const pct = row.percentiles[metric.key]
    return (
      <td
        key={metric.key}
        className="whitespace-nowrap px-2 py-1.5 text-right"
        style={percentileStyle(pct, colors)}
        title={row.values[metric.key] == null ? row.na[metric.key] : percentileTitle(pct)}
      >
        {formatMetric(row, metric)}
      </td>
    )
  }

  return (
    <Card
      title="Comparación con los pares"
      actions={
        <div className="min-w-0 max-w-full overflow-x-auto">
          <Segmented
            label="Categoría"
            value={group}
            options={data.groups.map((g) => ({ value: g.key, label: g.label }))}
            onChange={(v) => {
              setGroup(v)
              setSortKey(null)
            }}
          />
        </div>
      }
    >
      <PercentileLegend />
      <div className="relative mt-2 overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">
            Métricas de {data.ticker} y sus pares, con la mediana de los pares
          </caption>
          <thead>
            <tr className="border-b border-line text-xs text-ink-2">
              <th
                scope="col"
                className="sticky left-0 bg-surface py-1.5 pr-2 text-left font-medium"
              >
                Ticker
              </th>
              {metrics.map((m) => (
                <th key={m.key} scope="col" className="px-2 py-1.5 text-right font-medium">
                  <button
                    type="button"
                    className="hover:text-ink"
                    aria-label={`Ordenar los pares por ${m.label}`}
                    onClick={() => {
                      setSortKey(m.key)
                    }}
                  >
                    {m.label}
                    {sortKey === m.key && ' ↓'}
                  </button>
                  <GlossaryLink metric={m.key} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {[company, ...peers].map((row) => (
              <tr
                key={row.ticker}
                className={cx('border-b border-line/60', row === company && 'font-semibold')}
              >
                <th
                  scope="row"
                  className={cx(
                    'sticky left-0 py-1.5 pr-2 text-left',
                    row === company
                      ? 'border-l-2 border-accent bg-surface-2 pl-1.5'
                      : 'bg-surface font-normal',
                  )}
                >
                  <Link
                    to={`/empresa/${encodeURIComponent(row.ticker)}/pares`}
                    className="text-accent hover:underline"
                    title={row.name ?? undefined}
                  >
                    {row.ticker}
                  </Link>
                </th>
                {metrics.map((m) => cell(row, m))}
              </tr>
            ))}
            <tr className="bg-surface-2 italic">
              <th
                scope="row"
                className="sticky left-0 bg-surface-2 py-1.5 pr-2 text-left font-normal"
              >
                Mediana de los pares
              </th>
              {metrics.map((m) => (
                <td key={m.key} className="whitespace-nowrap px-2 py-1.5 text-right">
                  {formatValue(data.median[m.key], m.format)}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function PeerEditor({
  ticker,
  peers,
  manual,
  onDone,
}: {
  ticker: string
  peers: string[]
  manual: boolean
  onDone: () => void
}) {
  const inputId = useId()
  const [list, setList] = useState(peers)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const save = useSetPeers(ticker)
  const reset = useResetPeers(ticker)

  const add = () => {
    const symbol = text.trim().toUpperCase().replace('.', '-')
    if (!SYMBOL.test(symbol)) {
      setProblem('Ticker inválido')
      return
    }
    if (symbol === ticker || list.includes(symbol)) {
      setProblem(`${symbol} ya está`)
      return
    }
    if (list.length >= 12) {
      setProblem('Máximo 12 pares')
      return
    }
    setList([...list, symbol])
    setText('')
    setProblem(null)
  }

  return (
    <div className="mt-3 space-y-3 rounded-md bg-surface-2 p-3">
      <ul className="flex flex-wrap gap-1.5" aria-label="Pares de la lista">
        {list.map((p) => (
          <li
            key={p}
            className="inline-flex items-center gap-1 rounded-full border border-line bg-surface px-2 py-0.5 text-sm"
          >
            {p}
            <button
              type="button"
              aria-label={`Quitar ${p}`}
              className="text-ink-muted hover:text-down"
              onClick={() => {
                setList(list.filter((x) => x !== p))
              }}
            >
              ×
            </button>
          </li>
        ))}
        {list.length === 0 && <li className="text-sm text-ink-2">Sin pares</li>}
      </ul>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          add()
        }}
      >
        <label htmlFor={inputId} className="text-xs text-ink-2">
          Agregar ticker
        </label>
        <input
          id={inputId}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
          }}
          className="w-28 rounded-md border border-line bg-surface px-2 py-1 text-sm uppercase"
          placeholder="MSFT"
        />
        <Button type="submit">Agregar</Button>
        {problem && (
          <span role="alert" className="text-xs text-down">
            {problem}
          </span>
        )}
      </form>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="primary"
          disabled={save.isPending}
          onClick={() => {
            save.mutate(list, { onSuccess: onDone })
          }}
        >
          Guardar lista
        </Button>
        {manual && (
          <Button
            disabled={reset.isPending}
            onClick={() => {
              reset.mutate(undefined, { onSuccess: onDone })
            }}
          >
            Volver a los pares de Finnhub
          </Button>
        )}
      </div>
    </div>
  )
}
