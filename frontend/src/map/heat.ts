import { LEVELS } from '../risk'
import type { Heatmap, LonLat } from '../types'

const MILES_PER_DEGREE = 69
const WIDTH = 320 // pixels; the graphics card smooths it when the map stretches it
const ALPHA = [0.16, 0.5, 0.64, 0.74, 0.84] // low risk stays faint, so the map remains readable
const SHADES = 256
const HALF_BAND = 0.5 // a class has its full colour in the middle of its band

const mercator = (lat: number) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))
const latitude = (y: number) => (Math.atan(Math.exp(y)) * 360) / Math.PI - 90

/**
 * Draws the risk around the routes for any moment of the forecast.
 *
 * Everything that depends on the place is worked out once. Moving the slider then only
 * mixes two hours per grid cell and four cells per pixel, which takes about a millisecond.
 */
export class HeatField {
  readonly canvas = document.createElement('canvas')
  /** Top left, top right, bottom right, bottom left. */
  readonly corners: [LonLat, LonLat, LonLat, LonLat]

  private readonly context: CanvasRenderingContext2D
  private readonly image: ImageData
  private readonly shades = colorTable()
  private readonly now: Float32Array
  private readonly pixels: Uint32Array // which pixels lie in the corridor
  private readonly cover: Float32Array // how strongly they are painted, 0 to 1
  private readonly corner: Uint16Array // four grid cells for each of those pixels
  private readonly weight: Float32Array // and how much each cell counts

  constructor(private readonly data: Heatmap) {
    const { corridor, reach, step, cells } = data
    const lats = corridor.map(([, lat]) => lat)
    const lons = corridor.map(([lon]) => lon)
    const up = reach / MILES_PER_DEGREE
    const north = Math.max(...lats) + up
    const south = Math.min(...lats) - up
    const across = up / Math.cos((Math.max(...lats.map(Math.abs)) * Math.PI) / 180)
    const west = Math.min(...lons) - across
    const east = Math.max(...lons) + across
    this.corners = [
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ]

    const top = mercator(north)
    const bottom = mercator(south)
    const ratio = (top - bottom) / (((east - west) * Math.PI) / 180)
    const height = Math.min(Math.max(Math.round(WIDTH * ratio), 24), 480)
    this.canvas.width = WIDTH
    this.canvas.height = height
    this.context = this.canvas.getContext('2d')!
    this.image = this.context.createImageData(WIDTH, height)

    const index = new Map(cells.map(([row, column], i) => [`${row}:${column}`, i]))
    const near = nearestDistance(corridor, reach)
    const pixels: number[] = []
    const cover: number[] = []
    const corner: number[] = []
    const weight: number[] = []
    for (let y = 0; y < height; y++) {
      const lat = latitude(top - ((top - bottom) * (y + 0.5)) / height)
      for (let x = 0; x < WIDTH; x++) {
        const lon = west + ((east - west) * (x + 0.5)) / WIDTH
        const strength = fade(near(lon, lat) / reach)
        if (!strength) continue
        const row = Math.floor(lat / step)
        const column = Math.floor(lon / step)
        const v = lat / step - row
        const u = lon / step - column
        const four: [number | undefined, number][] = [
          [index.get(`${row}:${column}`), (1 - u) * (1 - v)],
          [index.get(`${row}:${column + 1}`), u * (1 - v)],
          [index.get(`${row + 1}:${column}`), (1 - u) * v],
          [index.get(`${row + 1}:${column + 1}`), u * v],
        ]
        // Cells beyond the corridor have no forecast; the others share their weight.
        const total = four.reduce((sum, [cell, w]) => sum + (cell === undefined ? 0 : w), 0)
        if (total < 0.05) continue
        pixels.push(y * WIDTH + x)
        cover.push(strength)
        for (const [cell, w] of four) {
          corner.push(cell ?? 0)
          weight.push(cell === undefined ? 0 : w / total)
        }
      }
    }
    this.pixels = Uint32Array.from(pixels)
    this.cover = Float32Array.from(cover)
    this.corner = Uint16Array.from(corner)
    this.weight = Float32Array.from(weight)
    this.now = new Float32Array(cells.length)
  }

  draw(hour: number): void {
    const { cells, hours } = this.data
    const before = Math.min(Math.floor(hour), hours - 1)
    const share = hour - before
    cells.forEach((cell, i) => {
      // The first two entries of a cell are its row and column.
      this.now[i] = cell[before + 2]! * (1 - share) + cell[before + 3]! * share
    })
    const { now, corner, weight, cover, pixels, shades } = this
    const out = this.image.data
    for (let i = 0; i < pixels.length; i++) {
      const k = i * 4
      const score =
        now[corner[k]!]! * weight[k]! +
        now[corner[k + 1]!]! * weight[k + 1]! +
        now[corner[k + 2]!]! * weight[k + 2]! +
        now[corner[k + 3]!]! * weight[k + 3]!
      const level = Math.min(Math.max(score - HALF_BAND, 0), LEVELS.length - 1)
      const shade = Math.round((level / (LEVELS.length - 1)) * (SHADES - 1)) * 4
      const pixel = pixels[i]! * 4
      out[pixel] = shades[shade]!
      out[pixel + 1] = shades[shade + 1]!
      out[pixel + 2] = shades[shade + 2]!
      out[pixel + 3] = shades[shade + 3]! * cover[i]!
    }
    this.context.putImageData(this.image, 0, 0)
  }
}

/** Full strength near the road, gone at the edge of the corridor. */
function fade(share: number): number {
  const rest = Math.min(Math.max((1 - share) / 0.45, 0), 1)
  return rest * rest * (3 - 2 * rest)
}

/** Distance in miles to the nearest corridor point; anything beyond `reach` counts as far away. */
function nearestDistance(corridor: LonLat[], reach: number) {
  const size = reach / MILES_PER_DEGREE
  const buckets = new Map<string, LonLat[]>()
  for (const point of corridor) {
    const key = `${Math.floor(point[0] / size)}:${Math.floor(point[1] / size)}`
    buckets.set(key, [...(buckets.get(key) ?? []), point])
  }
  return (lon: number, lat: number) => {
    const squeeze = Math.cos((lat * Math.PI) / 180)
    const wide = Math.ceil(1 / squeeze)
    const column = Math.floor(lon / size)
    const row = Math.floor(lat / size)
    let best = Infinity
    for (let c = column - wide; c <= column + wide; c++) {
      for (let r = row - 1; r <= row + 1; r++) {
        for (const [x, y] of buckets.get(`${c}:${r}`) ?? []) {
          best = Math.min(best, Math.hypot((x - lon) * squeeze, y - lat))
        }
      }
    }
    return best * MILES_PER_DEGREE
  }
}

/** Colours from low to no travel in even steps, as red, green, blue and alpha bytes. */
function colorTable(): Uint8ClampedArray {
  const table = new Uint8ClampedArray(SHADES * 4)
  const stops = LEVELS.map(({ color }, i) => [
    parseInt(color.slice(1, 3), 16),
    parseInt(color.slice(3, 5), 16),
    parseInt(color.slice(5, 7), 16),
    ALPHA[i]! * 255,
  ])
  for (let i = 0; i < SHADES; i++) {
    const level = (i / (SHADES - 1)) * (stops.length - 1)
    const low = Math.min(Math.floor(level), stops.length - 2)
    for (let channel = 0; channel < 4; channel++) {
      const a = stops[low]![channel]!
      const b = stops[low + 1]![channel]!
      table[i * 4 + channel] = a + (b - a) * (level - low)
    }
  }
  return table
}
