import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { Compare } from '../api/client'
import { compareGroups, compareMetrics, compareRow, glossary, performance } from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

vi.mock('../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const compare: Compare = {
  tickers: ['DEMO', 'OTRO'],
  metrics: compareMetrics,
  groups: compareGroups,
  rows: [
    compareRow(
      'DEMO',
      { pe: 30, gross_margin: 0.45 },
      { pe: 0, gross_margin: 100 },
      { rentabilidad: 100 },
    ),
    compareRow(
      'OTRO',
      { pe: 15, gross_margin: 0.3 },
      { pe: 100, gross_margin: 0 },
      { rentabilidad: 0 },
    ),
  ],
  pending: [],
}

describe('comparador', () => {
  it('compara los tickers de la URL y agrega uno nuevo', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
      '/api/glossary': { body: glossary },
      '/api/compare/performance': { body: performance },
      '/api/compare': {
        respond: () => compare,
      },
      'POST /api/compare/load/AAPL': {
        body: { ticker: 'AAPL', ok: true, error: null, warnings: [] },
      },
    })
    const { router } = renderRoute('/comparar?t=demo,OTRO')

    expect(
      await screen.findByRole('table', { name: /cada ticker en columnas/ }),
    ).toBeInTheDocument()
    expect(screen.getByText('Puntaje por categoría (0–100)')).toBeInTheDocument()
    expect(screen.getByText('15.0x')).toHaveAttribute(
      'title',
      'Percentil 100 en el grupo (100 = el mejor)',
    )

    await user.type(screen.getByLabelText('Agregar ticker'), 'aapl')
    await user.click(screen.getByRole('button', { name: 'Agregar' }))

    expect(router.state.location.search).toBe('?t=DEMO%2COTRO%2CAAPL')
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => url as string)
      expect(urls.some((u) => u.startsWith('/api/compare?tickers=DEMO%2COTRO%2CAAPL'))).toBe(true)
    })
    await user.click(screen.getByRole('button', { name: 'Quitar OTRO' }))
    expect(router.state.location.search).toBe('?t=DEMO%2CAAPL')
  })
})
