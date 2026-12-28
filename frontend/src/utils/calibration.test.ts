import { describe, expect, it } from 'vitest'
import type { CalibrationConfig, ExtractedSeries } from '../types/api'
import { computeCalibrationMetrics, dataToPixel, pixelToData, recalibrateSeriesLocally } from './calibration'

const c: CalibrationConfig = {
  x_scale: 'linear', y_scale: 'linear', x_is_categorical: false,
  x1: { px: 110, py: 450, value: 0 }, x2: { px: 730, py: 450, value: 100 },
  y1: { px: 110, py: 450, value: 0 }, y2: { px: 110, py: 50, value: 1 },
}
const series: ExtractedSeries[] = [{
  id: 's', name: 'A', color_hex: '#cc0000', points: [{
    id: 'p', px: 420, py: 150, x: 3, y: 0, label: 'Z', confidence: .9, manually_adjusted: true,
    y_err_low: null, y_err_high: null, py_err_low: null, py_err_high: null,
  }],
}]

describe('projection calibration', () => {
  it('maps linear, inverted and extrapolated positions', () => {
    expect(pixelToData(420, 150, c)).toEqual({ x: 50, y: .75 })
    expect(pixelToData(1040, 550, c)).toEqual({ x: 150, y: -.25 })
    expect(pixelToData(110, 450, { ...c, x2: c.x1, x1: c.x2 }).x).toBe(0)
  })
  it('interpolates log10 values in exponent space and bounds relative error', () => {
    const log: CalibrationConfig = { ...c, x_scale: 'log10', x1: { ...c.x1, value: 1 },
      y_scale: 'log10', y1: { ...c.y1, value: .01 } }
    expect(pixelToData(420, 250, log)).toEqual({ x: 10, y: .1 })
    expect(computeCalibrationMetrics(log).estimated_error_x).toBeCloseTo(10 ** (.5/310) - 1, 10)
  })
  it('projects on independently tilted axes and inverts table edits', () => {
    const rotated = { ...c, x2: { px: 190, py: 510, value: 100 }, y2: { px: 170, py: 370, value: 1 } }
    expect(pixelToData(180, 440, rotated)).toEqual({ x: 50, y: .5 })
    expect(computeCalibrationMetrics(rotated).axis_angle_deg).toBeCloseTo(36.8699)
    const skewed = { ...rotated, y2: c.y2 }
    const p = dataToPixel({ ...series[0].points[0], x: 24, y: .2 }, skewed)
    expect(pixelToData(p.px, p.py, skewed)).toEqual({ x: 24, y: .2 })
  })
  it('keeps categorical indexes and labels while still projecting the horizontal span', () => {
    const categories = { ...c, x_is_categorical: true, x2: { ...c.x2, value: 1 } }
    expect(pixelToData(420, 150, categories)).toEqual({ x: .5, y: .75 })
    expect(recalibrateSeriesLocally(categories, series)[0].points[0]).toMatchObject({ x: 3, label: 'Z', y: .75 })
    expect(computeCalibrationMetrics(categories).estimated_error_x).toBeNull()
  })
  it('rejects equal numeric anchor values before projecting or inverting coordinates', () => {
    const equalY = { ...c, y2: { ...c.y2, value: c.y1.value } }
    const equalX = { ...c, x2: { ...c.x2, value: c.x1.value } }
    for (const invalid of [equalY, equalX]) {
      expect(() => computeCalibrationMetrics(invalid)).toThrow(RangeError)
      expect(() => dataToPixel(series[0].points[0], invalid)).toThrow('Axis values must be distinct')
    }
  })
  it('allows equal categorical X values without losing bar indexes or pixel positions', () => {
    const categories = { ...c, x_is_categorical: true, x2: { ...c.x2, value: 0 } }
    expect(computeCalibrationMetrics(categories)).toMatchObject({
      pixels_per_unit_x: null, estimated_error_x: null, pixels_per_unit_y: 400,
    })
    const point = recalibrateSeriesLocally(categories, series)[0].points[0]
    expect(point).toMatchObject({ x: 3, label: 'Z', y: .75 })
    expect(dataToPixel(point, categories)).toEqual({ px: 420, py: 150 })
  })
  it('rejects coincident or nearly coincident anchors and nonpositive log endpoints', () => {
    expect(() => pixelToData(0, 0, { ...c, x2: c.x1 })).toThrow(RangeError)
    expect(() => computeCalibrationMetrics({ ...c, y2: { ...c.y1, px: 110.0005 } })).toThrow(RangeError)
    expect(() => pixelToData(0, 0, { ...c, y_scale: 'log10' })).toThrow(RangeError)
    expect(() => pixelToData(0, 0, { ...c, x_scale: 'log10', x1: { ...c.x1, value: -1 } })).toThrow(RangeError)
  })
  it('computes uncertainty and recalculates without mutating the source', () => {
    expect(computeCalibrationMetrics(c)).toEqual({
      pixels_per_unit_x: 6.2, pixels_per_unit_y: 400, axis_angle_deg: 0,
      estimated_error_x: .5/6.2, estimated_error_y: .00125,
      rms_residual_px_x: null, rms_residual_px_y: null, r2_x: null, r2_y: null,
      matched_ticks_x: 0, matched_ticks_y: 0,
    })
    const point = series[0].points[0]
    expect(recalibrateSeriesLocally(c, series)[0].points[0]).toEqual({ ...point, x: 50, y: .75 })
    expect(point.x).toBe(3)
  })
  const point = { ...series[0].points[0], py_err_high: 50, py_err_low: 250 }
  const measured = [{ ...series[0], points: [point] }]
  it('projects pixel bounds, including inverted Y and an absent cap', () => {
    expect(recalibrateSeriesLocally(c, measured)[0].points[0]).toMatchObject({ y_err_low: .5, y_err_high: 1 })
    const inverted = { ...c, y1: { ...c.y1, value: 1 }, y2: { ...c.y2, value: 0 } }
    expect(recalibrateSeriesLocally(inverted, measured)[0].points[0]).toMatchObject({
      y_err_low: 0, y_err_high: .5, py_err_low: 50, py_err_high: 250,
    })
    const oneSide = [{ ...series[0], points: [{ ...point, py_err_high: null }] }]
    expect(recalibrateSeriesLocally(c, oneSide)[0].points[0]).toMatchObject({ y_err_low: .5, y_err_high: null })
    expect(point.y_err_low).toBeNull()
  })
  it('uses the point X pixel for tilted axes and log10 for the full whisker', () => {
    const rotated = { ...c, y2: { px: 170, py: 370, value: 1 } }
    const p = recalibrateSeriesLocally(rotated, measured)[0].points[0]
    expect(p.y_err_low).toBeCloseTo((310*60+200*80)/10000)
    expect(p.y_err_high).toBeCloseTo((310*60+400*80)/10000)
    const log: CalibrationConfig = { ...c, y_scale: 'log10', y1: { ...c.y1, value: .0001 } }
    expect(recalibrateSeriesLocally(log, measured)[0].points[0]).toMatchObject({ y: .1, y_err_low: .01, y_err_high: 1 })
  })
})
