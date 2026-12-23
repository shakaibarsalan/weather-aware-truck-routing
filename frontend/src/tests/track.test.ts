import { expect, test } from 'vitest'
import { truckAt } from '../map/track'
import type { RouteOption } from '../types'

const track: RouteOption['track'] = [
  [0, -100, 40],
  [3600, -99, 40],
  [40000, -98.98, 40], // a night's rest
  [43600, -98, 41],
]

test('the truck moves between two known points', () => {
  expect(truckAt(track, 0)).toEqual([-100, 40])
  expect(truckAt(track, 1800)).toEqual([-99.5, 40])
  expect(truckAt(track, 41800)[1]).toBeCloseTo(40.5)
})

test('it hardly moves while the driver rests', () => {
  const [lon] = truckAt(track, 20000)
  expect(lon).toBeGreaterThan(-99.001)
  expect(lon).toBeLessThan(-98.979)
})

test('it stays at the destination after the arrival', () => {
  expect(truckAt(track, 48 * 3600)).toEqual([-98, 41])
})
