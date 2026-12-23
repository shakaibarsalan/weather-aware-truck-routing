import { useEffect, useMemo, useRef, useState } from 'react'
import { clock } from '../format'
import { levelColor } from '../risk'
import type { Plan, RouteOption } from '../types'

const HOURS = 48
const HOURS_PER_SECOND = 4

interface Props {
  plan: Plan
  route: RouteOption
  onHour: (hour: number) => void
}

/** The 48-hour slider. Its track shows the risk the selected truck meets at each hour. */
export function Timeline({ plan, route, onHour }: Props) {
  const [hour, setHour] = useState(0)
  const [playing, setPlaying] = useState(false)
  const current = useRef(0)

  const move = (value: number) => {
    current.current = value
    setHour(value)
    onHour(value)
  }

  useEffect(() => {
    if (!playing) return
    let last = performance.now()
    let frame = requestAnimationFrame(function step(now) {
      const next = current.current + ((now - last) / 1000) * HOURS_PER_SECOND
      last = now
      move(Math.min(next, HOURS))
      if (next < HOURS) frame = requestAnimationFrame(step)
      else setPlaying(false)
    })
    return () => cancelAnimationFrame(frame)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing])

  const track = useMemo(() => riskTrack(plan, route), [plan, route])
  const arrival = (route.arrival - plan.depart) / 3600
  const arrived = hour >= arrival

  return (
    <div className="timeline">
      <button
        type="button"
        className="play"
        aria-label={playing ? 'Pause' : 'Play the forecast'}
        onClick={() => {
          if (!playing && current.current >= HOURS) move(0)
          setPlaying(!playing)
        }}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d={playing ? 'M7 5h4v14H7zM13 5h4v14h-4z' : 'M8 5l11 7-11 7z'} />
        </svg>
      </button>
      <div className="timeline-main">
        <p>
          <strong>{clock(plan.depart + hour * 3600, plan.timezone)}</strong>
          <span>
            {hour < 0.125 ? 'at departure' : `${Math.round(hour)} h after departure`}
            {arrived && `, truck ${route.id} has arrived`}
          </span>
        </p>
        <input
          type="range"
          aria-label="Hours after departure"
          min={0}
          max={HOURS}
          step={0.25}
          value={hour}
          style={{ '--track': track } as React.CSSProperties}
          onChange={(event) => {
            setPlaying(false)
            move(Number(event.target.value))
          }}
        />
        <div className="ticks" aria-hidden="true">
          {[0, 12, 24, 36, 48].map((tick) => (
            <span key={tick}>{tick ? `+${tick} h` : 'Now leaving'}</span>
          ))}
        </div>
      </div>
    </div>
  )
}

/** A gradient with one hard-edged colour per checkpoint, grey after the arrival. */
function riskTrack(plan: Plan, route: RouteOption): string {
  const percent = (unix: number) =>
    Math.min(Math.max(((unix - plan.depart) / 3600 / HOURS) * 100, 0), 100)
  const stops = route.checkpoints.map((c, i, all) => {
    const from = i ? percent((all[i - 1]!.eta + c.eta) / 2) : 0
    const to = percent(i < all.length - 1 ? (c.eta + all[i + 1]!.eta) / 2 : c.eta)
    return `${levelColor(c.level)} ${from.toFixed(2)}% ${to.toFixed(2)}%`
  })
  return `linear-gradient(to right, ${stops.join(', ')}, #c9d1d6 ${percent(route.arrival).toFixed(2)}% 100%)`
}
