import { LEVELS } from '../risk'

interface Props {
  heat: boolean
  onHeat: (visible: boolean) => void
}

export function Legend({ heat, onHeat }: Props) {
  return (
    <div className="legend">
      <ul>
        {LEVELS.map(({ name }, level) => (
          <li key={name}>
            <i className={`dot level-${level}`} />
            {name}
          </li>
        ))}
      </ul>
      <label className="check">
        <input type="checkbox" checked={heat} onChange={(event) => onHeat(event.target.checked)} />
        Heatmap
      </label>
    </div>
  )
}
