import { describe, expect, it } from 'vitest'

import { barDateFor } from './chartEvents'

describe('barDateFor', () => {
  const weekly = ['2025-01-03', '2025-01-10', '2025-01-17']

  it('ubica el evento en la vela de su periodo', () => {
    expect(barDateFor(weekly, '2025-01-08')).toBe('2025-01-10')
    expect(barDateFor(weekly, '2025-01-10')).toBe('2025-01-10')
    expect(barDateFor(weekly, '2024-12-30')).toBe('2025-01-03')
  })

  it('un evento después de la última vela no se dibuja', () => {
    expect(barDateFor(weekly, '2025-01-20')).toBeNull()
    expect(barDateFor([], '2025-01-20')).toBeNull()
  })
})
