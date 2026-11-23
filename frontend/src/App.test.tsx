import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { HealthStatus } from './App'
import { mockFetchJson, renderWithQuery } from './test/utils'

describe('HealthStatus', () => {
  it('muestra la API y la base en línea', async () => {
    mockFetchJson({ '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } } })

    renderWithQuery(<HealthStatus />)

    expect(await screen.findByText('✓ en línea')).toBeInTheDocument()
    expect(screen.getByText('✓ conectada')).toBeInTheDocument()
    expect(screen.getByText('0.1.0')).toBeInTheDocument()
  })

  it('muestra la base caída cuando la API responde 503', async () => {
    mockFetchJson({
      '/api/health': {
        status: 503,
        body: { status: 'degraded', database: 'error', version: '0.1.0' },
      },
    })

    renderWithQuery(<HealthStatus />)

    expect(await screen.findByText('⚠ degradada')).toBeInTheDocument()
    expect(screen.getByText('✗ sin conexión')).toBeInTheDocument()
  })

  it('avisa cuando la API no responde', async () => {
    mockFetchJson({ '/api/health': { status: 502, body: {} } })

    renderWithQuery(<HealthStatus />)

    expect(await screen.findByText(/API no disponible: La API respondió 502/)).toBeInTheDocument()
  })
})
