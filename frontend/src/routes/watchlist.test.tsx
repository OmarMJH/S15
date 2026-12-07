import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  glossary,
  jobs,
  prices,
  quoteSettings,
  screenerMeta,
  summary,
  watchlist,
  watchlistIntraday,
} from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

vi.mock('../components/charts/PriceChart', () => ({
  PriceChart: () => <div data-testid="price-chart" />,
}))
vi.mock('../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const health = { status: 'ok', database: 'ok', version: '0.1.0' }
const base = {
  '/api/health': { body: health },
  '/api/glossary': { body: glossary },
  '/api/screener/meta': { body: screenerMeta },
  '/api/jobs': { body: jobs },
  '/api/jobs/quotes': { body: quoteSettings },
  '/api/watchlist': { body: watchlist },
  '/api/search': {
    body: { results: [{ ticker: 'KO', name: 'Coca-Cola', exchange: 'NYSE', cik: 21344 }] },
  },
}

function calls(fetchMock: ReturnType<typeof mockFetchJson>, method: string) {
  return fetchMock.mock.calls
    .filter(([, init]) => (init?.method ?? 'GET') === method)
    .map(([input, init]) => ({
      url: typeof input === 'string' ? input : input instanceof URL ? input.href : input.url,
      body: typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
    }))
}

describe('lista de interés', () => {
  beforeEach(() => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  it('muestra cada ticker con su snapshot, etiquetas y jobs', async () => {
    mockFetchJson(base)
    renderRoute('/lista')

    const table = await screen.findByRole('table', { name: 'Lista de interés' })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(3) // encabezado + 2
    const demo = within(rows[1])
    expect(demo.getByRole('link', { name: 'DEMO' })).toHaveAttribute(
      'href',
      '/empresa/DEMO/resumen',
    )
    expect(demo.getByText('vigilar margen')).toBeInTheDocument()
    expect(demo.getByText('27.4x')).toBeInTheDocument()
    expect(demo.getByText('$2.9 T')).toBeInTheDocument()
    expect(demo.getByText('dividendos')).toBeInTheDocument()
    expect(demo.getByText((t) => t.replace(/\s/g, ' ') === '▲ +18.4 %')).toBeInTheDocument()
    expect(
      within(rows[2]).getAllByLabelText('N/A, Los ETF no tienen estados financieros'),
    ).toHaveLength(2)
    expect(within(rows[2]).getByText('ETF')).toBeInTheDocument()
    expect(screen.getByText('2 tickers', { exact: false })).toBeInTheDocument()
    const jobsList = await screen.findByRole('list', { name: 'Jobs del worker' })
    expect(within(jobsList).getByText(/1 actualizados · 1 sin filing nuevo/)).toBeInTheDocument()
    expect(within(jobsList).getByText('Sin ejecuciones todavía')).toBeInTheDocument()
  })

  it('ordena por una métrica con los N/A al final', async () => {
    const user = userEvent.setup()
    mockFetchJson(base)
    renderRoute('/lista')
    const table = await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(within(table).getByRole('button', { name: /P\/E \(TTM\)/ }))
    await user.click(within(table).getByRole('button', { name: /P\/E \(TTM\)/ }))

    const rows = within(table).getAllByRole('row')
    expect(within(rows[1]).getByRole('link', { name: 'DEMO' })).toBeInTheDocument()
    expect(within(rows[2]).getByRole('link', { name: 'SPY' })).toBeInTheDocument()
  })

  it('agrega un ticker desde el buscador', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/watchlist': {
        status: 201,
        respond: () => ({ ...watchlist.items[0], ticker: 'KO' }),
      },
    })
    renderRoute('/lista')

    await user.type(
      await screen.findByRole('combobox', { name: 'Agregar ticker a la lista' }),
      'coca',
    )
    await user.click(await screen.findByRole('option', { name: /KO/ }))

    expect(await screen.findByText('KO está en la lista.')).toBeInTheDocument()
    expect(calls(fetchMock, 'POST')).toEqual([
      { url: '/api/watchlist', body: { ticker: 'KO', tags: [] } },
    ])
  })

  it('edita notas y etiquetas', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      'PATCH /api/watchlist/DEMO': {
        respond: (b) => ({ ...watchlist.items[0], ...(b as object) }),
      },
    })
    renderRoute('/lista')

    await user.click(await screen.findByRole('button', { name: 'Editar DEMO' }))
    const notes = screen.getByLabelText('Notas')
    await user.clear(notes)
    await user.type(notes, 'comprar bajo $250')
    await user.click(screen.getByRole('checkbox', { name: 'en vigilancia' }))
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Editar DEMO' })).not.toBeInTheDocument()
    })
    expect(calls(fetchMock, 'PATCH')).toEqual([
      { url: '/api/watchlist/DEMO', body: { notes: 'comprar bajo $250', tags: [1, 2] } },
    ])
  })

  it('filtra por etiqueta y quita un ticker', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({ ...base, 'DELETE /api/watchlist/SPY': { status: 204 } })
    renderRoute('/lista')
    const table = await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('button', { name: /dividendos \(1\)/ }))
    expect(within(table).getAllByRole('row')).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: /Todas \(2\)/ }))

    await user.click(within(table).getByRole('button', { name: 'Quitar SPY' }))
    await waitFor(() => {
      expect(calls(fetchMock, 'DELETE')).toEqual([{ url: '/api/watchlist/SPY', body: undefined }])
    })
  })

  it('«Actualizar ahora» deja la solicitud en cola', async () => {
    const user = userEvent.setup()
    const queued = {
      id: 7,
      requested_at: new Date().toISOString(),
      picked_at: null,
      done_at: null,
      state: 'queued',
      runs: [],
    }
    mockFetchJson({ ...base, 'POST /api/jobs/refresh': { status: 202, body: queued } })
    renderRoute('/lista')

    await user.click(await screen.findByRole('button', { name: 'Actualizar ahora' }))

    expect(
      await screen.findByText('En cola: el worker la toma en menos de un minuto.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Actualizando…' })).toBeDisabled()
  })

  it('con el mercado abierto muestra la hora de la cotización y cambia el intervalo', async () => {
    const user = userEvent.setup()
    const live = {
      ...watchlist,
      items: [
        { ...watchlist.items[0], as_of: '2025-03-04', quote_at: '2025-03-04T16:00:30Z' },
        watchlist.items[1],
      ],
    }
    const fetchMock = mockFetchJson({
      ...base,
      '/api/watchlist': { body: live },
      'PUT /api/jobs/quotes': {
        respond: (body) => ({
          ...quoteSettings,
          interval_minutes: (body as { interval_minutes: number }).interval_minutes,
        }),
      },
    })
    renderRoute('/lista')

    expect(
      await screen.findByText(/precios de las .*11:00 \(hora de Nueva York\); 1 ticker al/),
    ).toBeInTheDocument()
    const select = await screen.findByLabelText('Precios con el mercado abierto')
    expect(select).toHaveValue('60')
    expect(
      screen.getByText(/Mercado abierto · próxima: .*12:00 \(Nueva York\)/),
    ).toBeInTheDocument()

    await user.selectOptions(select, 'Cada 15 min')

    await waitFor(() => {
      expect(calls(fetchMock, 'PUT')).toEqual([
        { url: '/api/jobs/quotes', body: { interval_minutes: 15 } },
      ])
    })
    await waitFor(() => {
      expect(select).toHaveValue('15')
    })
  })

  it('sin tickers explica cómo agregarlos', async () => {
    mockFetchJson({ ...base, '/api/watchlist': { body: { items: [], tags: [] } } })
    renderRoute('/lista')
    expect(await screen.findByText(/Tu lista está vacía/)).toBeInTheDocument()
  })
})

