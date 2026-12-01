import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { Peers } from '../../api/client'
import { compareRow, glossary, peers, performance, summary } from '../../test/fixtures'
import { mockFetchJson, renderRoute } from '../../test/utils'

vi.mock('../../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/watchlist': { body: { items: [], tags: [] } },
  '/api/companies/DEMO/summary': { body: summary },
  '/api/compare/performance': { body: performance },
}

function calls(fetchMock: ReturnType<typeof mockFetchJson>, method: string, prefix: string) {
  return fetchMock.mock.calls.filter(
    ([url, init]) => (init?.method ?? 'GET') === method && (url as string).startsWith(prefix),
  )
}

describe('pestaña Pares', () => {
  it('carga los pares pendientes uno por uno y arma la tabla con la mediana', async () => {
    const loaded = new Set<string>()
    const current = (): Peers => ({
      ...peers,
      rows: [
        ...peers.rows,
        ...(loaded.has('TERCERO') ? [compareRow('TERCERO', { pe: 20 }, { pe: 50 })] : []),
      ],
      pending: peers.pending.filter((t) => !loaded.has(t)),
    })
    const fetchMock = mockFetchJson({
      ...base,
      '/api/companies/DEMO/peers': { respond: current },
      'POST /api/compare/load/TERCERO': {
        respond: () => {
          loaded.add('TERCERO')
          return { ticker: 'TERCERO', ok: true, error: null, warnings: [] }
        },
      },
      'POST /api/compare/load/NOEXISTE': {
        body: { ticker: 'NOEXISTE', ok: false, error: 'sin precios', warnings: [] },
      },
    })
    renderRoute('/empresa/DEMO/pares')

    await screen.findByText(/Pares de Finnhub/)
    expect(screen.getByText('Semiconductores')).toBeInTheDocument()
    const table = await screen.findByRole('table', { name: /DEMO y sus pares/ })
    await waitFor(() => {
      expect(within(table).getByRole('link', { name: 'TERCERO' })).toBeInTheDocument()
    })
    expect(within(table).getByRole('link', { name: 'OTRO' })).toBeInTheDocument()
    expect(within(table).getByText('Mediana de los pares')).toBeInTheDocument()
    expect(await screen.findByText(/NOEXISTE/, { selector: 'strong' })).toBeInTheDocument()
    expect(screen.getByText(/sin precios/)).toBeInTheDocument()
    // Cada pendiente se pide una sola vez aunque la API lo siga listando.
    expect(calls(fetchMock, 'POST', '/api/compare/load/NOEXISTE')).toHaveLength(1)
    expect(calls(fetchMock, 'POST', '/api/compare/load/TERCERO')).toHaveLength(1)

    const pe = within(table).getByText('30.0x')
    expect(pe).toHaveAttribute('title', 'Percentil 0 en el grupo (100 = el mejor)')
    expect(screen.getByRole('link', { name: 'Abrir en el comparador' })).toHaveAttribute(
      'href',
      '/comparar?t=DEMO,OTRO,TERCERO,NOEXISTE',
    )
    expect(screen.getByRole('img', { name: /tamaño del punto/ })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /base 100/ })).toBeInTheDocument()
  })

  it('edita la lista de pares', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      '/api/companies/DEMO/peers': { body: { ...peers, pending: [] } },
      'PUT /api/companies/DEMO/peers': {
        respond: (body) => (body as { symbols: string[] }).symbols,
      },
    })
    renderRoute('/empresa/DEMO/pares')

    await user.click(await screen.findByRole('button', { name: 'Editar pares' }))
    await user.click(screen.getByRole('button', { name: 'Quitar OTRO' }))
    await user.type(screen.getByLabelText('Agregar ticker'), 'msft')
    await user.click(screen.getByRole('button', { name: 'Agregar' }))
    await user.click(screen.getByRole('button', { name: 'Guardar lista' }))

    await waitFor(() => {
      expect(calls(fetchMock, 'PUT', '/api/companies/DEMO/peers')).toHaveLength(1)
    })
    const [, init] = calls(fetchMock, 'PUT', '/api/companies/DEMO/peers')[0]
    expect(JSON.parse(init?.body as string)).toEqual({
      symbols: ['TERCERO', 'NOEXISTE', 'MSFT'],
    })
  })
})
