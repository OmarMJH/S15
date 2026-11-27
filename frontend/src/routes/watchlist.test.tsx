import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { glossary, jobs, prices, screenerMeta, summary, watchlist } from '../test/fixtures'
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
