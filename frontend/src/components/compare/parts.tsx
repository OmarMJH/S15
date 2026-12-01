import { useId, useMemo, useState } from 'react'

import type { CompareGroup, CompareMetric, CompareRow, PerformanceRange } from '../../api/client'
import { usePerformance } from '../../api/hooks'
import { percentileStyle } from '../../lib/compare'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import type { TickerLoader } from '../../lib/useTickerLoader'
import { EChart } from '../charts/EChart'
import { GlossaryLink } from '../glossary'
import { Card, Segmented } from '../ui'
import { performanceOption, scatterOption, type LineStyle } from './charts'

export function PercentileLegend() {
  const colors = useChartColors()
  const swatch = (pct: number) => (
    <span
      aria-hidden
      className="inline-block h-3 w-5 rounded-sm align-middle"
      style={percentileStyle(pct, colors)}
    />
  )
  return (
    <p className="text-xs text-ink-2">
      Color según la posición en el grupo: {swatch(100)} el mejor · {swatch(50)} en medio ·{' '}
      {swatch(0)} el peor. Sin color: la métrica no se califica (tamaño, beta, dividend yield) o no
      hay dato.
      <GlossaryLink metric="peer_percentile" />
    </p>
  )
}

/** Avance de la descarga de los tickers pendientes. */
export function LoadProgress({
  pending,
  total,
  loader,
}: {
  pending: string[]
  total: number
  loader: TickerLoader
}) {
  const failed = Object.entries(loader.failed)
  const waiting = pending.filter((t) => !(t in loader.failed))
  if (waiting.length === 0 && failed.length === 0) return null
  const ready = total - waiting.length - failed.length
  return (
    <div className="rounded-lg border border-line bg-surface p-3 text-sm" aria-live="polite">
      {waiting.length > 0 && (
        <>
          <p className="text-ink">
            Descargando datos: {ready} de {total} listos
            {loader.active.length > 0 && (
              <span className="text-ink-2"> · ahora {loader.active.join(', ')}</span>
            )}
          </p>
          <div
            role="progressbar"
            aria-label="Avance de la descarga"
            aria-valuemin={0}
            aria-valuemax={total}
            aria-valuenow={ready}
            className="mt-2 h-1.5 overflow-hidden rounded bg-surface-2"
          >
            <div
              className="h-full bg-accent transition-[width]"
              style={{ width: `${String(total ? (100 * ready) / total : 0)}%` }}
            />
          </div>
          <p className="mt-1 text-xs text-ink-muted">
            La primera vez cada ticker descarga precios y filings de la SEC (unos segundos cada
            uno); después sale de la caché.
          </p>
        </>
      )}
      {failed.length > 0 && (
        <p className="mt-1 text-xs text-ink-2">
          Sin datos:{' '}
          {failed.map(([t, reason], i) => (
            <span key={t}>
              {i > 0 && ' · '}
              <strong>{t}</strong> ({reason})
            </span>
          ))}
        </p>
      )}
    </div>
  )
}

/** Puntaje 0–100 de la empresa en cada categoría calificada. */
export function CategoryBars({ row, groups }: { row: CompareRow; groups: CompareGroup[] }) {
  const colors = useChartColors()
  return (
    <dl className="space-y-2">
      {groups
        .filter((g) => g.scored)
        .map((g) => {
          const score = row.scores[g.key]
          return (
            <div
              key={g.key}
              className="grid grid-cols-[7.5rem_minmax(0,1fr)_3rem] items-center gap-2"
            >
              <dt className="text-sm text-ink-2">{g.label}</dt>
              <dd className="h-3 overflow-hidden rounded bg-surface-2">
                {score != null && (
                  <div
                    className="h-full rounded"
                    style={{
                      width: `${String(Math.max(score, 2))}%`,
                      backgroundColor: percentileStyle(score, colors)?.backgroundColor,
                    }}
                  />
                )}
              </dd>
              <dd className="text-right text-sm font-medium text-ink">
                {score != null ? score.toFixed(0) : '—'}
              </dd>
            </div>
          )
        })}
    </dl>
  )
}

