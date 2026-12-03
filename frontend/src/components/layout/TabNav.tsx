import { NavLink } from 'react-router'

import { cx } from '../../lib/cx'

/** Pestañas con ruta propia (ficha de empresa, portafolio). */
export function TabNav({
  label,
  tabs,
}: {
  label: string
  tabs: { to: string; label: string; end?: boolean }[]
}) {
  return (
    <nav aria-label={label} className="-mx-4 overflow-x-auto px-4">
      <ul className="flex min-w-max gap-1 border-b border-line">
        {tabs.map((tab) => (
          <li key={tab.to}>
            <NavLink
              to={tab.to}
              end={tab.end}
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
          </li>
        ))}
      </ul>
    </nav>
  )
}
