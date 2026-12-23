export type LonLat = [number, number]

/** 0 low, 1 moderate, 2 high, 3 severe, 4 no travel. */
export type Level = 0 | 1 | 2 | 3 | 4

export interface Place {
  label: string
  lat: number
  lon: number
}

export interface TripRequest {
  origin: Place
  destination: Place
  depart: string // wall-clock time at the origin, e.g. 2026-12-24T08:00
  load: number // lb
  every: number // miles between checkpoints
  rest: boolean
}

export interface Checkpoint {
  mile: number
  at: LonLat
  eta: number // Unix time in seconds
  timezone: string
  rest: number // seconds the truck stood still since the checkpoint before
  level: Level
  cause: 'wind' | 'rain' | 'snow'
  wind: number
  gust: number
  rain: number
  snow: number
}

export interface RouteOption {
  id: string
  name: string
  truck_profile: boolean
  miles: number
  driving_seconds: number
  arrival: number
  drivable: boolean
  average_risk: number
  miles_by_level: number[]
  checkpoints: Checkpoint[]
  stretches: { level: Level; line: LonLat[] }[]
  track: [seconds: number, lon: number, lat: number][]
}

export interface Plan {
  recommended: string | null
  reason: string
  depart: number
  timezone: string
  routes: RouteOption[]
}

export interface Heatmap {
  start: number
  hours: number
  reach: number // miles to each side of the routes
  step: number // degrees
  corridor: LonLat[]
  cells: number[][] // row, column, then one score per hour
}
