import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { glossary, market } from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

vi.mock('../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

describe('dashboard de mercado', () => {
  it('muestra índices, sectores, la lista y la macro, y carga lo pendiente', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
      '/api/glossary': { body: glossary },
      '/api/market': { body: market },
      'POST /api/compare/load/QQQ': {
        body: { ticker: 'QQQ', ok: true, error: null, warnings: [] },
      },
      'POST /api/market/series/DGS2': { body: { date: '2025-03-03', value: 4.0 } },
    })
    renderRoute('/')

    expect(await screen.findByRole('heading', { name: 'Mercado' })).toBeInTheDocument()
    const indices = await screen.findByRole('region', { name: 'Índices' })
    expect(within(indices).getByText('S&P 500')).toBeInTheDocument()

    const sectors = screen.getByRole('table', { name: /cada sector por periodo/ })
    const names = within(sectors)
      .getAllByRole('rowheader')
      .map((r) => r.textContent)
    expect(names[0]).toMatch(/^Tecnología/) // ordenado por 1D
    await user.click(within(sectors).getByRole('button', { name: 'Ordenar por 1A' }))
    expect(within(sectors).getAllByRole('rowheader')[0].textContent).toMatch(/^Tecnología/)

    expect(screen.getByText('Suben hoy')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'DEMO' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/analistas',
    )

    // Macro: la pendiente está seleccionada; su cambio va en puntos porcentuales.
    expect(screen.getByRole('button', { name: /Pendiente 10A − 2A/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByText(/▲ \+0\.15 pp/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /VIX/ }))
    expect(
      screen.getByRole('img', { name: 'Historia de VIX (volatilidad esperada)' }),
    ).toBeInTheDocument()

    await waitFor(() => {
      const posts = fetchMock.mock.calls.filter(([, init]) => init?.method === 'POST')
      expect(posts.map(([url]) => url as string).sort()).toEqual([
        '/api/compare/load/QQQ',
        '/api/market/series/DGS2',
      ])
    })
  })
})
