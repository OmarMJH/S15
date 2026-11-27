import { describe, expect, it } from 'vitest'

import { runSummary } from './jobs'

describe('runSummary', () => {
  it('solo lo que no es cero, en orden fijo', () => {
    expect(runSummary({ fresh: 3, updated: 2, failed: 0, snapshots: 5 })).toBe(
      '2 actualizados · 3 al día',
    )
    expect(runSummary({ not_configured: 1 })).toBe('1 sin configurar')
    expect(runSummary({})).toBe('')
  })
})
