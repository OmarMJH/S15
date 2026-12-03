import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import type { ImportResult, ImportRow, Portfolio } from '../api/client'
import {
  glossary,
  portfolio,
  portfolioAnalysis,
  portfolioDividends,
  transactions,
  watchlist,
} from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

vi.mock('../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/watchlist': { body: watchlist },
  '/api/portfolio': { body: portfolio },
  '/api/portfolio/transactions': { body: transactions },
  '/api/portfolio/analysis': { body: portfolioAnalysis },
  '/api/portfolio/dividends': { body: portfolioDividends },
}

const plain = (text: string) => (content: string) => content.replace(/\s/g, ' ') === text

function bodies(fetchMock: ReturnType<typeof mockFetchJson>, method: string, path: string) {
  return fetchMock.mock.calls
    .filter(([url, init]) => url === path && init?.method === method)
    .map(([, init]) => JSON.parse(init?.body as string) as unknown)
}

describe('posiciones', () => {
  it('muestra totales, posiciones abiertas y cerradas, y los avisos', async () => {
    mockFetchJson(base)
    renderRoute('/portafolio')

    const open = await screen.findByRole('table', { name: 'Posiciones abiertas' })
    const row = within(within(open).getAllByRole('row')[1])
    expect(row.getByRole('link', { name: 'DEMO' })).toHaveAttribute('href', '/empresa/DEMO/resumen')
    expect(row.getByText('$90.20')).toBeInTheDocument()
    expect(row.getByText('▲ +$3,588.00')).toBeInTheDocument()
    expect(row.getByText(plain('75.0 %'))).toBeInTheDocument()

    const closed = screen.getByRole('table', { name: 'Posiciones cerradas' })
    expect(within(closed).getAllByText('▼ -$100.00')).toHaveLength(2) // realizada y total
    expect(screen.getByText('$12,000.00')).toBeInTheDocument()
    expect(screen.getByText('▲ +$4,705.50')).toBeInTheDocument()
    expect(screen.getByLabelText('N/A, menos de un año de historia')).toBeInTheDocument()
    expect(screen.getByText(/superaron el efectivo registrado/)).toBeInTheDocument()
  })

  it('sin transacciones explica cómo empezar', async () => {
    const empty: Portfolio = {
      as_of: null,
      since: null,
      transactions: 0,
      totals: null,
      positions: [],
      closed: [],
      warnings: [],
    }
    mockFetchJson({ ...base, '/api/portfolio': { body: empty } })
    renderRoute('/portafolio')

    expect(await screen.findByText('Tu portafolio está vacío')).toBeInTheDocument()
  })
})

describe('análisis', () => {
  it('compara con SPY y muestra asignación, riesgo y correlaciones', async () => {
    mockFetchJson(base)
    renderRoute('/portafolio/analisis')

    expect(
      await screen.findByRole('img', { name: 'Rendimiento del portafolio y SPY en base 100' }),
    ).toBeInTheDocument()
    const sectors = screen.getByRole('list', { name: 'Asignación por sector' })
    expect(within(sectors).getByText('DEMO, ABC')).toBeInTheDocument()
    expect(within(sectors).getByText(plain('25.0 %'))).toBeInTheDocument()

    const risk = screen.getByRole('table', { name: 'Riesgo del portafolio' })
    expect(within(risk).getByText('Composición de hoy')).toBeInTheDocument()
    expect(within(risk).getByLabelText('N/A, menos de un año de historia')).toBeInTheDocument()
    expect(screen.getByText(/Con menos de un año de precios: ABC/)).toBeInTheDocument()

    const matrix = screen.getByRole('table', { name: 'Correlación entre posiciones' })
    expect(within(matrix).getAllByText('0.42')).toHaveLength(2)
  })

  it('sin posiciones abiertas oculta la composición y la matriz', async () => {
    mockFetchJson({
      ...base,
      '/api/portfolio/analysis': {
        body: {
          ...portfolioAnalysis,
          risk: { ...portfolioAnalysis.risk, current: null },
          correlations: null,
        },
      },
    })
    renderRoute('/portafolio/analisis')

    expect(await screen.findByText(/al menos dos posiciones abiertas/)).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: /Composición de hoy/ })).toBeNull()
  })

  it('con el portafolio vacío explica cómo empezar', async () => {
    mockFetchJson({ ...base, '/api/portfolio/analysis': { body: null } })
    renderRoute('/portafolio/analisis')

    expect(await screen.findByText('Tu portafolio está vacío')).toBeInTheDocument()
  })
})

