import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { AlertRules } from '../api/client'
import { alertEvents, alertRules, glossary, portfolio, watchlist } from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/watchlist': { body: watchlist },
  '/api/portfolio': { body: portfolio },
  '/api/alerts/rules': { body: alertRules },
  '/api/alerts/events': { body: alertEvents },
  '/api/alerts/unread': { body: { unread: 1 } },
}

function bodies(fetchMock: ReturnType<typeof mockFetchJson>, method: string, path: string) {
  return fetchMock.mock.calls
    .filter(([url, init]) => url === path && init?.method === method)
    .map(([, init]) => (init?.body ? (JSON.parse(init.body as string) as unknown) : undefined))
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('bandeja de avisos', () => {
  it('muestra los avisos, el contador del menú y los marca como leídos', async () => {
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/alerts/events/read': { body: { unread: 0 } },
    })
    renderRoute('/alertas')

    const inbox = await screen.findByRole('list', { name: 'Avisos' })
    const [first, second] = within(inbox).getAllByRole('listitem')
    expect(within(first).getByText('DEMO cerró en $251.30, arriba de $250.00')).toBeInTheDocument()
    expect(within(first).getByText('Nota: tomar ganancias')).toBeInTheDocument()
    expect(within(first).getByText(/enviado por Telegram/)).toBeInTheDocument()
    expect(within(second).getByRole('link', { name: 'OTRO' })).toHaveAttribute(
      'href',
      '/empresa/OTRO/resumen',
    )
    expect(within(second).queryByRole('button')).not.toBeInTheDocument() // ya leído
    expect(screen.getByText('1 sin leer')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Principal' })
    await waitFor(() => {
      expect(within(nav).getByRole('link', { name: /^Alertas/ })).toHaveTextContent(
        'Alertas: 1 sin leer',
      )
    })

    await userEvent.click(
      within(first).getByRole('button', {
        name: 'Marcar como leído: DEMO cerró en $251.30, arriba de $250.00',
      }),
    )
    await userEvent.click(screen.getByRole('button', { name: 'Marcar todo como leído' }))
    await waitFor(() => {
      expect(bodies(fetchMock, 'POST', '/api/alerts/events/read')).toEqual([{ ids: [11] }, {}])
    })
  })

  it('muestra los 10 más recientes y el resto al pedirlos', async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({
      ...alertEvents.items[1],
      id: 100 + i,
      message: `Aviso ${String(i + 1)}`,
    }))
    mockFetchJson({
      ...base,
      '/api/alerts/events': { body: { unread: 0, total: 12, items: many } },
    })
    renderRoute('/alertas')

    const inbox = await screen.findByRole('list', { name: 'Avisos' })
    expect(within(inbox).getAllByRole('listitem')).toHaveLength(10)
    await userEvent.click(screen.getByRole('button', { name: 'Ver todos (12)' }))
    expect(within(inbox).getAllByRole('listitem')).toHaveLength(12)
    expect(screen.getByText('Aviso 12')).toBeInTheDocument()
  })

  it('sin avisos explica cuándo aparecen', async () => {
    mockFetchJson({
      ...base,
      '/api/alerts/events': { body: { unread: 0, total: 0, items: [] } },
      '/api/alerts/unread': { body: { unread: 0 } },
    })
    renderRoute('/alertas')

    expect(
      await screen.findByText(
        'Todavía no hay avisos. Aparecen aquí cuando una regla empieza a cumplirse.',
      ),
    ).toBeInTheDocument()
  })
})

