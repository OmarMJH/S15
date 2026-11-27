import { useMemo, type MouseEvent } from 'react'
import { Link } from 'react-router'

import { useGlossary } from '../api/hooks'
import { glossaryHref, indexByKey } from '../lib/glossary'

/** Texto con `código` entre comillas invertidas (tags XBRL, variables). */
export function RichText({ text }: { text: string }) {
  const parts = text.split('`')
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <code key={i} className="rounded bg-surface-2 px-1 font-mono text-[0.85em] break-all">
            {part}
          </code>
        ) : (
          part
        ),
      )}
    </>
  )
}

/**
 * Enlace "?" de un dato de la ficha a su entrada del glosario. `metric` es la clave de la API
 * (ej. `pe`); `entry`, el id de una entrada sin clave (ej. `senales`). Al pasar el cursor
 * muestra el resumen. Si el glosario no cargó o no tiene la clave, no muestra nada.
 */
export function GlossaryLink({ metric, entry }: { metric?: string; entry?: string }) {
  const { data } = useGlossary()
  const index = useMemo(() => (data ? indexByKey(data) : null), [data])
  const found = metric
    ? index?.get(metric)
    : data?.sections.flatMap((s) => s.entries).find((e) => e.id === entry)
  if (!found) return null
  return (
    <Link
      to={glossaryHref(found.id)}
      title={found.summary}
      aria-label={`Qué es ${found.term} y cómo se calcula`}
      onClick={(e: MouseEvent) => {
        e.stopPropagation() // las filas de Ratios abren la historia al hacer clic
      }}
      className="-my-1 ml-0.5 inline-flex rounded-full p-1 align-middle text-ink-muted hover:text-accent focus-visible:text-accent"
    >
      <HelpIcon />
    </Link>
  )
}

/** Círculo con signo de interrogación (sin texto, para no alterar el contenido de la celda). */
export function HelpIcon({ size = 13 }: { size?: number }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width={size}
      height={size}
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
    >
      <circle cx={8} cy={8} r={6.75} />
      <path d="M6.1 6.3a1.95 1.95 0 1 1 2.7 1.8c-.5.2-.8.6-.8 1.1v.3" />
      <circle cx={8} cy={11.6} r={0.9} fill="currentColor" stroke="none" />
    </svg>
  )
}