describe('botón de la ficha', () => {
  it('agrega a la lista y después muestra que ya está', async () => {
    const user = userEvent.setup()
    let current = { items: [] as typeof watchlist.items, tags: [] }
    const fetchMock = mockFetchJson({
      ...base,
      '/api/watchlist': { respond: () => current },
      '/api/companies/DEMO/summary': { body: summary },
      '/api/companies/DEMO/prices': { body: prices },
      'POST /api/watchlist': {
        status: 201,
        respond: () => {
          current = { items: [watchlist.items[0]], tags: [] }
          return watchlist.items[0]
        },
      },
    })
    renderRoute('/empresa/DEMO/resumen')

    const button = await screen.findByRole('button', { name: /Agregar a la lista/ })
    expect(button).toHaveAttribute('aria-pressed', 'false')
    await user.click(button)

    expect(await screen.findByRole('button', { name: /En tu lista/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(calls(fetchMock, 'POST')).toEqual([
      { url: '/api/watchlist', body: { ticker: 'DEMO', tags: [] } },
    ])
    expect(screen.getByRole('link', { name: 'Ver lista' })).toHaveAttribute('href', '/lista')
  })
})

describe('screener', () => {
  beforeEach(() => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  const screens = { '/api/screens': { body: [] } }

  it('un preset aplica sus filtros, columnas y orden', async () => {
    const user = userEvent.setup()
    mockFetchJson({ ...base, ...screens })
    renderRoute('/lista')
    const table = await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('button', { name: 'Momentum' }))

    expect(screen.getByRole('button', { name: 'Momentum' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('Precio sobre la SMA 200 y rendimiento positivo.')).toBeInTheDocument()
    const active = screen.getByRole('group', { name: 'Filtros activos' })
    expect(within(active).getByText('2 de 2 cumplen:')).toBeInTheDocument()
    expect(within(active).getByText(/Rendimiento 1A ≥ 0\.0/)).toBeInTheDocument()
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((h) => h.textContent)
    expect(headers.slice(1, 3)).toEqual(['Rendimiento 1A↓', 'Cambio 1D↕'])
  })

  it('filtro de rango desde el formulario, en porcentaje', async () => {
    const user = userEvent.setup()
    mockFetchJson({ ...base, ...screens })
    renderRoute('/lista')
    const table = await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByText('Agregar filtros'))
    await user.selectOptions(screen.getByLabelText('Métrica'), 'dividend_yield')
    await user.type(screen.getByLabelText('Mínimo (%)'), '0.5')
    await user.click(screen.getByRole('button', { name: 'Agregar filtro' }))

    // DEMO tiene 0.3 %: queda fuera.
    expect(within(table).getAllByRole('row')).toHaveLength(1 + 1)
    expect(screen.getByText('Ningún ticker cumple los filtros.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Quitar filtro Dividend yield/ }))
    expect(within(table).getAllByRole('row')).toHaveLength(3)

    await user.click(screen.getByRole('button', { name: 'Precio > SMA 200' }))
    expect(within(table).getAllByRole('row')).toHaveLength(3) // ambos están arriba de la SMA
  })

  it('guarda el filtro actual con nombre', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      ...screens,
      'POST /api/screens': {
        status: 201,
        respond: (b) => ({ ...(b as object), id: 3, created_at: '', updated_at: '' }),
      },
    })
    renderRoute('/lista')
    await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('button', { name: 'Value' }))
    await user.click(screen.getByRole('button', { name: 'Guardar como…' }))
    await user.type(screen.getByLabelText('Nombre del filtro'), 'Baratas')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    await waitFor(() => {
      expect(calls(fetchMock, 'POST')).toEqual([
        {
          url: '/api/screens',
          body: {
            name: 'Baratas',
            filters: [{ kind: 'range', field: 'pe', max: 15 }],
            columns: ['price', 'pe', 'dividend_yield'],
            sort: { field: 'pe', desc: false },
          },
        },
      ])
    })
  })

  it('exporta lo visible a CSV', async () => {
    const user = userEvent.setup()
    const created: Blob[] = []
    vi.spyOn(URL, 'createObjectURL').mockImplementation((b) => {
      created.push(b as Blob)
      return 'blob:csv'
    })
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    mockFetchJson({ ...base, ...screens })
    renderRoute('/lista')
    await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('button', { name: 'Exportar CSV' }))

    expect(click).toHaveBeenCalled()
    // Excel necesita el BOM para leer los acentos en UTF-8 (text() lo quita al decodificar).
    const bytes = new Uint8Array(await created[0].arrayBuffer())
    expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
    const text = await created[0].text()
    expect(text.split('\n')[0]).toBe(
      'Ticker,Nombre,Sector,Precio,Cambio 1D (%),Rendimiento 1A (%),Market cap,P/E (TTM),Dividend yield (%)',
    )
    expect(text).toContain('DEMO,Demo Corp,Tecnología,291.27,-2.59,18.4,2912700000000,27.4,0.3')
  })

  it('vista de mapa por sector', async () => {
    const user = userEvent.setup()
    mockFetchJson({ ...base, ...screens })
    renderRoute('/lista')
    await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('radio', { name: 'Mapa' }))

    expect(
      screen.getByRole('img', {
        name: /Mapa de la lista por sector, color según el rendimiento 1M/,
      }),
    ).toBeInTheDocument()
    expect(screen.getByText(/1 ticker sin market cap/)).toBeInTheDocument()
  })

  it('vistas Día y Semana con el recorrido de cada ticker', async () => {
    const user = userEvent.setup()
    const week = {
      ...watchlistIntraday,
      range: '1S',
      sessions: ['02-26', '02-27', '02-28', '03-03', '03-04'].map((d) => ({
        day: `2025-${d}`,
        open: `2025-${d}T14:30:00Z`,
        close: `2025-${d}T21:00:00Z`,
      })),
      base_day: '2025-02-25',
    }
    const fetchMock = mockFetchJson({
      ...base,
      ...screens,
      '/api/watchlist/intraday': { body: watchlistIntraday },
      '/api/watchlist/intraday?range=1S': { body: week },
    })
    renderRoute('/lista')
    await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('radio', { name: 'Día' }))

    expect(
      await screen.findByText(/Sesión del martes 4 de mar \(en curso\), en barras de 15 min/),
    ).toBeInTheDocument()
    expect(screen.getByText(/Cambio contra el cierre del lunes 3 de mar/)).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: /^DEMO: recorrido del día, ▲ \+2\.0/ }),
    ).toBeInTheDocument()
    // SPY todavía no tiene barras: su tarjeta lo dice en lugar de la gráfica.
    expect(screen.getByText(/Sin precios intradía todavía/)).toBeInTheDocument()
    expect(screen.queryByRole('table', { name: 'Lista de interés' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'Semana' }))

    expect(
      await screen.findByText(
        /Últimas 5 sesiones, del miércoles 26 de feb al martes 4 de mar \(en curso\)/,
      ),
    ).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /^DEMO: recorrido de la semana/ })).toBeInTheDocument()
    const urls = calls(fetchMock, 'GET').map((c) => c.url)
    expect(urls.filter((u) => u.includes('/watchlist/intraday'))).toEqual([
      expect.stringContaining('range=1D'),
      expect.stringContaining('range=1S'),
    ])
  })

  it('vista Día sin barras explica cuándo llegan', async () => {
    const user = userEvent.setup()
    mockFetchJson({
      ...base,
      ...screens,
      '/api/watchlist/intraday': {
        body: { ...watchlistIntraday, sessions: [], slots: [], updated_at: null, live: false },
      },
    })
    renderRoute('/lista')
    await screen.findByRole('table', { name: 'Lista de interés' })

    await user.click(screen.getByRole('radio', { name: 'Día' }))

    expect(await screen.findByText(/Todavía no hay precios intradía/)).toBeInTheDocument()
  })
})
