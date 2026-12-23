import { clock, duration, miles } from '../format'
import { LEVELS } from '../risk'
import type { RouteOption } from '../types'

interface Props {
  route: RouteOption
  recommended: boolean
  selected: boolean
  onSelect: () => void
}

export function RouteCard({ route, recommended, selected, onSelect }: Props) {
  const risky = route.miles_by_level
    .map((value, level) => ({ value, level }))
    .filter(({ value, level }) => level > 0 && value > 0)
    .reverse()
  const rest = route.checkpoints.reduce((total, c) => total + c.rest, 0)
  return (
    <button type="button" className="route-card" aria-pressed={selected} onClick={onSelect}>
      <span className="route-top">
        <span className="badge">{route.id}</span>
        <span className="route-name">{route.name}</span>
        {recommended && <span className="tag">Recommended</span>}
        {!route.drivable && <span className="tag tag-closed">No travel</span>}
      </span>
      <span className="route-facts">
        <strong>{duration(route.driving_seconds)}</strong> driving, {miles(route.miles)}
        <br />
        Arrives {clock(route.arrival, route.checkpoints.at(-1)!.timezone)}
        {rest > 0 && `, with ${duration(rest)} of rest`}
      </span>
      <span className="risk-bar" aria-hidden="true">
        {route.miles_by_level.map(
          (value, level) =>
            value > 0 && <i key={level} className={`level-${level}`} style={{ flexGrow: value }} />,
        )}
      </span>
      <span className="route-risk">
        {risky.length
          ? risky.map(({ value, level }) => (
              <span key={level}>
                <i className={`dot level-${level}`} />
                {miles(value)} {LEVELS[level]!.name.toLowerCase()}
              </span>
            ))
          : 'Low risk all the way'}
        <span className="average">average risk {route.average_risk.toFixed(2)} of 4</span>
      </span>
    </button>
  )
}
