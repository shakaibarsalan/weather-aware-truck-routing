import { useState } from 'react'
import { fieldTime } from '../format'
import type { Place, TripRequest } from '../types'
import { PlaceInput } from './PlaceInput'

const EVERY = [10, 25, 50]
const DAY = 24 * 3600 * 1000

// An example to start from, so that one click shows what the app does.
const DALLAS: Place = { label: 'Dallas, Texas', lat: 32.7763, lon: -96.7969 }
const ATLANTA: Place = { label: 'Atlanta, Georgia', lat: 33.7545, lon: -84.3898 }

interface Props {
  busy: boolean
  errors: Record<string, string>
  onSubmit: (trip: TripRequest) => void
}

export function TripForm({ busy, errors, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(DALLAS)
  const [destination, setDestination] = useState<Place | null>(ATLANTA)
  const [depart, setDepart] = useState(() => fieldTime(nextHour()))
  const [load, setLoad] = useState('42000')
  const [every, setEvery] = useState(25)
  const [rest, setRest] = useState(false)
  const [missing, setMissing] = useState(false)

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    setMissing(!origin || !destination)
    if (origin && destination) {
      onSubmit({ origin, destination, depart, load: Number(load), every, rest })
    }
  }
  const pickOne = 'Pick a place from the list.'

  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <PlaceInput
        label="Origin"
        value={origin}
        onChange={setOrigin}
        error={missing && !origin ? pickOne : errors.origin}
      />
      <PlaceInput
        label="Destination"
        value={destination}
        onChange={setDestination}
        error={missing && !destination ? pickOne : errors.destination}
      />
      <div className="field">
        <label htmlFor="depart">Departure, local time at the origin</label>
        <input
          id="depart"
          type="datetime-local"
          value={depart}
          max={fieldTime(new Date(Date.now() + 13 * DAY))}
          onChange={(event) => setDepart(event.target.value)}
          aria-invalid={Boolean(errors.depart)}
        />
        {errors.depart && <p className="error">{errors.depart}</p>}
      </div>
      <div className="field half">
        <label htmlFor="load">Load weight, lb</label>
        <input
          id="load"
          type="number"
          inputMode="numeric"
          min={0}
          max={80000}
          step={500}
          value={load}
          onChange={(event) => setLoad(event.target.value)}
          aria-invalid={Boolean(errors.load)}
        />
        {errors.load && <p className="error">{errors.load}</p>}
      </div>
      <fieldset className="field half">
        <legend>Check weather every</legend>
        <div className="choices">
          {EVERY.map((miles) => (
            <label key={miles}>
              <input
                type="radio"
                name="every"
                checked={every === miles}
                onChange={() => setEvery(miles)}
              />
              <span>{miles} mi</span>
            </label>
          ))}
        </div>
      </fieldset>
      <label className="check">
        <input type="checkbox" checked={rest} onChange={(event) => setRest(event.target.checked)} />
        Add legal rest stops (30 min after 8 h of driving, 10 h after 11 h)
      </label>
      {errors.__all__ && (
        <p className="error form-error" role="alert">
          {errors.__all__}
        </p>
      )}
      <button type="submit" disabled={busy}>
        {busy ? 'Checking the weather on three routes…' : 'Find the safest route'}
      </button>
    </form>
  )
}

function nextHour(): Date {
  const date = new Date(Date.now() + 3600 * 1000)
  date.setMinutes(0, 0, 0)
  return date
}
