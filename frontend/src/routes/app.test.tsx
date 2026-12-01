import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { dataStatus, financials, glossary, prices, summary } from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

// Las gráficas usan canvas, que jsdom no implementa.
vi.mock('../components/charts/PriceChart', () => ({
  PriceChart: () => <div data-testid="price-chart" />,
}))
vi.mock('../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const health = { status: 'ok', database: 'ok', version: '0.1.0' }

beforeEach(() => {
  mockFetchJson({
    '/api/health': { body: health },
    '/api/companies/DEMO/summary': { body: summary },
    '/api/companies/DEMO/prices': { body: prices },
    '/api/companies/DEMO/financials': { body: financials },
    '/api/companies/NOPE/summary': {
      status: 404,
      body: { detail: 'No se pudieron obtener precios de NOPE' },
    },
    '/api/companies/NOPE/prices': {
      status: 404,
      body: { detail: 'No se pudieron obtener precios de NOPE' },
    },
    '/api/search': {
      body: {
        results: [{ ticker: 'DEMO', name: 'Demo Corp', exchange: 'Nasdaq', cik: 1 }],
        warning: null,
      },
    },
    '/api/data-status': { body: dataStatus },
    '/api/glossary': { body: glossary },
    '/api/watchlist': { body: { items: [], tags: [] } },
  })
})

describe('ficha de empresa', () => {
  it('muestra encabezado, precio, KPIs y señales en el resumen', async () => {
    renderRoute('/empresa/demo/resumen')

    await screen.findByText('Demo Corp', { exact: false })
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('DEMO · Demo Corp')
    expect(screen.getAllByText('$291.27').length).toBeGreaterThanOrEqual(2) // encabezado y rango 52s
    expect(await screen.findByText('$2.9 T')).toBeInTheDocument()
    expect(screen.getByText('27.4x')).toBeInTheDocument()
    expect(screen.getByLabelText('N/A, EBITDA ≤ 0')).toBeInTheDocument()
    expect(screen.getByText('Precio vs SMA 200')).toBeInTheDocument()
    expect(screen.getByText('28 sep')).toBeInTheDocument() // cierre fiscal 0928
  })

  it('cada pestaña enlaza a su ruta', async () => {
    renderRoute('/empresa/DEMO/resumen')
    const nav = await screen.findByRole('navigation', { name: 'Pestañas de la ficha' })

    expect(within(nav).getByRole('link', { name: 'Financieros' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/financieros',
    )
    expect(within(nav).getByRole('link', { name: 'Valoración' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/valoracion',
    )
    expect(within(nav).getByRole('link', { name: 'Pares' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/pares',
    )
    expect(within(nav).getByRole('link', { name: 'Analistas e insiders' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/analistas',
    )
  })

  it('la ruta de empresa sin pestaña redirige al resumen', async () => {
    const { router } = renderRoute('/empresa/DEMO')
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/empresa/DEMO/resumen')
    })
  })

  it('muestra el error si el ticker no existe', async () => {
    renderRoute('/empresa/NOPE/resumen')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'No se pudieron obtener precios de NOPE',
    )
  })

  it('financieros: tabla con periodos, derivados y cambio de vista a % YoY', async () => {
    renderRoute('/empresa/DEMO/financieros')

    const table = (await screen.findByText('Ingresos', { selector: 'th' })).closest('table')
    if (!table) throw new Error('falta la tabla de resultados')
    const scoped = within(table)
    expect(scoped.getByText('$391.0 B')).toBeInTheDocument()
    expect(scoped.getByText('$180.7 B').closest('td')).toHaveClass('italic')

    fireEvent.click(screen.getByRole('radio', { name: '% YoY' }))
    expect(scoped.getByText((t) => t.replace(/\s/g, ' ') === '2.9 %')).toBeInTheDocument()
  })

  it('financieros no disponibles muestran el motivo', async () => {
    mockFetchJson({
      '/api/health': { body: health },
      '/api/companies/DEMO/summary': { body: summary },
      '/api/companies/DEMO/financials': {
        body: {
          ...financials,
          available: false,
          note: 'No disponibles (reporta 20-F)',
          periods: [],
          statements: [],
        },
      },
    })
    renderRoute('/empresa/DEMO/financieros')
    expect(await screen.findByText('No disponibles (reporta 20-F)')).toBeInTheDocument()
  })
})

describe('búsqueda', () => {
  it('sugiere resultados y navega con el teclado', async () => {
    const user = userEvent.setup()
    const { router } = renderRoute('/')

    const box = screen.getAllByRole('combobox')[0]
    await user.type(box, 'dem')
    expect(await screen.findByRole('option', { name: /DEMO/ })).toBeInTheDocument()

    await user.keyboard('{ArrowDown}{Enter}')
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/empresa/DEMO/resumen')
    })
  })

  it('Enter con un ticker válido abre la ficha aunque no esté en el catálogo', async () => {
    const user = userEvent.setup()
    const { router } = renderRoute('/')

    await user.type(screen.getAllByRole('combobox')[0], 'spy{Enter}')

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/empresa/SPY/resumen')
    })
  })
})

describe('estado de datos', () => {
  it('muestra proveedores, frescura y controles de calidad', async () => {
    renderRoute('/datos')

    expect(await screen.findByRole('heading', { name: 'Estado de datos' })).toBeInTheDocument()
    expect(screen.getByText('✗ falta SEC_USER_AGENT')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'AAPL' })).toHaveAttribute(
      'href',
      '/empresa/AAPL/resumen',
    )
    expect(screen.getByText('Salto > 50 % sin split')).toBeInTheDocument()
  })

  it('el pie muestra el estado de la API', async () => {
    renderRoute('/datos')
    expect(await screen.findByRole('status', { name: 'Estado del sistema' })).toHaveTextContent(
      '✓ en línea',
    )
  })
})

