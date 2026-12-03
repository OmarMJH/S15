import type { Allocation } from '../../api/client'
import { formatValue } from '../../lib/format'

/** Barras horizontales de pesos: más fáciles de comparar que un pastel (PLAN.md 1.17). */
export function AllocationBars({ rows, label }: { rows: Allocation[]; label: string }) {
  const max = Math.max(...rows.map((r) => r.weight), 0.01)
  return (
    <ul aria-label={label} className="space-y-2">
      {rows.map((r) => (
        <li key={`${r.kind}-${r.label}`} className="text-sm">
          <div className="flex items-baseline justify-between gap-3">
            <span className="min-w-0 truncate text-ink">
              {r.label}
              <span className="ml-2 text-xs text-ink-muted">
                {r.kind === 'sector' ? r.tickers.join(', ') : r.name}
              </span>
            </span>
            <span className="shrink-0 whitespace-nowrap">
              <span className="text-xs text-ink-2">{formatValue(r.value, 'per_share')}</span>{' '}
              <span className="inline-block w-14 text-right font-medium">
                {formatValue(r.weight, 'percent')}
              </span>
            </span>
          </div>
          <div aria-hidden className="mt-1 h-2 rounded bg-surface-2">
            <div
              className={`h-full rounded ${r.kind === 'cash' ? 'bg-ink-muted' : 'bg-accent'}`}
              style={{ width: `${((100 * r.weight) / max).toFixed(1)}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  )
}
