import { describe, expect, it } from 'vitest'

import { intervalLabel, runSummary } from './jobs'

describe('runSummary', () => {
  it('solo lo que no es cero, en orden fijo', () => {
    expect(runSummary({ fresh: 3, updated: 2, failed: 0, snapshots: 5 })).toBe(
      '2 actualizados · 3 al día',
    )
    expect(runSummary({ not_configured: 1 })).toBe('1 sin configurar')
    expect(runSummary({})).toBe('')
  })
})

describe('intervalLabel', () => {
  it('nombra cada intervalo', () => {
    expect([15, 30, 60, 120, 0].map(intervalLabel)).toEqual([
      'Cada 15 min',
      'Cada 30 min',
      'Cada hora',
      'Cada 2 horas',
      'Solo al cierre',
    ])
  })
})
