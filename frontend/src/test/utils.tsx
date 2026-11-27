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

interface MockRoute {
  status?: number
  body?: unknown
  /** Arma la respuesta con el cuerpo de la petición (en lugar de `body`). */
  respond?: (request: unknown) => unknown
}

/**
 * Reemplaza fetch global con respuestas JSON por ruta. La llave es un prefijo de ruta (GET) o
 * "MÉTODO /ruta" ("POST /api/watchlist"); gana el prefijo más largo.
 */
export function mockFetchJson(routes: Record<string, MockRoute>) {
  const entries = Object.entries(routes)
    .map(([key, value]) => {
      const [method, route] = key.includes(' ') ? key.split(' ', 2) : ['GET', key]
      return { method, route, ...value }
    })
    .sort((a, b) => b.route.length - a.route.length)
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const path = url.replace(/^https?:\/\/[^/]+/, '')
    const method = (init?.method ?? 'GET').toUpperCase()
    const match = entries.find((e) => e.method === method && path.startsWith(e.route))
    if (!match) return Promise.resolve(new Response('not found', { status: 404 }))
    const request: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    const body = match.respond ? match.respond(request) : match.body
    const status = match.status ?? 200
    return Promise.resolve(
      status === 204
        ? new Response(null, { status })
        : new Response(JSON.stringify(body), {
            status,
            headers: { 'Content-Type': 'application/json' },
          }),
    )
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