const RANGES: { value: PerformanceRange; label: string }[] = [
  { value: '6M', label: '6M' },
  { value: '1A', label: '1A' },
  { value: '3A', label: '3A' },
  { value: '5A', label: '5A' },
]

/** Rendimiento total en base 100 con precios guardados. */
export function PerformanceCard({
  tickers,
  styles,
  note,
  ready = true,
}: {
  tickers: string[]
  styles: (colors: ChartColors) => Record<string, LineStyle>
  note?: string
  ready?: boolean
}) {
  const colors = useChartColors()
  const [range, setRange] = useState<PerformanceRange>('1A')
  const { data } = usePerformance(tickers, range, ready)
  const option = useMemo(
    () => (data?.series.length ? performanceOption(colors, data, styles(colors)) : null),
    [colors, data, styles],
  )
  return (
    <Card
      title={
        <>
          Rendimiento total en base 100
          <GlossaryLink metric="relative_performance" />
        </>
      }
      actions={<Segmented label="Periodo" value={range} options={RANGES} onChange={setRange} />}
    >
      {option ? (
        <EChart option={option} height={300} label="Rendimiento total de cada ticker en base 100" />
      ) : (
        <p className="py-8 text-sm text-ink-2">Sin precios todavía.</p>
      )}
      {note && <p className="mt-2 text-xs text-ink-muted">{note}</p>}
      {data && data.missing.length > 0 && (
        <p className="mt-1 text-xs text-ink-muted">Sin precios: {data.missing.join(', ')}</p>
      )}
    </Card>
  )
}

function MetricSelect({
  label,
  value,
  metrics,
  onChange,
}: {
  label: string
  value: string
  metrics: CompareMetric[]
  onChange: (key: string) => void
}) {
  const id = useId()
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-2">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value}
        onChange={(e) => {
          onChange(e.target.value)
        }}
        className="rounded-md border border-line bg-surface px-1.5 py-1 text-sm text-ink"
      >
        {metrics.map((m) => (
          <option key={m.key} value={m.key}>
            {m.label}
          </option>
        ))}
      </select>
    </span>
  )
}

/** Dispersión de valoración contra calidad o crecimiento (PLAN.md 1.10). */
export function ScatterCard({
  rows,
  metrics,
  highlight,
}: {
  rows: CompareRow[]
  metrics: CompareMetric[]
  highlight: string | null
}) {
  const colors = useChartColors()
  const [xKey, setX] = useState('revenue_growth')
  const [yKey, setY] = useState('ev_ebitda')
  const choices = metrics.filter((m) => m.key !== 'market_cap')
  const x = choices.find((m) => m.key === xKey) ?? choices[0]
  const y = choices.find((m) => m.key === yKey) ?? choices[1]
  const option = useMemo(
    () => scatterOption(colors, rows, highlight, x, y),
    [colors, rows, highlight, x, y],
  )
  const missing = rows.filter((r) => r.values[x.key] == null || r.values[y.key] == null)
  return (
    <Card
      title="Dispersión: valoración contra calidad o crecimiento"
      actions={
        <div className="flex flex-wrap gap-2">
          <MetricSelect label="Eje X" value={x.key} metrics={choices} onChange={setX} />
          <MetricSelect label="Eje Y" value={y.key} metrics={choices} onChange={setY} />
        </div>
      }
    >
      <EChart
        option={option}
        height={320}
        label={`Dispersión de ${x.label} contra ${y.label}; tamaño del punto según market cap`}
      />
      <p className="mt-2 text-xs text-ink-muted">
        Tamaño del punto: market cap.
        {highlight && ` ${highlight} en azul.`}
        {missing.length > 0 &&
          ` Sin dato en algún eje: ${missing.map((r) => r.ticker).join(', ')}.`}
      </p>
    </Card>
  )
}
