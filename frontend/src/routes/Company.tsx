import { Link, Outlet } from 'react-router'

import { ApiError } from '../api/client'
import { useSummary } from '../api/hooks'
import { TabNav } from '../components/layout/TabNav'
import { ErrorState } from '../components/ui'
import { Change, DateText } from '../components/values'
import { formatValue } from '../lib/format'
import { WatchButton } from '../components/watchlist/parts'
import { useTicker } from './useTicker'

const TABS: { slug: string; label: string }[] = [
  { slug: 'resumen', label: 'Resumen' },
  { slug: 'grafica', label: 'Gráfica' },
  { slug: 'financieros', label: 'Financieros' },
  { slug: 'ratios', label: 'Ratios' },
  { slug: 'valoracion', label: 'Valoración' },
  { slug: 'riesgo', label: 'Riesgo' },
  { slug: 'pares', label: 'Pares' },
  { slug: 'analistas', label: 'Analistas e insiders' },
]

export function CompanyLayout() {
  const ticker = useTicker()
  const { data, error, isPending } = useSummary(ticker)

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">
            {ticker}
            {data?.name && <span className="font-normal text-ink-2"> · {data.name}</span>}
          </h1>
          <p className="text-sm text-ink-2">
            {[
              data?.exchange,
              data?.industry ?? data?.sic_description,
              data?.type === 'etf' ? 'ETF' : null,
            ]
              .filter(Boolean)
              .join(' · ') || (isPending ? 'Cargando…' : '')}
          </p>
          {data && (
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <WatchButton ticker={data.ticker} />
              <Link
                to={`/alertas?ticker=${encodeURIComponent(data.ticker)}`}
                className="inline-flex items-center rounded-md border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-surface-2"
              >
                Crear alerta
              </Link>
            </div>
          )}
        </div>
        {data?.price && (
          <div className="text-right">
            <p className="text-2xl font-semibold text-ink">
              {formatValue(data.price.last, 'per_share')}
            </p>
            <p className="text-sm">
              <Change value={data.price.change} format="per_share" /> (
              <Change value={data.price.change_pct} />){' '}
              <span className="text-ink-muted">
                al cierre del <DateText iso={data.price.date} />
              </span>
            </p>
          </div>
        )}
      </header>

      <TabNav
        label="Pestañas de la ficha"
        tabs={TABS.map((tab) => ({
          to: `/empresa/${encodeURIComponent(ticker)}/${tab.slug}`,
          label: tab.label,
        }))}
      />

      {error instanceof ApiError && error.status === 404 ? (
        <ErrorState error={error} />
      ) : (
        <Outlet />
      )}
    </div>
  )
}
