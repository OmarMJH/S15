import { screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { glossary, ratios, scores, summary } from '../../test/fixtures'
import { mockFetchJson, renderRoute } from '../../test/utils'

vi.mock('../../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/watchlist': { body: { items: [], tags: [] } },
  '/api/companies/DEMO/summary': { body: summary },
  '/api/companies/DEMO/ratios': { body: ratios },
}

describe('scores de calidad en Ratios', () => {
  it('muestra el F-Score con su checklist y la Z con su zona', async () => {
    mockFetchJson({ ...base, '/api/companies/DEMO/scores': { body: scores } })
    renderRoute('/empresa/DEMO/ratios')

    const section = await screen.findByRole('region', { name: 'Scores de calidad' })
    expect(within(section).getByText('Piotroski F-Score · FY2024')).toBeInTheDocument()
    expect(within(section).getByText(/de 8 evaluables/)).toBeInTheDocument()
    expect(within(section).getByText('Intermedio')).toBeInTheDocument()
    expect(within(section).getByText('Cumple:')).toBeInTheDocument()
    expect(within(section).getByText('No cumple:')).toBeInTheDocument()
    expect(within(section).getByText('Sin datos:')).toBeInTheDocument()
    expect(within(section).getByText(/7\.3 % · año anterior 6\.5 %/)).toBeInTheDocument()

    expect(within(section).getByText('4.75')).toBeInTheDocument()
    expect(within(section).getByText('Zona segura')).toBeInTheDocument()
    expect(within(section).getByRole('meter', { name: 'Zona de la Z de Altman' })).toHaveAttribute(
      'aria-valuenow',
      '4.75',
    )
    const components = within(section).getByRole('table', { name: 'Componentes de la Z de Altman' })
    expect(within(components).getByText('0.24')).toBeInTheDocument() // 0.2 × 1.2
    expect(within(components).getByLabelText('N/A, faltan datos')).toBeInTheDocument()
    expect(within(section).getByRole('img', { name: 'F-Score por año fiscal' })).toBeInTheDocument()
    // Los ratios siguen debajo.
    expect(screen.getByText('27.4x')).toBeInTheDocument()
  })

  it('sin fundamentales no muestra la sección', async () => {
    mockFetchJson({
      ...base,
      '/api/companies/DEMO/scores': {
        body: { ...scores, available: false, piotroski: null, altman: null },
      },
    })
    renderRoute('/empresa/DEMO/ratios')

    expect(await screen.findByText('27.4x')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Scores de calidad' })).not.toBeInTheDocument()
  })
})
