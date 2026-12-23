import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, getHeatmap, getPlan } from './api'
import { CheckpointTable } from './components/CheckpointTable'
import { Legend } from './components/Legend'
import { RouteCard } from './components/RouteCard'
import { Timeline } from './components/Timeline'
import { TripForm } from './components/TripForm'
import { TripMap } from './map/TripMap'
import type { Plan, TripRequest } from './types'

export function App() {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<TripMap | null>(null)
  const request = useRef<AbortController | null>(null)
  const [result, setResult] = useState<{ plan: Plan; run: number } | null>(null)
  const [selected, setSelected] = useState('A')
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [heat, setHeat] = useState(true)
  const [heatProblem, setHeatProblem] = useState('')

  useEffect(() => {
    const tripMap = new TripMap(container.current!)
    tripMap.onSelect = setSelected
    map.current = tripMap
    return () => tripMap.destroy()
  }, [])

  const plan = result?.plan
  useEffect(() => {
    if (plan) void map.current?.select(selected, plan)
  }, [selected, plan])

  const submit = async (trip: TripRequest) => {
    request.current?.abort()
    const { signal } = (request.current = new AbortController())
    setBusy(true)
    setErrors({})
    setHeatProblem('')
    try {
      const next = await getPlan(trip, signal)
      void map.current?.showPlan(next)
      setSelected('A')
      setResult((last) => ({ plan: next, run: (last?.run ?? 0) + 1 }))
    } catch (problem) {
      if (signal.aborted) return
      const unreachable = { __all__: "The server can't be reached. Please try again." }
      setErrors(problem instanceof ApiError ? problem.fields : unreachable)
      // The routes of the last trip don't belong to what the form says now.
      setResult(null)
      void map.current?.removePlan()
      return
    } finally {
      if (!signal.aborted) setBusy(false)
    }
    // The heatmap comes second, so that the routes don't have to wait for it.
    try {
      const data = await getHeatmap(trip, signal)
      if (!signal.aborted) await map.current?.showHeat(data)
    } catch (problem) {
      if (!signal.aborted) setHeatProblem(problem instanceof ApiError ? problem.message : 'The heatmap is missing.')
    }
  }

  const focus = useCallback((index: number) => map.current?.focus(index), [])
  const moveTo = useCallback((hour: number) => map.current?.showHour(hour), [])
  const route = plan?.routes.find(({ id }) => id === selected)
  const severe = plan?.routes.some((r) => r.id === plan.recommended && r.miles_by_level[3]! > 0)

  return (
    <div className="app">
      <aside className="panel">
        <header>
          <img src="/icon.svg" alt="" width="34" height="34" />
          <h1>Weather-Aware Truck Routing</h1>
        </header>
        <TripForm busy={busy} errors={errors} onSubmit={submit} />
        {plan && route && (
          <>
            <section
              className={`advice ${plan.recommended ? (severe ? 'advice-care' : '') : 'advice-stop'}`}
              aria-live="polite"
            >
              <h2>
                {plan.recommended
                  ? `Take route ${plan.recommended}${severe ? ', with care' : ''}`
                  : "Don't leave at this time"}
              </h2>
              <p>{plan.reason}</p>
            </section>
            <section className="routes" aria-label="Route options">
              {plan.routes.map((option) => (
                <RouteCard
                  key={option.id}
                  route={option}
                  recommended={option.id === plan.recommended}
                  selected={option.id === selected}
                  onSelect={() => setSelected(option.id)}
                />
              ))}
              {!route.truck_profile && (
                <p className="note">
                  Trips this long use a general road profile. Check weight and height limits before
                  you leave.
                </p>
              )}
            </section>
            <CheckpointTable route={route} onFocus={focus} />
          </>
        )}
      </aside>
      <main className="stage">
        <div ref={container} className="map" />
        {plan && route && (
          <>
            <Legend
              heat={heat}
              onHeat={(visible) => {
                setHeat(visible)
                map.current?.toggleHeat(visible)
              }}
            />
            {heatProblem && <p className="heat-problem">{heatProblem}</p>}
            <Timeline key={result.run} plan={plan} route={route} onHour={moveTo} />
          </>
        )}
      </main>
    </div>
  )
}
