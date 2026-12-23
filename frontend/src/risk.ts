import type { Level } from './types'

export const LEVELS: readonly { name: string; color: string }[] = [
  { name: 'Low', color: '#2f9e6e' },
  { name: 'Moderate', color: '#e0b100' },
  { name: 'High', color: '#ee7a14' },
  { name: 'Severe', color: '#cf2430' },
  { name: 'No travel', color: '#54186a' },
]

export const levelName = (level: Level) => LEVELS[level]!.name
export const levelColor = (level: Level) => LEVELS[level]!.color
