/** Utilidades de color para escalas divergentes (mapa de la lista). */

function parseHex(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const full = h.length === 3 ? h.replace(/(.)/g, '$1$1') : h
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as [number, number, number]
}

function toHex(rgb: [number, number, number]): string {
  return `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`
}

export function mix(a: string, b: string, t: number): string {
  const [ca, cb] = [parseHex(a), parseHex(b)]
  return toHex([0, 1, 2].map((i) => ca[i] + (cb[i] - ca[i]) * t) as [number, number, number])
}

/**
 * Color de `value` en una escala divergente simétrica: `neg` en −bound, `mid` (gris) en 0 y
 * `pos` en +bound. Fuera del rango se satura en el extremo.
 */
export function divergingColor(
  value: number,
  bound: number,
  neg: string,
  mid: string,
  pos: string,
): string {
  const t = Math.max(-1, Math.min(1, value / bound))
  return t < 0 ? mix(mid, neg, -t) : mix(mid, pos, t)
}

/** Luminancia relativa (WCAG) de un color hex. */
export function luminance(hex: string): number {
  const channel = (v: number) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }
  const [r, g, b] = parseHex(hex).map(channel)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** Texto legible sobre `background`: el de mayor contraste entre `dark` y `light`. */
export function readableOn(background: string, dark: string, light: string): string {
  const lb = luminance(background)
  const contrast = (c: string) => {
    const lc = luminance(c)
    return (Math.max(lb, lc) + 0.05) / (Math.min(lb, lc) + 0.05)
  }
  return contrast(dark) >= contrast(light) ? dark : light
}