describe('glosario', () => {
  it('muestra secciones, fórmulas y tags XBRL', async () => {
    renderRoute('/glosario')

    expect(await screen.findByRole('heading', { name: 'Glosario' })).toBeInTheDocument()
    const pe = await screen.findByRole('article', { name: 'P/E (TTM)' })
    expect(within(pe).getByText('Precio / EPS diluido TTM')).toBeInTheDocument()
    expect(within(pe).getByText('EPS ≤ 0')).toBeInTheDocument()
    const revenue = screen.getByRole('article', { name: 'Ingresos' })
    expect(within(revenue).getAllByText('Revenues')[0].tagName).toBe('CODE')
    expect(within(revenue).getByText('SalesRevenueNet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Glosario' })).toHaveAttribute('href', '/glosario')
  })

  it('la búsqueda filtra por nombre o alias, sin acentos', async () => {
    const user = userEvent.setup()
    renderRoute('/glosario')
    const box = await screen.findByRole('searchbox', { name: 'Buscar' })

    await user.type(box, 'precio utilidad')
    expect(screen.getByRole('article', { name: 'P/E (TTM)' })).toBeInTheDocument()
    expect(screen.queryByRole('article', { name: 'Market cap' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Estado de resultados' })).not.toBeInTheDocument()
    expect(screen.getByText('1 de 3 entradas')).toBeInTheDocument()

    await user.clear(box)
    await user.type(box, 'zzz')
    expect(screen.getByText(/Sin resultados para «zzz»/)).toBeInTheDocument()
  })

  it('el enlace de un KPI lleva a su entrada y la resalta', async () => {
    const user = userEvent.setup()
    const scroll = vi.spyOn(Element.prototype, 'scrollIntoView')
    const { router } = renderRoute('/empresa/DEMO/resumen')

    const link = await screen.findByRole('link', { name: 'Qué es P/E (TTM) y cómo se calcula' })
    expect(link).toHaveAttribute('href', '/glosario#pe')
    expect(link).toHaveAttribute('title', 'Cuántos dólares se pagan por cada dólar de utilidad.')

    await user.click(link)
    await waitFor(() => {
      expect(router.state.location.hash).toBe('#pe')
    })
    expect(await screen.findByRole('article', { name: 'P/E (TTM)' })).toHaveClass('ring-1')
    expect(scroll).toHaveBeenCalled()
  })

  it('las partidas de financieros enlazan a su entrada', async () => {
    renderRoute('/empresa/DEMO/financieros')

    expect(
      await screen.findByRole('link', { name: 'Qué es Ingresos y cómo se calcula' }),
    ).toHaveAttribute('href', '/glosario#ingresos')
  })
})
