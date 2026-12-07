import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import {
  analysts,
  companyEvents,
  companyNews,
  glossary,
  ownership,
  summary,
} from '../../test/fixtures'
import { mockFetchJson, renderRoute } from '../../test/utils'

vi.mock('../../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/watchlist': { body: { items: [], tags: [] } },
  '/api/companies/DEMO/summary': { body: summary },
  '/api/companies/DEMO/analysts': { body: analysts },
  '/api/companies/DEMO/ownership': { body: ownership },
  '/api/companies/DEMO/events': { body: companyEvents },
  '/api/companies/DEMO/news': { body: companyNews },
}

describe('pestaña Analistas e insiders', () => {
  it('muestra precio objetivo, recomendaciones, estimados, insiders y noticias', async () => {
    const user = userEvent.setup()
    mockFetchJson(base)
    renderRoute('/empresa/DEMO/analistas')

    const target = await screen.findByRole('img', { name: /Rango de precio objetivo de \$90/ })
    expect(target).toHaveAccessibleName(/precio actual \$100\.00; promedio \$120\.00/)
    expect(screen.getByText(/20 analistas/)).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: /Recomendaciones de los analistas/ }),
    ).toBeInTheDocument()
    expect(screen.getByText(/Superó el estimado en 0 de 1 trimestres/)).toBeInTheDocument()
    expect(
      screen.getByText('T1 2025 · antes de la apertura · EPS estimado $1.30'),
    ).toBeInTheDocument()

    const estimates = screen.getByRole('table', { name: /Estimados de EPS/ })
    expect(within(estimates).getByText('Trimestre actual')).toBeInTheDocument()
    expect(within(estimates).getByText('▲ 4 · ▼ 1')).toBeInTheDocument()

    // Por omisión solo compras y ventas en mercado; el ejercicio de opciones aparece al quitarlo.
    const insiders = screen.getByRole('table', { name: 'Movimientos de insiders' })
    expect(within(insiders).getAllByText('Chief Financial Officer')).toHaveLength(1)
    expect(within(insiders).queryByText('Ejercicio de opciones')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Solo compras y ventas en mercado' }))
    expect(
      within(screen.getByRole('table', { name: 'Movimientos de insiders' })).getByText(
        'Ejercicio de opciones',
      ),
    ).toBeInTheDocument()

    expect(screen.getByText('65.0 %')).toBeInTheDocument() // en instituciones
    expect(screen.getByText('1.8')).toBeInTheDocument() // días para cubrir
    expect(screen.getByRole('img', { name: /Dividendo por acción/ })).toBeInTheDocument()
    // El titular se muestra como texto: nunca se interpreta como HTML.
    const link = screen.getByRole('link', { name: 'Demo sube <b>fuerte</b>' })
    expect(link).toHaveAttribute('href', 'https://example.com/n/1')
    expect(link).toHaveAttribute('rel', 'noreferrer noopener')
  })

  it('califica el tono de las noticias y filtra las que mencionan a la empresa', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson(base)
    renderRoute('/empresa/DEMO/analistas')

    const news = await screen.findByRole('list', { name: 'Noticias de DEMO' })
    const [up, other] = within(news).getAllByRole('listitem')
    expect(within(up).getByText('Positiva:')).toBeInTheDocument()
    expect(within(up).getByTitle('Positiva (+0.92)')).toBeInTheDocument()
    expect(within(other).getByText('Negativa:')).toBeInTheDocument()
    expect(other).toHaveTextContent('no menciona a DEMO')
    expect(screen.getByText('Sentimiento 7 días').nextElementSibling).toHaveTextContent('+0.25')
    expect(screen.getByText('Sentimiento 30 días').nextElementSibling).toHaveTextContent('N/A')
    expect(screen.getByText(/Solo cuentan los que mencionan a DEMO/)).toHaveTextContent(
      '(DEMO): 1 de 2 en 30 días',
    )
    expect(screen.getByRole('img', { name: 'Titulares por día según su tono' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Solo las que mencionan a DEMO' }))
    const urls = fetchMock.mock.calls.map(([url]) => url as string)
    expect(urls).toContain('/api/companies/DEMO/news?only_mentions=true')
  })

  it('un ETF dice que no aplica', async () => {
    mockFetchJson({
      ...base,
      '/api/companies/DEMO/analysts': {
        body: { ...analysts, available: false, note: 'Los ETF no tienen analistas' },
      },
    })
    renderRoute('/empresa/DEMO/analistas')

    expect(await screen.findByText('Los ETF no tienen analistas')).toBeInTheDocument()
  })

  it('el resumen muestra los próximos eventos', async () => {
    mockFetchJson({ ...base, '/api/companies/DEMO/prices': { status: 404, body: {} } })
    renderRoute('/empresa/DEMO/resumen')

    expect(await screen.findByText('Próximos eventos')).toBeInTheDocument()
    expect(screen.getByText('Reporte de resultados')).toBeInTheDocument()
  })
})