describe('reglas', () => {
  it('muestra lo que vio cada regla, la pausa y el ajuste por split', async () => {
    mockFetchJson(base)
    renderRoute('/alertas')

    const list = await screen.findByRole('list', { name: 'Reglas' })
    const [price, rsi, score] = within(list)
      .getAllByRole('listitem')
      .filter((li) => li.parentElement === list)
    expect(within(price).getByText('Cierra arriba de $250.00')).toBeInTheDocument()
    expect(within(price).getByText('Se cumple hoy ·')).toBeInTheDocument()
    expect(within(price).getByText(/hoy equivale a \$62\.50/)).toBeInTheDocument()
    expect(within(price).getByText(/Último aviso el/)).toHaveTextContent(
      'Último aviso el 3 dic 2026 (2 en total)',
    )

    expect(within(rsi).getByText('Lista de interés')).toBeInTheDocument()
    expect(within(rsi).getByText(/Revisa 2 tickers/)).toHaveTextContent(
      'Revisa 2 tickers; se cumple hoy en 1:',
    )
    expect(within(rsi).getByRole('link', { name: 'OTRO' })).toBeInTheDocument()
    expect(within(rsi).queryByText(/RSI 14 de 55/)).not.toBeInTheDocument() // no cumple

    expect(within(score).getByText('(en pausa)')).toBeInTheDocument()
    expect(within(score).getByText('En pausa: al reanudarla empieza de cero.')).toBeInTheDocument()
    expect(screen.getByText(/Sin configurar: los avisos quedan solo aquí/)).toBeInTheDocument()
  })

  it('pausa, reanuda y borra', async () => {
    const fetchMock = mockFetchJson({
      ...base,
      'PATCH /api/alerts/rules/1': { body: alertRules.rules[0] },
      'PATCH /api/alerts/rules/3': { body: alertRules.rules[2] },
      'DELETE /api/alerts/rules/2': { status: 204 },
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderRoute('/alertas')

    await userEvent.click(
      await screen.findByRole('button', { name: 'Pausar: DEMO · Cierra arriba de $250.00' }),
    )
    await userEvent.click(
      screen.getByRole('button', {
        name: 'Reanudar: Lista y portafolio · Cambia el F-Score de Piotroski',
      }),
    )
    await userEvent.click(
      screen.getByRole('button', { name: 'Borrar: Lista de interés · RSI 14 abajo de 30' }),
    )

    await waitFor(() => {
      expect(bodies(fetchMock, 'DELETE', '/api/alerts/rules/2')).toHaveLength(1)
    })
    expect(bodies(fetchMock, 'PATCH', '/api/alerts/rules/1')).toEqual([{ active: false }])
    expect(bodies(fetchMock, 'PATCH', '/api/alerts/rules/3')).toEqual([{ active: true }])
  })

  it('sin reglas explica cómo empezar', async () => {
    mockFetchJson({ ...base, '/api/alerts/rules': { body: { ...alertRules, rules: [] } } })
    renderRoute('/alertas')

    expect(await screen.findByText(/Todavía no tienes alertas/)).toBeInTheDocument()
  })
})

describe('nueva alerta', () => {
  it('crea una alerta de precio (solo de un ticker)', async () => {
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/alerts/rules': { status: 201, body: alertRules.rules[0] },
    })
    renderRoute('/alertas')

    const form = await screen.findByRole('form', { name: 'Nueva alerta' })
    const scopes = within(form).getByRole('radiogroup', { name: 'Qué revisa' })
    expect(within(scopes).getByRole('radio', { name: 'Lista' })).toBeDisabled()
    await userEvent.type(within(form).getByLabelText('Ticker'), 'demo')
    await userEvent.type(within(form).getByLabelText('Cierre'), '1,250.50')
    await userEvent.type(within(form).getByLabelText('Nota (opcional)'), 'vender la mitad')
    await userEvent.click(within(form).getByRole('button', { name: 'Crear alerta' }))

    await waitFor(() => {
      expect(bodies(fetchMock, 'POST', '/api/alerts/rules')).toEqual([
        {
          kind: 'price',
          scope: 'ticker',
          ticker: 'DEMO',
          note: 'vender la mitad',
          direction: 'above',
          level: 1250.5,
        },
      ])
    })
    expect(
      await within(form).findByText('Creada: DEMO · Cierra arriba de $250.00.'),
    ).toBeInTheDocument()
  })

  it('crea una alerta de RSI para la lista con el umbral de sobreventa', async () => {
    const fetchMock = mockFetchJson({
      ...base,
      'POST /api/alerts/rules': {
        status: 422,
        body: { detail: 'El umbral del RSI va entre 0 y 100 (por ejemplo 70 o 30)' },
      },
    })
    renderRoute('/alertas')

    const form = await screen.findByRole('form', { name: 'Nueva alerta' })
    await userEvent.click(within(form).getByRole('radio', { name: 'RSI' }))
    await userEvent.click(within(form).getByRole('radio', { name: 'Lista' }))
    expect(within(form).queryByLabelText('Ticker')).not.toBeInTheDocument()
    expect(within(form).getByLabelText('RSI 14')).toHaveValue('70')
    await userEvent.click(within(form).getByRole('radio', { name: 'Abajo de' }))
    expect(within(form).getByLabelText('RSI 14')).toHaveValue('30')
    await userEvent.click(within(form).getByRole('button', { name: 'Crear alerta' }))

    await waitFor(() => {
      expect(bodies(fetchMock, 'POST', '/api/alerts/rules')).toEqual([
        {
          kind: 'rsi',
          scope: 'watchlist',
          ticker: null,
          note: null,
          direction: 'below',
          threshold: 30,
        },
      ])
    })
    expect(await within(form).findByRole('alert')).toHaveTextContent('entre 0 y 100')
  })

  it('llega con el ticker de la ficha', async () => {
    mockFetchJson(base)
    renderRoute('/alertas?ticker=demo')

    const form = await screen.findByRole('form', { name: 'Nueva alerta' })
    expect(within(form).getByLabelText('Ticker')).toHaveValue('DEMO')
  })

  it('cambia la condición de una regla existente', async () => {
    const fetchMock = mockFetchJson({
      ...base,
      'PUT /api/alerts/rules/1': { body: alertRules.rules[0] },
    })
    renderRoute('/alertas')

    await userEvent.click(
      await screen.findByRole('button', { name: 'Cambiar: DEMO · Cierra arriba de $250.00' }),
    )
    const form = screen.getByRole('form', { name: 'Cambiar alerta' })
    const level = within(form).getByLabelText('Cierre')
    expect(level).toHaveValue('250')
    await userEvent.clear(level)
    await userEvent.type(level, '260')
    await userEvent.click(within(form).getByRole('button', { name: 'Guardar cambios' }))

    await waitFor(() => {
      expect(bodies(fetchMock, 'PUT', '/api/alerts/rules/1')).toEqual([
        {
          kind: 'price',
          scope: 'ticker',
          ticker: 'DEMO',
          note: 'tomar ganancias',
          direction: 'above',
          level: 260,
        },
      ])
    })
    await waitFor(() => {
      expect(screen.queryByRole('form', { name: 'Cambiar alerta' })).not.toBeInTheDocument()
    })
  })
})

describe('telegram', () => {
  it('manda un mensaje de prueba cuando está configurado', async () => {
    const configured: AlertRules = { ...alertRules, telegram: { configured: true } }
    const fetchMock = mockFetchJson({
      ...base,
      '/api/alerts/rules': { body: configured },
      'POST /api/alerts/telegram/test': { body: { ok: true, error: null } },
    })
    renderRoute('/alertas')

    await userEvent.click(await screen.findByRole('button', { name: 'Mandar mensaje de prueba' }))

    expect(await screen.findByText('Enviado: revisa tu chat de Telegram.')).toBeInTheDocument()
    expect(bodies(fetchMock, 'POST', '/api/alerts/telegram/test')).toHaveLength(1)
  })
})
