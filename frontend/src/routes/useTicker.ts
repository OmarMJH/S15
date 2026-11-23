import { useParams } from 'react-router'

/** Ticker de la ruta `/empresa/:ticker/...`, en mayúsculas. */
export function useTicker(): string {
  const { ticker = '' } = useParams()
  return ticker.toUpperCase()
}
