import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, type RenderResult } from '@testing-library/react'
import type { ReactElement } from 'react'
import { vi } from 'vitest'

/** Renderiza con un QueryClient nuevo y sin reintentos, para pruebas deterministas. */
export function renderWithQuery(ui: ReactElement): RenderResult {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

/** Reemplaza fetch global con respuestas JSON por ruta. */
export function mockFetchJson(routes: Record<string, { status?: number; body: unknown }>) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const path = url.replace(/^https?:\/\/[^/]+/, '')
    const match = Object.entries(routes).find(([route]) => path.startsWith(route))
    if (!match) return Promise.resolve(new Response('not found', { status: 404 }))
    const [, { status = 200, body }] = match
    return Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
