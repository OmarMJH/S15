import { useQuery } from '@tanstack/react-query'
import { Link, NavLink, Outlet } from 'react-router'

import { ApiError, getJson, type Health } from '../../api/client'
import { useUnreadAlerts } from '../../api/hooks'
import { useTheme, type ThemePreference } from '../../lib/theme-context'
import { TickerSearch } from '../search/TickerSearch'
import { Segmented } from '../ui'
import { cx } from '../../lib/cx'

const NAV = [
  { to: '/', label: 'Mercado' },
  { to: '/lista', label: 'Lista' },
  { to: '/portafolio', label: 'Portafolio' },
  { to: '/alertas', label: 'Alertas' },
  { to: '/backtesting', label: 'Backtesting' },
  { to: '/comparar', label: 'Comparar' },
  { to: '/glosario', label: 'Glosario' },
  { to: '/datos', label: 'Estado de datos' },
]

const THEMES: { value: ThemePreference; label: string }[] = [
  { value: 'light', label: 'Claro' },
  { value: 'system', label: 'Auto' },
  { value: 'dark', label: 'Oscuro' },
]

export function HealthStatus() {
  const { data, error, isPending } = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      try {
        return await getJson<Health>('/health')
      } catch (err) {
        // 503 trae el detalle (base de datos caída) pero getJson lo trata como error.
        if (err instanceof ApiError && err.status === 503) {
          return { status: 'degraded', database: 'error', version: '' } satisfies Health
        }
        throw err
      }
    },
    refetchInterval: 30_000,
  })
  if (isPending) return <span role="status">Consultando la API…</span>
  if (error) return <span role="status">API no disponible: {error.message}</span>
  return (
    <span role="status" aria-label="Estado del sistema">
      API {data.status === 'ok' ? '✓ en línea' : '⚠ degradada'} · Base de datos{' '}
      {data.database === 'ok' ? '✓ conectada' : '✗ sin conexión'}
      {data.version && ` · v${data.version}`}
    </span>
  )
}

/** Avisos sin leer junto a "Alertas" en el menú. */
function UnreadBadge() {
  const { data } = useUnreadAlerts()
  if (!data || data.unread === 0) return null
  return (
    <span className="ml-1 rounded-full bg-accent px-1.5 py-0.5 text-[10px] font-semibold text-accent-ink">
      <span className="sr-only">: </span>
      {data.unread > 99 ? '99+' : data.unread}
      <span className="sr-only"> sin leer</span>
    </span>
  )
}

export function AppShell() {
  const { preference, setPreference } = useTheme()
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-2">
          <Link to="/" className="flex items-center gap-2 font-semibold text-ink">
            <img src="/favicon.svg" alt="" className="h-6 w-6" />
            <span>S15</span>
          </Link>
          <div className="order-last w-full sm:order-none sm:w-64">
            <TickerSearch placeholder="Buscar ticker o empresa…" />
          </div>
          <nav
            className="order-1 -mx-2 flex w-full flex-wrap gap-x-1 text-sm sm:order-none sm:mx-0 sm:w-auto"
            aria-label="Principal"
          >
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  cx(
                    'rounded px-2 py-1',
                    isActive ? 'bg-surface-2 text-ink' : 'text-ink-2 hover:text-ink',
                  )
                }
              >
                {item.label}
                {item.to === '/alertas' && <UnreadBadge />}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto">
            <Segmented label="Tema" value={preference} options={THEMES} onChange={setPreference} />
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-4">
        <Outlet />
      </main>
      <footer className="border-t border-line px-4 py-3 text-xs text-ink-muted">
        <div className="mx-auto flex max-w-7xl flex-wrap justify-between gap-2">
          <HealthStatus />
          <span>
            Gráficas de precio con{' '}
            <a
              href="https://www.tradingview.com/"
              target="_blank"
              rel="noreferrer"
              className="underline"
            >
              TradingView Lightweight Charts™
            </a>
            . Datos de cierre diario; herramienta de apoyo, no ejecuta operaciones.
          </span>
        </div>
      </footer>
    </div>
  )
}
