import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { glossary, recalculated, summary, valuation } from '../../test/fixtures'
import { mockFetchJson, renderRoute } from '../../test/utils'

vi.mock('../../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/watchlist': { body: { items: [], tags: [] } },
  '/api/companies/DEMO/summary': { body: summary },
  '/api/companies/DEMO/valuation/scenarios': { body: [] },
  '/api/companies/DEMO/valuation': { body: valuation },
}

function posts(fetchMock: ReturnType<typeof mockFetchJson>) {
  return fetchMock.mock.calls
    .filter(([, init]) => init?.method === 'POST' && typeof init.body === 'string')
    .map(([, init]) => JSON.parse(init?.body as string) as Record<string, unknown>)
}

describe('pestaña Valoración', () => {
  it('muestra el DCF precargado, los métodos y de dónde salen los supuestos', async () => {
    const fetchMock = mockFetchJson(base)
    renderRoute('/empresa/DEMO/valoracion')

    const kpis = await screen.findByText('Valor intrínseco (DCF)')
    const card = kpis.closest('div')
    if (!card) throw new Error('falta la tarjeta')
    expect(within(card).getByText('$125.00')).toBeInTheDocument()
    expect(screen.getByText((t) => t.replace(/\s/g, ' ') === '▲ +25.0 %')).toBeInTheDocument()
    expect(screen.getByText(/falta FRED_API_KEY/)).toBeInTheDocument() // bajo el campo R_f
    expect(
      screen.getByText('CAGR de ingresos de 5 años (10.0%), acotado a 0–15 %.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Rango de valor por acción/ })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Mapa de sensibilidad/ })).toBeInTheDocument()
    const multiples = screen.getByRole('table', { name: 'Múltiplos actuales contra su historia' })
    expect(within(multiples).getByText('$75.00')).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'Flujos proyectados del DCF' })).toBeInTheDocument()
    expect(screen.getByText('$80.00')).toBeInTheDocument() // Graham
    const comps = screen.getByRole('table', { name: /múltiplos actuales de los pares/ })
    expect(within(comps).getByText('$90.00')).toBeInTheDocument()
    expect(within(comps).getByText('$75.00 – $110.00')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ver pares' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/pares',
    )
    expect(screen.getByRole('radio', { name: 'Promedio 3 años' })).toBeDisabled()
    // Con los supuestos precargados no hace falta recalcular.
    expect(posts(fetchMock)).toEqual([])
  })

  it('recalcula al editar un supuesto', async () => {
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/companies/DEMO/valuation/dcf': { body: recalculated },
    })
    renderRoute('/empresa/DEMO/valoracion')

    const growth = await screen.findByRole('spinbutton', { name: /Crecimiento etapa 1/ })
    fireEvent.change(growth, { target: { value: '15' } })

    await waitFor(() => {
      expect(screen.getByText((t) => t.replace(/\s/g, ' ') === '▲ +50.0 %')).toBeInTheDocument()
    })
    expect(posts(fetchMock).at(-1)).toMatchObject({ growth_high: 0.15, years_high: 5 })

    fireEvent.click(screen.getByRole('button', { name: 'Restablecer supuestos' }))
    await waitFor(() => {
      expect(screen.getByText((t) => t.replace(/\s/g, ' ') === '▲ +25.0 %')).toBeInTheDocument()
    })
  })

  it('WACC manual y escenarios', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/companies/DEMO/valuation/dcf': { body: recalculated },
      'POST /api/companies/DEMO/valuation/scenarios': {
        status: 201,
        respond: (b) => ({
          ...(b as object),
          id: 1,
          created_at: '2026-11-27T12:00:00Z',
          price: 100,
          per_share: 150,
          upside: 0.5,
        }),
      },
    })
    renderRoute('/empresa/DEMO/valoracion')

    await user.click(await screen.findByRole('checkbox', { name: 'Usar un WACC manual' }))
    expect(screen.getByRole('spinbutton', { name: 'WACC manual (%)' })).toHaveValue(8.5)
    await user.type(screen.getByLabelText('Guardar los supuestos actuales como'), 'Optimista')
    await user.click(screen.getByRole('button', { name: 'Guardar escenario' }))

    await waitFor(() => {
      const body = posts(fetchMock).find((b) => 'name' in b)
      expect(body).toMatchObject({ name: 'Optimista', assumptions: { wacc_override: 0.085 } })
    })
  })

  it('sin fundamentales muestra el motivo', async () => {
    mockFetchJson({
      ...base,
      '/api/companies/DEMO/valuation': {
        body: {
          ...valuation,
          available: false,
          note: 'No disponibles (reporta 20-F)',
          defaults: null,
          dcf: null,
        },
      },
    })
    renderRoute('/empresa/DEMO/valoracion')
    expect(await screen.findByText('No disponibles (reporta 20-F)')).toBeInTheDocument()
  })
})
