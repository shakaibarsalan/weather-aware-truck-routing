import type { Heatmap, Place, Plan, TripRequest } from './types'

/** Messages from the server: by field name, or under __all__ for the whole form. */
export class ApiError extends Error {
  constructor(readonly fields: Record<string, string>) {
    super(Object.values(fields)[0])
  }
}

async function get<T>(path: string, params: Record<string, string>, signal?: AbortSignal): Promise<T> {
  const answer = await fetch(`/api/${path}?${new URLSearchParams(params)}`, { signal })
  const body = await answer.json().catch(() => null)
  if (!answer.ok || !body) {
    throw new ApiError(body?.errors ?? { __all__: 'The server had a problem. Please try again.' })
  }
  return body as T
}

const point = (place: Place) => `${place.lat},${place.lon}`

const query = (trip: TripRequest) => ({
  origin: point(trip.origin),
  destination: point(trip.destination),
  depart: trip.depart,
  load: String(trip.load),
  every: String(trip.every),
  rest: trip.rest ? 'true' : '',
})

export const getPlan = (trip: TripRequest, signal?: AbortSignal) =>
  get<Plan>('plan', query(trip), signal)

export const getHeatmap = (trip: TripRequest, signal?: AbortSignal) =>
  get<Heatmap>('heatmap', query(trip), signal)

export const findPlaces = async (text: string, signal?: AbortSignal) =>
  (await get<{ places: Place[] }>('places', { q: text }, signal)).places
