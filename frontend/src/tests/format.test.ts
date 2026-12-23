import { expect, test } from 'vitest'
import { clock, duration, fieldTime, miles } from '../format'

test('durations', () => {
  expect(duration(59 * 60)).toBe('59 min')
  expect(duration(3 * 3600 + 5 * 60 + 20)).toBe('3 h 5 min')
  expect(duration(10 * 3600)).toBe('10 h')
})

test('miles', () => {
  expect(miles(1113.4)).toBe('1,113 mi')
})

test('the clock follows the time zone of the place', () => {
  const noon = Date.UTC(2026, 11, 24, 12) / 1000
  expect(clock(noon, 'America/Chicago').replace(/\s/g, ' ')).toBe('Thu, 6:00 AM CST')
  expect(clock(noon, 'America/Denver').replace(/\s/g, ' ')).toBe('Thu, 5:00 AM MST')
})

test('the value for the date field is local time', () => {
  expect(fieldTime(new Date(2026, 0, 5, 7, 3))).toBe('2026-01-05T07:03')
})
