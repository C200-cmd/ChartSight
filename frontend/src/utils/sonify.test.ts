import { describe, expect, it } from 'vitest'
import { frequencyForY } from './sonify'

describe('calibrated Y to frequency', () => {
  it('covers two octaves with equal pitch ratios across equal data intervals', () => {
    const pitches = [-10, -5, 0, 5, 10].map(y => frequencyForY(y, -10, 10))
    expect(pitches[0]).toBe(220)
    expect(pitches[2]).toBe(440)
    expect(pitches[4]).toBe(880)
    pitches.slice(1).forEach((hz, i) => expect(hz / pitches[i]).toBeCloseTo(Math.SQRT2, 12))
  })

  it('centers a constant range and clamps extrapolated values', () => {
    expect(frequencyForY(2.5, 2.5, 2.5)).toBe(440)
    expect(frequencyForY(-1, 0, .001)).toBe(220)
    expect(frequencyForY(1, 0, .001)).toBe(880)
  })
})
