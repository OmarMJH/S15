import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useId, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import type { Compare as CompareData, CompareRow } from '../api/client'
import { useCompare } from '../api/hooks'
import type { LineStyle } from '../components/compare/charts'
import {
  LoadProgress,
  PercentileLegend,
  PerformanceCard,
  ScatterCard,
} from '../components/compare/parts'
import { formatMetric, percentileStyle, percentileTitle } from '../lib/compare'
import { GlossaryLink } from '../components/glossary'
import { Button, Card, ErrorState } from '../components/ui'
import { useChartColors, type ChartColors } from '../lib/theme-context'
import { useTickerLoader } from '../lib/useTickerLoader'

const MAX = 5
const SYMBOL = /^[A-Za-z0-9][A-Za-z0-9.-]{0,9}$/

function parseTickers(raw: string | null): string[] {
  const out: string[] = []
  for (const part of (raw ?? '').split(',')) {
    const t = part.trim().toUpperCase().replace('.', '-')
    if (SYMBOL.test(t) && !out.includes(t)) out.push(t)
  }
  return out.slice(0, MAX)
}

export function Compare() {
  const [params, setParams] = useSearchParams()
  const tickers = useMemo(() => parseTickers(params.get('t')), [params])
  const setTickers = (next: string[]) => {
    setParams(next.length ? { t: next.join(',') } : {}, { replace: true })
  }
  const client = useQueryClient()
  const { data, error } = useCompare(tickers)
  const refresh = useCallback(() => {
    void client.invalidateQueries({ queryKey: ['compare'] })
  }, [client])
  const pending = data?.tickers.join() === tickers.join() ? data.pending : []
  const loader = useTickerLoader(pending, refresh)

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-semibold text-ink">Comparador</h1>
        <p className="text-sm text-ink-2">
          Hasta {MAX} tickers lado a lado con las mismas métricas de la ficha. Para comparar una
          empresa con su industria, usa la pestaña Pares de su ficha.
        </p>
      </header>
      <TickerPicker tickers={tickers} onChange={setTickers} />
      {error && <ErrorState error={error} />}
      <LoadProgress pending={pending} total={tickers.length} loader={loader} />
      {data && data.rows.length > 0 && <CompareTable data={data} />}
      {data && data.rows.length > 1 && (
        <ScatterCard rows={data.rows} metrics={data.metrics} highlight={null} />
      )}
      {tickers.length > 0 && <ComparePerformance tickers={tickers} />}
    </div>
  )
}

function ComparePerformance({ tickers }: { tickers: string[] }) {
  const styles = useCallback(
    (colors: ChartColors): Record<string, LineStyle> =>
      Object.fromEntries(
        tickers.map((t, i) => [t, { color: colors.series[i % colors.series.length], width: 2 }]),
      ),
    [tickers],
  )
  return <PerformanceCard tickers={tickers} styles={styles} />
}

function TickerPicker({
  tickers,
  onChange,
}: {
  tickers: string[]
  onChange: (tickers: string[]) => void
}) {
  const id = useId()
  const [text, setText] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const add = () => {
    const items = parseTickers(text)
    if (items.length === 0) {
      setProblem('Ticker inválido')
      return
    }
    const next = [...tickers, ...items.filter((t) => !tickers.includes(t))]
    if (next.length > MAX) setProblem(`Máximo ${String(MAX)} tickers`)
    else setProblem(null)
    onChange(next.slice(0, MAX))
    setText('')
  }
  return (
    <Card>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          add()
        }}
      >
        <label htmlFor={id} className="text-sm text-ink-2">
          Agregar ticker
        </label>
        <input
          id={id}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
          }}
          disabled={tickers.length >= MAX}
          placeholder="AAPL, MSFT"
          className="w-40 rounded-md border border-line bg-surface px-2 py-1 text-sm uppercase"
        />
        <Button type="submit" disabled={tickers.length >= MAX}>
          Agregar
        </Button>
        {problem && (
          <span role="alert" className="text-xs text-down">
            {problem}
          </span>
        )}
      </form>
      <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Tickers en la comparación">
        {tickers.map((t) => (
          <li
            key={t}
            className="inline-flex items-center gap-1 rounded-full border border-line bg-surface-2 px-2 py-0.5 text-sm"
          >
            <Link to={`/empresa/${encodeURIComponent(t)}/resumen`} className="hover:underline">
              {t}
            </Link>
            <button
              type="button"
              aria-label={`Quitar ${t}`}
              className="text-ink-muted hover:text-down"
              onClick={() => {
                onChange(tickers.filter((x) => x !== t))
              }}
            >
              ×
            </button>
          </li>
        ))}
        {tickers.length === 0 && (
          <li className="text-sm text-ink-2">Agrega al menos dos tickers para compararlos.</li>
        )}
      </ul>
    </Card>
  )
}

