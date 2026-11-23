export interface Health {
  status: 'ok' | 'degraded'
  database: 'ok' | 'error'
  version: string
}

export async function fetchHealth(): Promise<Health> {
  const res = await fetch('/api/health')
  // 503 también trae el cuerpo con el detalle (base de datos caída).
  if (!res.ok && res.status !== 503) {
    throw new Error(`La API respondió ${res.status}`)
  }
  return (await res.json()) as Health
}
