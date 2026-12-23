import { Fragment, memo } from 'react'
import { clock, duration } from '../format'
import { levelName } from '../risk'
import type { RouteOption } from '../types'

interface Props {
  route: RouteOption
  onFocus: (index: number) => void
}

/** Every checkpoint of the selected route. Memoised, because a long trip has hundreds. */
export const CheckpointTable = memo(function CheckpointTable({ route, onFocus }: Props) {
  return (
    <section className="checkpoints">
      <h2>
        Checkpoints on route {route.id} <span>{route.checkpoints.length}</span>
      </h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Mile</th>
            <th scope="col">Arrives</th>
            <th scope="col">Wind mph</th>
            <th scope="col">Rain in/hr</th>
            <th scope="col">Snow in/hr</th>
            <th scope="col">Risk</th>
          </tr>
        </thead>
        <tbody>
          {route.checkpoints.map((c, index) => {
            const mark = (cause: string) => (c.level && c.cause === cause ? 'cause' : undefined)
            return (
              <Fragment key={c.mile}>
                {c.rest > 0 && (
                  <tr className="rest">
                    <td colSpan={6}>{duration(c.rest)} of rest</td>
                  </tr>
                )}
                <tr onClick={() => onFocus(index)}>
                  <td>
                    <button type="button">{Math.round(c.mile)}</button>
                  </td>
                  <td className="time">{clock(c.eta, c.timezone)}</td>
                  <td className={mark('wind')}>{c.wind}</td>
                  <td className={mark('rain')}>{c.rain.toFixed(2)}</td>
                  <td className={mark('snow')}>{c.snow.toFixed(1)}</td>
                  <td>
                    <span className={`pill level-${c.level}`}>{levelName(c.level)}</span>
                  </td>
                </tr>
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </section>
  )
})