function CompareTable({ data }: { data: CompareData }) {
  const colors = useChartColors()
  const rows = data.rows
  const scored = data.groups.filter((g) => g.scored)
  const headerCell = (row: CompareRow) => (
    <th key={row.ticker} scope="col" className="px-2 py-1.5 text-right font-semibold text-ink">
      <Link to={`/empresa/${encodeURIComponent(row.ticker)}/resumen`} className="hover:underline">
        {row.ticker}
      </Link>
      <span className="ml-auto block max-w-[10rem] truncate text-xs font-normal text-ink-muted">
        {row.name ?? ''}
      </span>
    </th>
  )
  return (
    <Card title="Métricas lado a lado">
      <PercentileLegend />
      <div className="relative mt-2 overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Métricas de cada ticker en columnas</caption>
          <thead>
            <tr className="border-b border-line text-xs text-ink-2">
              <th
                scope="col"
                className="sticky left-0 bg-surface py-1.5 pr-2 text-left font-medium"
              >
                Métrica
              </th>
              {rows.map(headerCell)}
            </tr>
          </thead>
          <tbody>
            <tr className="bg-surface-2">
              <th
                scope="rowgroup"
                colSpan={rows.length + 1}
                className="py-1.5 text-left text-xs font-semibold uppercase tracking-wide text-ink-2"
              >
                Puntaje por categoría (0–100)
                <GlossaryLink metric="category_score" />
              </th>
            </tr>
            {scored.map((g) => (
              <tr key={g.key} className="border-b border-line/60">
                <th
                  scope="row"
                  className="sticky left-0 bg-surface py-1.5 pr-2 text-left font-normal"
                >
                  {g.label}
                </th>
                {rows.map((r) => {
                  const score = r.scores[g.key]
                  return (
                    <td
                      key={r.ticker}
                      className="px-2 py-1.5 text-right"
                      style={percentileStyle(score, colors)}
                      title={percentileTitle(score)}
                    >
                      {score != null ? score.toFixed(0) : '—'}
                    </td>
                  )
                })}
              </tr>
            ))}
            {data.groups.map((g) => (
              <GroupRows key={g.key} data={data} group={g.key} label={g.label} />
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function GroupRows({ data, group, label }: { data: CompareData; group: string; label: string }) {
  const colors = useChartColors()
  const metrics = data.metrics.filter((m) => m.group === group)
  return (
    <>
      <tr className="bg-surface-2">
        <th
          scope="rowgroup"
          colSpan={data.rows.length + 1}
          className="py-1.5 text-left text-xs font-semibold uppercase tracking-wide text-ink-2"
        >
          {label}
        </th>
      </tr>
      {metrics.map((m) => (
        <tr key={m.key} className="border-b border-line/60">
          <th scope="row" className="sticky left-0 bg-surface py-1.5 pr-2 text-left font-normal">
            {m.label}
            <GlossaryLink metric={m.key} />
          </th>
          {data.rows.map((r) => {
            const pct = r.percentiles[m.key]
            return (
              <td
                key={r.ticker}
                className="whitespace-nowrap px-2 py-1.5 text-right"
                style={percentileStyle(pct, colors)}
                title={r.values[m.key] == null ? r.na[m.key] : percentileTitle(pct)}
              >
                {formatMetric(r, m)}
                {pct === 100 && data.rows.length > 1 && (
                  <span className="sr-only"> (el mejor)</span>
                )}
              </td>
            )
          })}
        </tr>
      ))}
    </>
  )
}
