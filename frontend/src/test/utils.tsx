import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, type RenderResult } from '@testing-library/react'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'

import { ThemeProvider } from '../lib/theme'
import { routes } from '../router'

function client(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } })
}

/** Renderiza con un QueryClient nuevo y sin reintentos, para pruebas deterministas. */
export function renderWithQuery(ui: ReactElement): RenderResult {
  return render(<QueryClientProvider client={client()}>{ui}</QueryClientProvider>)
}

/** Renderiza la app completa en una ruta (router en memoria). */
export function renderRoute(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const result = render(
    <ThemeProvider>
      <QueryClientProvider client={client()}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </ThemeProvider>,
  )
  return { ...result, router }
}

/** Reemplaza fetch global con respuestas JSON por prefijo de ruta. */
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
