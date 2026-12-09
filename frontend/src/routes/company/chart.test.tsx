import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { ChartEvent, PriceSeries } from '../../api/client'
import { glossary, prices, summary } from '../../test/fixtures'
import { mockFetchJson, renderRoute } from '../../test/utils'

const drawn: { events: ChartEvent[]; levels: number }[] = []
vi.mock('../../components/charts/PriceChart', () => ({
  PriceChart: ({ events, levels }: { events: ChartEvent[]; levels: unknown[] }) => {
    drawn.push({ events, levels: levels.length })
    return <div data-testid="price-chart" />
  },
}))

const withLevels: PriceSeries = {
  ...prices,
  levels: [
    { price: 90, kind: 'soporte', touches: 3, last_touch: '2025-02-10' },
    { price: 110, kind: 'resistencia', touches: 2, last_touch: '2025-01-20' },
  ],
  fibonacci: {
    high: 120,
    high_date: '2025-02-20',
    low: 80,
    low_date: '2024-06-01',
    trend: 'alcista',
    levels: [
      { ratio: 0, price: 120 },
      { ratio: 0.382, price: 104.72 },
      { ratio: 1, price: 80 },
    ],
  },
}

describe('pestaña Gráfica: niveles y eventos', () => {
  it('pide los niveles al activarlos y lista los eventos que dibuja', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
      '/api/glossary': { body: glossary },
      '/api/watchlist': { body: { items: [], tags: [] } },
      '/api/companies/DEMO/summary': { body: summary },
      '/api/companies/DEMO/prices': { body: withLevels },
      '/api/companies/DEMO/chart-events': {
        body: {
          ticker: 'DEMO',
          warnings: [],
          events: [
            { date: '2025-02-01', type: 'earnings', label: 'Resultados', detail: 'T4 2024' },
            {
              date: '2025-02-10',
              type: 'dividend',
              label: 'Dividendo',
              detail: '$0.25 por acción',
            },
            {
              date: '2025-02-18',
              type: 'insider_sell',
              label: 'Insiders venden $150.0 K',
              detail: null,
            },
          ],
        },
      },
    })
    renderRoute('/empresa/DEMO/grafica')

    // Por omisión: resultados y splits (sin dividendos ni insiders).
    expect(await screen.findByText('Eventos en el rango')).toBeInTheDocument()
    expect(screen.getByText(/T4 2024/)).toBeInTheDocument()
    expect(screen.queryByText('Insiders venden $150.0 K')).not.toBeInTheDocument()
    expect(drawn.at(-1)?.events.map((e) => e.type)).toEqual(['earnings'])

    await user.click(screen.getByRole('button', { name: 'Compras y ventas de insiders' }))
    expect(screen.getByText('Insiders venden $150.0 K')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Soportes y resistencias' }))
    await user.click(screen.getByRole('button', { name: 'Fibonacci' }))
    await waitFor(() => {
      const urls = fetchMock.mock.calls.map(([url]) => url as string)
      expect(
        urls.some((u) => u.includes('indicators=sr') && u.includes('indicators=fibonacci')),
      ).toBe(true)
    })
    expect(await screen.findByText('▲ Soporte')).toBeInTheDocument()
    expect(screen.getByText('38.2 %: $104.72')).toBeInTheDocument()
  })

  it('en 1D pide barras de 15 min, sin intervalo ni eventos', async () => {
    const user = userEvent.setup()
    const intraday: PriceSeries = {
      ...prices,
      range: '1D',
      adjusted: false,
      bar_minutes: 15,
      bars: [
        {
          date: '2025-03-04',
          time: '2025-03-04T14:30:00Z',
          open: 290,
          high: 292,
          low: 289,
          close: 291,
          volume: 10_000,
        },
      ],
    }
    const fetchMock = mockFetchJson({
      '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
      '/api/glossary': { body: glossary },
      '/api/watchlist': { body: { items: [], tags: [] } },
      '/api/companies/DEMO/summary': { body: summary },
      '/api/companies/DEMO/prices': { body: prices },
      '/api/companies/DEMO/prices?range=1D': { body: intraday },
      '/api/companies/DEMO/chart-events': { body: { ticker: 'DEMO', warnings: [], events: [] } },
    })
    renderRoute('/empresa/DEMO/grafica')
    await screen.findByText('Resumen de señales')

    await user.click(screen.getByRole('radio', { name: '1D' }))

    expect(await screen.findByText(/^solo con barras diarias/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Resultados' })).not.toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Semanal' })).toBeDisabled()
    expect(screen.getByText(/se calculan sobre las barras de 15 min/)).toBeInTheDocument()
    // Sin volumen de 15 min: ni su panel ni el OBV.
    expect(screen.getByText(/Volumen y OBV: solo con barras diarias/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Volumen' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'OBV' })).not.toBeInTheDocument()
    const urls = fetchMock.mock.calls.map(([url]) => url as string)
    expect(urls.some((u) => u.includes('/prices?range=1D&interval=D'))).toBe(true)
    expect(urls.some((u) => u.includes('chart-events?range=1D'))).toBe(false)
  })
})