describe('dividendos', () => {
  it('muestra proyección y próximos, corrige un monto y restaura otro', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/portfolio/transactions': { status: 201, body: transactions[0] },
      'DELETE /api/portfolio/transactions/9': { status: 204, body: undefined },
    })
    renderRoute('/portafolio/dividendos')

    expect(await screen.findByText('$5.00 al mes en promedio')).toBeInTheDocument()
    expect(screen.getByText('$18.00')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Corregir dividendo de DEMO/ }))
    const input = screen.getByRole('textbox', { name: /Monto recibido de DEMO/ })
    expect(input).toHaveValue('6')
    await user.clear(input)
    await user.type(input, '5.40')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))
    await waitFor(() => {
      expect(bodies(fetchMock, 'POST', '/api/portfolio/transactions')).toEqual([
        { type: 'dividend', date: '2024-11-04', ticker: 'DEMO', amount: '5.40', fees: '0' },
      ])
    })

    await user.click(screen.getByRole('button', { name: /Restaurar el dividendo/ }))
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([url, init]) => url === '/api/portfolio/transactions/9' && init?.method === 'DELETE',
        ),
      ).toBe(true)
    })
  })
})

describe('transacciones', () => {
  it('lista con el ajuste por split y el aviso de precio', async () => {
    mockFetchJson(base)
    renderRoute('/portafolio/transacciones')

    const table = await screen.findByRole('table', { name: 'Transacciones del portafolio' })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(4)
    expect(within(rows[2]).getByText('= 100 de hoy')).toBeInTheDocument()
    expect(within(rows[2]).getByText(/no está en el rango de ese día/)).toBeInTheDocument()
    expect(within(rows[1]).getByText('▲ +$1,192.00')).toBeInTheDocument()
  })

  it('agrega una compra con números exactos y deja listo el formulario para otra', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/portfolio/transactions': { status: 201, body: transactions[1] },
    })
    renderRoute('/portafolio/transacciones')

    const form = within(await screen.findByRole('form', { name: 'Nueva transacción' }))
    await user.type(form.getByLabelText('Ticker'), 'demo')
    await user.type(form.getByLabelText('Cantidad'), '10')
    await user.type(form.getByLabelText('Precio por acción'), '1,5')
    await user.click(form.getByRole('button', { name: 'Agregar' }))
    expect(form.getByRole('alert')).toHaveTextContent('punto decimal')

    await user.clear(form.getByLabelText('Precio por acción'))
    await user.type(form.getByLabelText('Precio por acción'), '$1,900.10')
    await user.type(form.getByLabelText('Comisión (opcional)'), '1.5')
    expect(form.getByText(/Pagas \$19,002.50/)).toBeInTheDocument()
    await user.click(form.getByRole('button', { name: 'Agregar' }))

    expect(await form.findByText('Guardada: Compra de 10 DEMO.')).toBeInTheDocument()
    const [sent] = bodies(fetchMock, 'POST', '/api/portfolio/transactions')
    expect(sent).toMatchObject({
      type: 'buy',
      ticker: 'DEMO',
      quantity: '10',
      price: '1900.10',
      fees: '1.5',
      notes: null,
    })
    expect(form.getByLabelText('Ticker')).toHaveValue('')
  })

  it('un depósito solo pide el monto', async () => {
    const user = userEvent.setup()
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/portfolio/transactions': { status: 201, body: transactions[2] },
    })
    renderRoute('/portafolio/transacciones')

    const form = within(await screen.findByRole('form', { name: 'Nueva transacción' }))
    await user.click(form.getByRole('radio', { name: 'Depósito' }))
    expect(form.queryByLabelText('Ticker')).not.toBeInTheDocument()
    await user.type(form.getByLabelText('Monto'), '5,000')
    await user.click(form.getByRole('button', { name: 'Agregar' }))

    expect(await form.findByText('Guardada: Depósito por $5,000.00.')).toBeInTheDocument()
    expect(bodies(fetchMock, 'POST', '/api/portfolio/transactions')[0]).toMatchObject({
      type: 'deposit',
      ticker: null,
      amount: '5000',
      fees: '0',
    })
  })

  it('corrige y muestra el error si una venta queda descubierta al borrar', async () => {
    const user = userEvent.setup()
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const fetchMock = mockFetchJson({
      ...base,
      'PUT /api/portfolio/transactions/2': { body: transactions[1] },
      'DELETE /api/portfolio/transactions/2': {
        status: 409,
        body: { detail: 'No se puede borrar. La venta de 40 DEMO excede la posición' },
      },
    })
    renderRoute('/portafolio/transacciones')

    await user.click(await screen.findByRole('button', { name: /Editar Compra DEMO/ }))
    const form = within(screen.getByRole('form', { name: 'Corregir transacción' }))
    expect(form.getByLabelText('Precio por acción')).toHaveValue('900.5')
    await user.clear(form.getByLabelText('Precio por acción'))
    await user.type(form.getByLabelText('Precio por acción'), '860')
    await user.click(form.getByRole('button', { name: 'Guardar cambios' }))
    expect(await screen.findByRole('form', { name: 'Nueva transacción' })).toBeInTheDocument()
    expect(bodies(fetchMock, 'PUT', '/api/portfolio/transactions/2')[0]).toMatchObject({
      price: '860',
      quantity: '10',
    })

    await user.click(screen.getByRole('button', { name: /Borrar Compra DEMO/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('No se puede borrar')
  })
})

describe('importar CSV', () => {
  const row: ImportRow = {
    line: 2,
    status: 'new',
    error: null,
    type: 'buy',
    date: '2024-05-01',
    ticker: 'DEMO',
    quantity: 10,
    price: 900.5,
    fees: 0,
    amount: null,
    notes: null,
  }
  const result = (over: Partial<ImportResult>): ImportResult => ({
    rows: [row],
    new: 1,
    duplicates: 0,
    errors: 0,
    imported: 0,
    pending_tickers: [],
    ...over,
  })
  const csv = 'fecha,tipo,ticker,cantidad,precio\n2024-05-01,compra,DEMO,10,900.5\n'

  async function choose(user: ReturnType<typeof userEvent.setup>) {
    renderRoute('/portafolio/transacciones')
    await user.click(await screen.findByRole('button', { name: 'Importar CSV' }))
    await user.upload(screen.getByLabelText('Archivo CSV'), new File([csv], 'mis.csv'))
  }

  it('descarga los precios pendientes, revisa e importa', async () => {
    const user = userEvent.setup()
    let loaded = false
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/portfolio/import/preview': {
        respond: () => result({ pending_tickers: loaded ? [] : ['DEMO'] }),
      },
      'POST /api/compare/load/DEMO': {
        respond: () => {
          loaded = true
          return { ticker: 'DEMO', ok: true, error: null, warnings: [] }
        },
      },
      'POST /api/portfolio/import': { body: result({ imported: 1 }) },
    })
    await choose(user)

    const button = await screen.findByRole('button', { name: 'Importar 1 transacción' })
    await waitFor(() => {
      expect(button).toBeEnabled()
    })
    await user.click(button)

    expect(await screen.findByRole('status', { name: '' })).toBeInTheDocument()
    expect(await screen.findByText(/1 transacción importada de mis.csv/)).toBeInTheDocument()
    expect(bodies(fetchMock, 'POST', '/api/portfolio/import')).toEqual([{ csv }])
  })

  it('con errores los muestra primero y no deja importar', async () => {
    const user = userEvent.setup()
    mockFetchJson({
      ...base,
      'POST /api/portfolio/import/preview': {
        body: result({
          rows: [
            row,
            { ...row, line: 3, status: 'duplicate' },
            { ...row, line: 4, status: 'error', error: 'Falta el precio', price: null },
          ],
          duplicates: 1,
          errors: 1,
        }),
      },
    })
    await choose(user)

    const table = await screen.findByRole('table', { name: 'Renglones del archivo' })
    const first = within(table).getAllByRole('row')[1]
    expect(within(first).getByText(/Falta el precio/)).toBeInTheDocument()
    expect(screen.getByText(/1 renglón con error/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Importar 1 transacción' })).toBeDisabled()
  })
})
