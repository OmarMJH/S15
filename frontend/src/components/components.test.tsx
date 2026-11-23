import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { KpiCard, RangeBar, Sparkline } from './indicators'
import { Change, MetricValue } from './values'

const n = (s: string | null) => (s ?? '').replace(/\s/g, ' ')

describe('MetricValue', () => {
  it('muestra el valor con la cifra completa en el tooltip', () => {
    render(<MetricValue value={2_912_700_000_000} format="currency" />)
    const el = screen.getByText('$2.9 T')
    expect(el).toHaveAttribute('title', '$2,912,700,000,000')
  })

  it('muestra N/A con su motivo', () => {
    render(<MetricValue value={null} naReason="EPS ≤ 0" format="multiple" />)
    const el = screen.getByText('N/A')
    expect(el).toHaveAttribute('title', 'N/A: EPS ≤ 0')
    expect(el).toHaveAccessibleName('N/A, EPS ≤ 0')
  })
})

describe('Change', () => {
  it('acompaña el color con flecha y signo', () => {
    const { container } = render(<Change value={-0.019} />)
    expect(n(container.textContent)).toBe('▼ -1.9 %')
    expect(container.firstChild).toHaveClass('text-down')
  })
})

describe('KpiCard', () => {
  it('muestra la etiqueta y el valor formateado', () => {
    render(
      <dl>
        <KpiCard label="P/E (TTM)" metric={{ value: 27.43 }} format="multiple" />
      </dl>,
    )
    expect(screen.getByText('P/E (TTM)')).toBeInTheDocument()
    expect(screen.getByText('27.4x')).toBeInTheDocument()
  })
})

describe('RangeBar', () => {
  it('ubica el precio dentro del rango', () => {
    render(<RangeBar label="Rango 52 semanas" low={100} high={200} value={150} />)
    const meter = screen.getByRole('meter', { name: 'Rango 52 semanas' })
    expect(meter).toHaveAttribute('aria-valuenow', '150')
  })

  it('no se dibuja con un rango inválido', () => {
    const { container } = render(<RangeBar label="x" low={200} high={100} value={150} />)
    expect(container).toBeEmptyDOMElement()
  })
})

describe('Sparkline', () => {
  it('dibuja plana una serie constante con ruido de punto flotante', () => {
    const { container } = render(
      <Sparkline values={[0.4, 0.4000000000000001, 0.39999999999999997]} label="Margen" />,
    )
    const d = container.querySelector('path')?.getAttribute('d') ?? ''
    const ys = [...d.matchAll(/,(-?[\d.]+)/g)].map((m) => Number(m[1]))
    expect(new Set(ys).size).toBe(1)
  })

  it('sin suficientes puntos muestra un guion', () => {
    render(<Sparkline values={[null, 1]} label="x" />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })
})
