import { useEffect, useRef, useState } from 'react'

import { sendJson, type LoadResult } from '../api/client'

const CONCURRENCY = 2

export interface TickerLoader {
  /** Elementos que se están descargando ahora. */
  active: string[]
  /** Elementos que no se pudieron cargar, con el motivo. */
  failed: Record<string, string>
  /** Cuántos se intentaron (para la barra de progreso). */
  attempted: number
}

/**
 * Descarga, de dos en dos, los elementos pendientes con `load` (que devuelve un motivo si
 * falló) y llama a `onLoaded` después de cada uno para volver a pedir la vista. Cada elemento
 * se intenta una sola vez mientras el componente esté montado, aunque la API lo siga listando.
 */
export function useSequentialLoader(
  pending: readonly string[],
  onLoaded: () => void,
  load: (item: string) => Promise<string | null>,
): TickerLoader {
  const tried = useRef(new Set<string>())
  const mounted = useRef(true)
  const onLoadedRef = useRef(onLoaded)
  const loadRef = useRef(load)
  const [active, setActive] = useState<string[]>([])
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [attempted, setAttempted] = useState(0)
  const key = pending.join(',')

  useEffect(() => {
    onLoadedRef.current = onLoaded
    loadRef.current = load
  }, [onLoaded, load])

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
        const item = t
        setActive((list) => [...list, item])
        let problem: string | null
        try {
          problem = await loadRef.current(item)
        } catch (err) {
          problem = err instanceof Error ? err.message : 'error'
        }
        if (problem) setFailed((f) => ({ ...f, [item]: problem }))
        setActive((list) => list.filter((x) => x !== item))
        onLoadedRef.current()
      }
    }
    void Promise.all(Array.from({ length: CONCURRENCY }, worker))
  }, [key])

  return { active, failed, attempted }
}

async function loadTicker(ticker: string): Promise<string | null> {
  const out = await sendJson<LoadResult>('POST', `/compare/load/${encodeURIComponent(ticker)}`)
  return out.ok ? null : (out.error ?? 'sin datos')
}

/** Precios, fundamentales y snapshot de cada ticker pendiente (`POST /compare/load/{t}`). */
export function useTickerLoader(pending: readonly string[], onLoaded: () => void): TickerLoader {
  return useSequentialLoader(pending, onLoaded, loadTicker)
}
