import type { ReactNode } from 'react'

import type { Metric, SignalSummary } from '../api/client'
import { formatValue, type Format } from '../lib/format'
import { cx } from '../lib/cx'
import { GlossaryLink } from './glossary'
import { MetricOut } from './values'

/** Tarjeta KPI: etiqueta, valor y contexto (PLAN.md 1.17). `glossary`: clave de su entrada. */
export function KpiCard({
  label,
  metric,
  format,
  hint,
  glossary,
}: {
  label: string
  metric: Metric | undefined
  format: Format
  hint?: ReactNode
  glossary?: string
}) {
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2">
      <dt className="text-xs text-ink-2">
        {label}
        {glossary && <GlossaryLink metric={glossary} />}
      </dt>
      <dd className="mt-0.5 text-lg font-semibold">
        <MetricOut metric={metric} format={format} />
      </dd>
      {hint && <dd className="text-xs text-ink-muted">{hint}</dd>}
    </div>
  )
}

/** Barra de rango con marcador (52 semanas). */
export function RangeBar({
  low,
  high,
  value,
  label,
  glossary,
}: {
  low: number | null | undefined
  high: number | null | undefined
  value: number | null | undefined
  label: string
  glossary?: string
}) {
  if (low == null || high == null || value == null || high <= low) return null
  const pct = Math.min(100, Math.max(0, ((value - low) / (high - low)) * 100))
  return (
    <div>
      <div className="flex justify-between text-xs text-ink-2">
        <span>
          {label}
          {glossary && <GlossaryLink entry={glossary} />}
        </span>
        <span>{formatValue(value, 'per_share')}</span>
      </div>
      <div
        className="relative mt-2 h-1.5 rounded-full bg-surface-2"
        role="meter"
        aria-label={label}
        aria-valuemin={low}
        aria-valuemax={high}
        aria-valuenow={value}
      >
        <div
          className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-accent"
          style={{ left: `${String(pct)}%` }}
        />
      </div>
      <div className="mt-1 flex justify-between text-xs text-ink-muted">
        <span>Mín {formatValue(low, 'per_share')}</span>
        <span>Máx {formatValue(high, 'per_share')}</span>
      </div>
    </div>
  )
}

const SIGNAL_STYLE = {
  alcista: { arrow: '▲', cls: 'border-up/40 text-up' },
  bajista: { arrow: '▼', cls: 'border-down/40 text-down' },
  neutral: { arrow: '■', cls: 'border-line text-ink-2' },
} as const

export function SignalBadge({
  signal,
  children,
}: {
  signal: keyof typeof SIGNAL_STYLE
  children: ReactNode
}) {
  const style = SIGNAL_STYLE[signal]
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs',
        style.cls,
      )}
    >
      <span aria-hidden>{style.arrow}</span>
      {children}
      <span className="sr-only">: {signal}</span>
    </span>
  )
}

export function SignalBadges({ summary }: { summary: SignalSummary }) {
  return (
    <ul className="flex flex-wrap gap-1.5" aria-label="Señales resumidas">
      {summary.rows.map((row) => (
        <li key={row.indicator} title={row.note}>
          <SignalBadge signal={row.signal}>{row.indicator}</SignalBadge>
        </li>
      ))}
    </ul>
  )
}

/** Tendencia en miniatura para tablas (SVG, sin librería). */
export function Sparkline({
  values,
  width = 96,
  height = 24,
  color = 'var(--series-1)',
  label,
}: {
  values: (number | null)[]
  width?: number
  height?: number
  color?: string
  label: string
}) {
  const points = values
    .map((v, i) => [i, v] as const)
    .filter((p): p is readonly [number, number] => p[1] !== null)
  if (points.length < 2) return <span className="text-xs text-ink-muted">—</span>
  const ys = points.map((p) => p[1])
  const min = Math.min(...ys)
  const max = Math.max(...ys)
  // Una serie casi constante (ruido de punto flotante) se dibuja plana, no a altura completa.
  const flat = max - min <= 1e-9 * Math.max(1, Math.abs(max))
  const span = flat ? 1 : max - min
  const step = width / Math.max(1, values.length - 1)
  const d = points
    .map(
      ([i, v], k) =>
        `${k === 0 ? 'M' : 'L'}${(i * step).toFixed(1)},${(flat ? height / 2 : height - 2 - ((v - min) / span) * (height - 4)).toFixed(1)}`,
    )
    .join(' ')
  const [lastI, lastV] = points[points.length - 1]
  return (
    <svg width={width} height={height} role="img" aria-label={label} className="overflow-visible">
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle
        cx={lastI * step}
        cy={flat ? height / 2 : height - 2 - ((lastV - min) / span) * (height - 4)}
        r={2.5}
        fill={color}
      />
    </svg>
  )
}
