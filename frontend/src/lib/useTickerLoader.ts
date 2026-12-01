import { useEffect, useRef, useState } from 'react'

import { sendJson, type LoadResult } from '../api/client'

const CONCURRENCY = 2

export interface TickerLoader {
  /** Tickers que se están descargando ahora. */
  active: string[]
  /** Tickers que no se pudieron cargar, con el motivo. */
  failed: Record<string, string>
  /** Cuántos se intentaron (para la barra de progreso). */
  attempted: number
}

/**
 * Descarga, de dos en dos, los datos de los tickers pendientes (`POST /compare/load/{t}`) y
 * llama a `onLoaded` después de cada uno para volver a pedir la tabla. Cada ticker se intenta
 * una sola vez mientras el componente esté montado, aunque la API lo siga listando.
 */
export function useTickerLoader(pending: readonly string[], onLoaded: () => void): TickerLoader {
  const tried = useRef(new Set<string>())
  const mounted = useRef(true)
  const onLoadedRef = useRef(onLoaded)
  const [active, setActive] = useState<string[]>([])
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [attempted, setAttempted] = useState(0)
  const key = pending.join(',')

  useEffect(() => {
    onLoadedRef.current = onLoaded
  }, [onLoaded])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    const queue = key ? key.split(',').filter((t) => !tried.current.has(t)) : []
    if (queue.length === 0) return
    queue.forEach((t) => tried.current.add(t))
    setAttempted(tried.current.size)
    const worker = async () => {
      for (let t = queue.shift(); t !== undefined && mounted.current; t = queue.shift()) {
        const ticker = t
        setActive((list) => [...list, ticker])
        try {
          const out = await sendJson<LoadResult>(
            'POST',
            `/compare/load/${encodeURIComponent(ticker)}`,
          )
          if (!out.ok) {
            setFailed((f) => ({ ...f, [ticker]: out.error ?? 'sin datos' }))
          }
        } catch (err) {
          setFailed((f) => ({ ...f, [ticker]: err instanceof Error ? err.message : 'error' }))
        }
        setActive((list) => list.filter((x) => x !== ticker))
        onLoadedRef.current()
      }
    }
    void Promise.all(Array.from({ length: CONCURRENCY }, worker))
  }, [key])

  return { active, failed, attempted }
}
