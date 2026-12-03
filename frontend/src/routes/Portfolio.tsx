import { Outlet } from 'react-router'

import { usePortfolio } from '../api/hooks'
import { GlossaryLink } from '../components/glossary'
import { TabNav } from '../components/layout/TabNav'
import { Notices } from '../components/ui'
import { DateText } from '../components/values'

const TABS = [
  { to: '/portafolio', label: 'Posiciones', end: true },
  { to: '/portafolio/analisis', label: 'Análisis' },
  { to: '/portafolio/dividendos', label: 'Dividendos' },
  { to: '/portafolio/transacciones', label: 'Transacciones' },
]

/** Portafolio (PLAN.md 1.15): encabezado, avisos y pestañas. */
export function PortfolioLayout() {
  const { data } = usePortfolio()
  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-semibold text-ink">
          Portafolio
          <GlossaryLink entry="portafolio" />
        </h1>
        <p className="text-sm text-ink-2">
          {data?.as_of ? (
            <>
              Al cierre del <DateText iso={data.as_of} />, en dólares. Desde el{' '}
              <DateText iso={data.since} />.
            </>
          ) : (
            'Tus posiciones, ganancias y dividendos, en dólares.'
          )}
        </p>
      </header>
      <TabNav label="Pestañas del portafolio" tabs={TABS} />
      <Notices items={data?.warnings ?? []} />
      <Outlet />
    </div>
  )
}
