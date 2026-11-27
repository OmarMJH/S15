import { describe, expect, it } from 'vitest'

import { divergingColor, mix, readableOn } from './color'

describe('escala divergente', () => {
  it('gris en cero y extremos saturados', () => {
    expect(divergingColor(0, 0.1, '#ff0000', '#808080', '#0000ff')).toBe('#808080')
    expect(divergingColor(0.1, 0.1, '#ff0000', '#808080', '#0000ff')).toBe('#0000ff')
    expect(divergingColor(-0.5, 0.1, '#ff0000', '#808080', '#0000ff')).toBe('#ff0000')
    expect(divergingColor(0.05, 0.1, '#ff0000', '#808080', '#0000ff')).toBe(
      mix('#808080', '#0000ff', 0.5),
    )
  })

  it('elige el texto con más contraste', () => {
    expect(readableOn('#f0efec', '#0b0b0b', '#ffffff')).toBe('#0b0b0b')
    expect(readableOn('#1a3d6e', '#0b0b0b', '#ffffff')).toBe('#ffffff')
  })
})
