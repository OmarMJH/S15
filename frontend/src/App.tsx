import { useQuery } from '@tanstack/react-query'

import { fetchHealth } from './api/health'

export function HealthStatus() {
  const { data, error, isPending } = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
    refetchInterval: 30_000,
  })

  if (isPending) return <p role="status">Consultando la API…</p>
  if (error) return <p role="status">API no disponible: {error.message}</p>

  return (
    <dl role="status" aria-label="Estado del sistema">
      <dt>API</dt>
      <dd>{data.status === 'ok' ? '✓ en línea' : '⚠ degradada'}</dd>
      <dt>Base de datos</dt>
      <dd>{data.database === 'ok' ? '✓ conectada' : '✗ sin conexión'}</dd>
      <dt>Versión</dt>
      <dd>{data.version}</dd>
    </dl>
  )
}

export default function App() {
  return (
    <main>
      <h1>S15 · Análisis de acciones</h1>
      <HealthStatus />
    </main>
  )
}
