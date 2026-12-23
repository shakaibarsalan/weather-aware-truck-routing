export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  const hours = Math.floor(minutes / 60)
  if (!hours) return `${minutes} min`
  return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`
}

export const miles = (value: number) => `${Math.round(value).toLocaleString('en-US')} mi`

/** A moment as the clock on the wall shows it in the given time zone. */
export function clock(unix: number, timeZone: string, withZone = true): string {
  return new Intl.DateTimeFormat('en-US', {
    weekday: 'short',
    hour: 'numeric',
    minute: '2-digit',
    timeZone,
    timeZoneName: withZone ? 'short' : undefined,
  }).format(unix * 1000)
}

/** The value a datetime-local field expects, in the browser's own time zone. */
export function fieldTime(date: Date): string {
  const two = (n: number) => String(n).padStart(2, '0')
  const day = `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`
  return `${day}T${two(date.getHours())}:${two(date.getMinutes())}`
}
