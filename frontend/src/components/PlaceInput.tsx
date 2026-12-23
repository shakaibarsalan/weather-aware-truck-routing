import { useEffect, useId, useRef, useState } from 'react'
import { findPlaces } from '../api'
import type { Place } from '../types'

interface Props {
  label: string
  value: Place | null
  error?: string
  onChange: (place: Place | null) => void
}

/** A text field that suggests places while you type. */
export function PlaceInput({ label, value, error, onChange }: Props) {
  const id = useId()
  const [text, setText] = useState(value?.label ?? '')
  const [places, setPlaces] = useState<Place[]>([])
  const [active, setActive] = useState(0)
  const [open, setOpen] = useState(false)
  const typed = useRef(false)
  const input = useRef<HTMLInputElement>(null)

  const pick = (place: Place) => {
    typed.current = false
    setText(place.label)
    setPlaces([])
    setOpen(false)
    onChange(place)
  }

  useEffect(() => {
    if (!typed.current || text.trim().length < 2) return setPlaces([])
    const request = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const found = await findPlaces(text, request.signal)
        // Someone who has already moved on to the next field gets the best match.
        if (found[0] && document.activeElement !== input.current) return pick(found[0])
        setPlaces(found)
        setActive(0)
        setOpen(true)
      } catch {
        // Aborted by the next key, or the search is down; the field keeps what was typed.
      }
    }, 180)
    return () => {
      clearTimeout(timer)
      request.abort()
    }
    // A new `pick` on every render is no reason to search again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (!open || !places.length) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const step = event.key === 'ArrowDown' ? 1 : places.length - 1
      setActive((active + step) % places.length)
    } else if (event.key === 'Enter') {
      event.preventDefault()
      pick(places[active]!)
    } else if (event.key === 'Escape') setOpen(false)
  }

  const showing = open && places.length > 0
  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        ref={input}
        role="combobox"
        aria-expanded={showing}
        aria-controls={`${id}-list`}
        aria-activedescendant={showing ? `${id}-${active}` : undefined}
        aria-invalid={Boolean(error)}
        autoComplete="off"
        placeholder="City or address"
        value={text}
        onChange={(event) => {
          typed.current = true
          setText(event.target.value)
          if (value) onChange(null)
        }}
        onKeyDown={onKeyDown}
        onFocus={(event) => event.target.select()}
        onBlur={() => {
          // Leaving the field with suggestions open means the first one was good enough.
          if (showing) pick(places[active]!)
        }}
      />
      {showing && (
        <ul id={`${id}-list`} role="listbox" className="suggestions">
          {places.map((place, i) => (
            <li
              key={place.label}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === active}
              // Before the blur of the input, which would pick the active one.
              onMouseDown={(event) => {
                event.preventDefault()
                pick(place)
              }}
              onMouseEnter={() => setActive(i)}
            >
              {place.label}
            </li>
          ))}
        </ul>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  )
}
