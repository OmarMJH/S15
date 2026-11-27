import { Link } from 'react-router'

import { TickerSearch } from '../components/search/TickerSearch'

const EXAMPLES = ['AAPL', 'MSFT', 'NVDA', 'KO', 'JPM', 'SPY']

export function Home() {
  return (
    <div className="mx-auto max-w-2xl py-12">
      <h1 className="text-2xl font-semibold text-ink">Análisis de acciones de EUA</h1>
      <p className="mt-2 text-sm text-ink-2">
        Busca una empresa para ver su resumen, gráfica técnica, estados financieros, ratios y
        riesgo. Los datos se descargan la primera vez y después se sirven desde la caché.
      </p>
      <div className="mt-6">
        <TickerSearch autoFocus size="lg" />
      </div>
      <p className="mt-4 text-xs text-ink-muted">
        Ejemplos:{' '}
        {EXAMPLES.map((t, i) => (
          <span key={t}>
            {i > 0 && ' · '}
            <Link to={`/empresa/${t}/resumen`} className="text-accent underline">
              {t}
            </Link>
          </span>
        ))}
      </p>
      <p className="mt-8 text-xs text-ink-muted">
        Sigue tus empresas en la{' '}
        <Link to="/lista" className="underline">
          lista de interés
        </Link>
        : se actualiza sola cada día. Revisa el{' '}
        <Link to="/datos" className="underline">
          estado de los datos
        </Link>{' '}
        si algo no carga.
      </p>
    </div>
  )
}

export function NotFound() {
  return (
    <div className="py-12 text-center">
      <h1 className="text-xl font-semibold">Página no encontrada</h1>
      <Link to="/" className="mt-2 inline-block text-accent underline">
        Volver al inicio
      </Link>
    </div>
  )
}
