import { describe, expect, it } from 'vitest'

import { escapeHtml } from './html'

describe('escapeHtml', () => {
  it('neutraliza etiquetas y atributos', () => {
    expect(escapeHtml('<img src=x onerror="alert(1)">')).toBe(
      '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;',
    )
  })

  it('escapa & y comillas simples', () => {
    expect(escapeHtml("AT&T's")).toBe('AT&amp;T&#39;s')
  })

  it('deja igual el texto normal', () => {
    expect(escapeHtml('NVIDIA CORP · Semiconductors')).toBe('NVIDIA CORP · Semiconductors')
  })
})
