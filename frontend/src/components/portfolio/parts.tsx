import type { ReactNode } from 'react'
import { Link } from 'react-router'

import { GlossaryLink } from '../glossary'

/** Tarjeta de un dato del portafolio. El valor es libre para poder llevar flecha y signo. */
export function Stat({
  label,
  glossary,
  hint,
  children,
}: {
  label: string
  glossary?: string
  hint?: ReactNode
  children: ReactNode
}) {
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2">
      <dt className="text-xs text-ink-2">
        {label}
        {glossary && <GlossaryLink metric={glossary} />}
      </dt>
      <dd className="mt-0.5 text-base font-semibold text-ink sm:text-lg">{children}</dd>
      {hint && <dd className="text-xs text-ink-muted">{hint}</dd>}
    </div>
  )
}

export function TickerCell({ ticker, name }: { ticker: string; name: string | null }) {
  return (
    <div className="min-w-28">
      <Link
        to={`/empresa/${encodeURIComponent(ticker)}/resumen`}
        className="font-semibold text-accent hover:underline"
      >
        {ticker}
      </Link>
      <p className="max-w-44 truncate text-xs text-ink-2" title={name ?? ''}>
        {name ?? '—'}
      </p>
    </div>
  )
}

/** Portafolio sin transacciones: qué hacer para empezar. */
export function EmptyPortfolio() {
  return (
    <div className="rounded-lg border border-line bg-surface p-6 text-sm text-ink-2">
      <p className="font-medium text-ink">Tu portafolio está vacío</p>
      <p className="mt-1">
        Registra tus compras y ventas a mano o importa un CSV en{' '}
        <Link to="/portafolio/transacciones" className="text-accent underline">
          Transacciones
        </Link>
        . Con eso se calculan posiciones, costo promedio, ganancias y dividendos.
      </p>
    </div>
  )
}
