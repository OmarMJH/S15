import type { Metric, SourceInfo } from '../api/client'
import {
  EMPTY,
  formatChange,
  formatDate,
  formatDateTime,
  formatFull,
  formatValue,
  trend,
  type Format,
} from '../lib/format'
import { cx } from '../lib/cx'
import { datasetLabel } from '../lib/labels'

/** Valor formateado o "N/A" con el motivo en el tooltip (PLAN.md 1.2). */
export function MetricValue({
  value,
  naReason,
  format,
  className,
}: {
  value: number | null | undefined
  naReason?: string | null
  format: Format
  className?: string
}) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    const reason = naReason ?? 'sin dato'
    return (
      <span
        className={cx('text-ink-muted', className)}
        title={`N/A: ${reason}`}
        aria-label={`N/A, ${reason}`}
      >
        N/A
      </span>
    )
  }
  return (
    <span className={className} title={formatFull(value, format)}>
      {formatValue(value, format)}
    </span>
  )
}

export function MetricOut({
  metric,
  format,
  className,
}: {
  metric: Metric | undefined
  format: Format
  className?: string
}) {
  return (
    <MetricValue
      value={metric?.value}
      naReason={metric?.na_reason}
      format={format}
      className={className}
    />
  )
}

/** Cambio con flecha, signo y color (nunca solo color, PLAN.md 1.17). */
export function Change({
  value,
  format = 'percent',
  className,
}: {
  value: number | null | undefined
  format?: Format
  className?: string
}) {
  const t = trend(value)
  return (
    <span
      className={cx(
        t === 'up' && 'text-up',
        t === 'down' && 'text-down',
        t === 'flat' && 'text-ink-2',
        className,
      )}
    >
      {formatChange(value, format)}
    </span>
  )
}

/** Fecha de corte y fuente de cada dato (PLAN.md 1.2, trazabilidad). */
export function Sources({ sources }: { sources: SourceInfo[] }) {
  if (sources.length === 0) return null
  return (
    <p className="text-xs text-ink-muted">
      {sources.map((s, i) => (
        <span key={s.dataset}>
          {i > 0 && ' · '}
          {datasetLabel(s.dataset)}: {s.source ?? 'sin fuente'}, actualizado{' '}
          {s.as_of ? formatDateTime(s.as_of) : EMPTY}
        </span>
      ))}
    </p>
  )
}

export function DateText({ iso }: { iso: string | null | undefined }) {
  return <time dateTime={iso ?? undefined}>{formatDate(iso)}</time>
}
