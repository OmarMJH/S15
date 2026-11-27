import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router'

import type { Glossary as GlossaryData, GlossaryEntry } from '../api/client'
import { useGlossary } from '../api/hooks'
import { HelpIcon, RichText } from '../components/glossary'
import { ErrorState, Loading } from '../components/ui'
import { cx } from '../lib/cx'
import { filterSections, glossaryHref, sectionAnchor } from '../lib/glossary'

type Section = GlossaryData['sections'][number]

export function Glossary() {
  const { data, error, isPending } = useGlossary()
  const [query, setQuery] = useState('')
  const { hash } = useLocation()
  const target = decodeURIComponent(hash.slice(1))

  const sections = useMemo(() => (data ? filterSections(data.sections, query) : []), [data, query])
  const total = data?.sections.reduce((n, s) => n + s.entries.length, 0) ?? 0
  const shown = sections.reduce((n, s) => n + s.entries.length, 0)

  // El router no baja solo al ancla: hay que esperar a que el glosario se pinte.
  useEffect(() => {
    if (data && target) document.getElementById(target)?.scrollIntoView({ block: 'start' })
  }, [data, target])

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="text-xl font-semibold text-ink">Glosario</h1>
        <p className="max-w-3xl text-sm text-ink-2">
          Qué mide cada dato del análisis y cómo lo calcula S15. En la ficha, el ícono{' '}
          <span className="inline-flex align-middle text-ink-muted">
            <HelpIcon />
          </span>
          <span className="sr-only">de ayuda</span> junto a cada métrica trae a su entrada.
        </p>
      </header>

      {isPending ? (
        <Loading label="Cargando glosario…" />
      ) : error ? (
        <ErrorState error={error} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[13rem_minmax(0,1fr)]">
          <aside className="space-y-3 lg:sticky lg:top-16 lg:self-start">
            <div>
              <label htmlFor="glossary-search" className="text-xs text-ink-2">
                Buscar
              </label>
              <input
                id="glossary-search"
                type="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                }}
                placeholder="P/E, beta, FCF…"
                className="mt-1 w-full rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
              />
              <p className="mt-1 text-xs text-ink-muted" aria-live="polite">
                {query.trim()
                  ? `${String(shown)} de ${String(total)} entradas`
                  : `${String(total)} entradas`}
              </p>
            </div>
            <nav aria-label="Secciones del glosario">
              <ul className="flex flex-wrap gap-1 lg:flex-col lg:gap-0">
                {sections.map((s) => (
                  <li key={s.key}>
                    <Link
                      to={glossaryHref(sectionAnchor(s.key))}
                      className={cx(
                        'flex justify-between gap-2 rounded px-2 py-1 text-xs lg:text-sm',
                        target === sectionAnchor(s.key)
                          ? 'bg-surface-2 text-ink'
                          : 'text-ink-2 hover:bg-surface-2/60 hover:text-ink',
                        'max-lg:border max-lg:border-line',
                      )}
                    >
                      <span>{s.label}</span>
                      <span className="text-ink-muted">{s.entries.length}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          </aside>

          <div className="min-w-0 space-y-4">
            {sections.length === 0 ? (
              <p className="rounded-lg border border-line bg-surface p-4 text-sm text-ink-2">
                Sin resultados para «{query.trim()}». Prueba con otro nombre, como «utilidad» o
                «margen».
              </p>
            ) : (
              sections.map((s) => <GlossarySection key={s.key} section={s} target={target} />)
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function GlossarySection({ section, target }: { section: Section; target: string }) {
  return (
    <section
      id={sectionAnchor(section.key)}
      aria-labelledby={`${sectionAnchor(section.key)}-titulo`}
      className="scroll-mt-36 sm:scroll-mt-16 rounded-lg border border-line bg-surface p-4"
    >
      <header className="mb-2 space-y-1">
        <h2
          id={`${sectionAnchor(section.key)}-titulo`}
          className="text-base font-semibold text-ink"
        >
          {section.label}
        </h2>
        <p className="text-xs text-ink-muted">Aparece en: {section.where.join(' · ')}</p>
        {section.intro && (
          <p className="max-w-3xl text-sm text-ink-2">
            <RichText text={section.intro} />
          </p>
        )}
      </header>
      <div className="divide-y divide-line">
        {section.entries.map((e) => (
          <Entry key={e.id} entry={e} active={target === e.id} />
        ))}
      </div>
    </section>
  )
}

function Entry({ entry, active }: { entry: GlossaryEntry; active: boolean }) {
  return (
    <article
      id={entry.id}
      aria-labelledby={`${entry.id}-titulo`}
      className={cx(
        '-mx-2 scroll-mt-36 sm:scroll-mt-16 rounded-md px-2 py-3 transition-colors',
        active && 'bg-accent/10 ring-1 ring-accent/40',
      )}
    >
      <h3 id={`${entry.id}-titulo`} className="text-sm font-semibold text-ink">
        <Link to={glossaryHref(entry.id)} className="hover:underline">
          {entry.term}
        </Link>
      </h3>
      {entry.aliases.length > 0 && (
        <p className="text-xs text-ink-muted">También: {entry.aliases.join(', ')}</p>
      )}
      <div className="mt-1.5 max-w-3xl space-y-2 text-sm text-ink">
        <p>
          <RichText text={entry.summary} />
        </p>
        {entry.formula && (
          <p>
            <span className="sr-only">Fórmula: </span>
            <code className="block rounded-md bg-surface-2 px-3 py-2 font-mono text-[13px] leading-relaxed whitespace-pre-wrap text-ink">
              {entry.formula}
            </code>
          </p>
        )}
        {entry.details && (
          <Field label="Cómo lo calcula S15">
            <RichText text={entry.details} />
          </Field>
        )}
        {entry.reading && (
          <Field label="Cómo se lee">
            <RichText text={entry.reading} />
          </Field>
        )}
        {entry.na.length > 0 && (
          <div>
            <p className="text-xs font-medium text-ink-2">Sale N/A si</p>
            <ul className="mt-0.5 list-disc space-y-0.5 pl-5 text-ink-2">
              {entry.na.map((reason) => (
                <li key={reason}>
                  <RichText text={reason} />
                </li>
              ))}
            </ul>
          </div>
        )}
        {entry.xbrl_tags.length > 0 && (
          <Field label="Tags XBRL, en orden de prioridad">
            <Tags tags={entry.xbrl_tags} />
            {entry.xbrl_sum_of.length > 0 && (
              <>
                <span className="mt-1 block text-xs text-ink-muted">
                  Si no hay ninguno, suma de:
                </span>
                <Tags tags={entry.xbrl_sum_of} />
              </>
            )}
          </Field>
        )}
      </div>
    </article>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-xs font-medium text-ink-2">{label}</p>
      <div className="text-ink-2">{children}</div>
    </div>
  )
}

function Tags({ tags }: { tags: string[] }) {
  return (
    <ol className="mt-0.5 flex flex-wrap gap-1">
      {tags.map((tag, i) => (
        <li key={tag}>
          <code className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-[12px] break-all text-ink">
            <span className="text-ink-muted">{i + 1}.</span> {tag}
          </code>
        </li>
      ))}
    </ol>
  )
}
