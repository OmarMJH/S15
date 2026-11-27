import { useEffect, useId, useState } from 'react'
import { useNavigate } from 'react-router'

import { useSearch } from '../../api/hooks'
import { cx } from '../../lib/cx'

const TICKER = /^[A-Za-z0-9][A-Za-z0-9.-]{0,9}$/

function useDebounced<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => {
      setDebounced(value)
    }, delay)
    return () => {
      clearTimeout(id)
    }
  }, [value, delay])
  return debounced
}

/**
 * Búsqueda por ticker o nombre (patrón combobox de ARIA). Por defecto abre la ficha del ticker
 * elegido; con `onSelect`, se lo pasa a quien la usa (ej. agregar a la lista).
 */
export function TickerSearch({
  autoFocus = false,
  size = 'md',
  onSelect,
  label = 'Buscar empresa por ticker o nombre',
  placeholder = 'Buscar ticker o empresa (ej. AAPL, Microsoft)',
  disabled = false,
}: {
  autoFocus?: boolean
  size?: 'md' | 'lg'
  onSelect?: (ticker: string) => void
  label?: string
  placeholder?: string
  disabled?: boolean
}) {
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const query = useDebounced(text, 250)
  const { data, isFetching } = useSearch(query)
  const navigate = useNavigate()
  const listId = useId()
  const results = text.trim() && data ? data.results : []

  const go = (ticker: string) => {
    setText('')
    setOpen(false)
    setActive(-1)
    if (onSelect) onSelect(ticker.toUpperCase())
    else void navigate(`/empresa/${encodeURIComponent(ticker.toUpperCase())}/resumen`)
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => Math.min(results.length - 1, i + 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => Math.max(-1, i - 1))
    } else if (e.key === 'Escape') {
      setOpen(false)
      setActive(-1)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (active >= 0 && active < results.length) go(results[active].ticker)
      else if (TICKER.test(text.trim())) go(text.trim())
    }
  }

  return (
    <div className="relative w-full">
      <label htmlFor={`${listId}-input`} className="sr-only">
        {label}
      </label>
      <input
        id={`${listId}-input`}
        role="combobox"
        aria-expanded={open && results.length > 0}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${String(active)}` : undefined}
        autoFocus={autoFocus}
        autoComplete="off"
        spellCheck={false}
        value={text}
        disabled={disabled}
        placeholder={placeholder}
        onChange={(e) => {
          setText(e.target.value)
          setOpen(true)
          setActive(-1)
        }}
        onFocus={() => {
          setOpen(true)
        }}
        onBlur={() => {
          setTimeout(() => {
            setOpen(false)
          }, 120)
        }}
        onKeyDown={onKeyDown}
        className={cx(
          'w-full rounded-md border border-line bg-surface text-ink placeholder:text-ink-muted',
          size === 'lg' ? 'px-4 py-3 text-base' : 'px-3 py-1.5 text-sm',
        )}
      />
      {open && text.trim() && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Resultados de búsqueda"
          className="absolute z-20 mt-1 max-h-80 w-full overflow-auto rounded-md border border-line bg-surface py-1 shadow-lg"
        >
          {results.map((r, i) => (
            <li
              key={r.ticker}
              id={`${listId}-${String(i)}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault()
                go(r.ticker)
              }}
              onMouseEnter={() => {
                setActive(i)
              }}
              className={cx(
                'flex cursor-pointer items-baseline gap-2 px-3 py-1.5 text-sm',
                i === active && 'bg-surface-2',
              )}
            >
              <span className="w-16 font-semibold text-ink">{r.ticker}</span>
              <span className="truncate text-ink-2">{r.name ?? '—'}</span>
              {r.exchange && <span className="ml-auto text-xs text-ink-muted">{r.exchange}</span>}
            </li>
          ))}
          {results.length === 0 && !isFetching && (
            <li className="px-3 py-2 text-xs text-ink-muted">
              Sin coincidencias en el catálogo.{' '}
              {TICKER.test(text.trim()) && (
                <>
                  Presiona Enter para {onSelect ? 'usar' : 'abrir'} {text.trim().toUpperCase()}.
                </>
              )}
            </li>
          )}
          {data?.warning && (
            <li className="border-t border-line px-3 py-2 text-xs text-warn">{data.warning}</li>
          )}
        </ul>
      )}
    </div>
  )
}
