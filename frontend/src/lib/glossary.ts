/** Búsqueda y anclas del glosario (vista /glosario). */
import type { Glossary, GlossaryEntry } from '../api/client'

type Section = Glossary['sections'][number]

/** Minúsculas y sin acentos: "metrica" encuentra "métrica". */
export function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
}

/** Cada palabra de la búsqueda debe aparecer en el nombre, alias, resumen, fórmula o clave. */
export function entryMatches(entry: GlossaryEntry, query: string): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean)
  if (words.length === 0) return true
  const fields = [entry.term, entry.summary, entry.formula ?? '', ...entry.aliases, ...entry.keys]
  const haystack = fields.map(fold)
  return words.every((word) => haystack.some((field) => field.includes(word)))
}

export function filterSections(sections: Section[], query: string): Section[] {
  return sections
    .map((s) => ({ ...s, entries: s.entries.filter((e) => entryMatches(e, query)) }))
    .filter((s) => s.entries.length > 0)
}

/** Clave de la API (ej. `pe`, `revenue`) → entrada que la describe. */
export function indexByKey(glossary: Glossary): Map<string, GlossaryEntry> {
  const index = new Map<string, GlossaryEntry>()
  for (const section of glossary.sections) {
    for (const entry of section.entries) {
      for (const key of entry.keys) index.set(key, entry)
    }
  }
  return index
}

export function sectionAnchor(key: string): string {
  return `seccion-${key}`
}

export function glossaryHref(anchor: string): string {
  return `/glosario#${anchor}`
}
