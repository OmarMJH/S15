import { NavLink, Outlet } from 'react-router'

import { ApiError } from '../api/client'
import { useSummary } from '../api/hooks'
import { ErrorState } from '../components/ui'
import { Change, DateText } from '../components/values'
import { cx } from '../lib/cx'
import { formatValue } from '../lib/format'
import { WatchButton } from '../components/watchlist/parts'
import { useTicker } from './useTicker'

const TABS: { slug: string | null; label: string }[] = [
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
            <div className="mt-2">
              <WatchButton ticker={data.ticker} />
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

      <nav aria-label="Pestañas de la ficha" className="-mx-4 overflow-x-auto px-4">
        <ul className="flex min-w-max gap-1 border-b border-line">
          {TABS.map((tab) => (
            <li key={tab.label}>
              {tab.slug ? (
                <NavLink
                  to={`/empresa/${encodeURIComponent(ticker)}/${tab.slug}`}
                  className={({ isActive }) =>
                    cx(
                      '-mb-px block border-b-2 px-3 py-2 text-sm',
                      isActive
                        ? 'border-accent font-medium text-ink'
                        : 'border-transparent text-ink-2 hover:text-ink',
                    )
                  }
                >
                  {tab.label}
                </NavLink>
              ) : (
                <span
                  aria-disabled="true"
                  title="Disponible en la fase 2"
                  className="block cursor-not-allowed px-3 py-2 text-sm text-ink-muted/70"
                >
                  {tab.label} <span className="text-[10px] uppercase">fase 2</span>
                </span>
              )}
            </li>
          ))}
        </ul>
      </nav>

      {error instanceof ApiError && error.status === 404 ? (
        <ErrorState error={error} />
      ) : (
        <Outlet />
      )}
    </div>
  )
}
