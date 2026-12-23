import type { LonLat, RouteOption } from '../types'

/** Where the truck is a given time after departure; it stays at the destination once there. */
export function truckAt(track: RouteOption['track'], seconds: number): LonLat {
  let low = 0
  let high = track.length - 1
  if (seconds >= track[high]![0]) return [track[high]![1], track[high]![2]]
  while (high - low > 1) {
    const middle = (low + high) >> 1
    if (track[middle]![0] <= seconds) low = middle
    else high = middle
  }
  const [t0, lon0, lat0] = track[low]!
  const [t1, lon1, lat1] = track[high]!
  const share = t1 > t0 ? Math.max(0, (seconds - t0) / (t1 - t0)) : 0
  return [lon0 + (lon1 - lon0) * share, lat0 + (lat1 - lat0) * share]
}
