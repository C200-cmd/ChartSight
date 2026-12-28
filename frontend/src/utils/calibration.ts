import type {
  CalibrationAnchor, CalibrationConfig, CalibrationMetrics, ExtractedPoint, ExtractedSeries, Scale,
} from '../types/api'

function axis(a: CalibrationAnchor, b: CalibrationAnchor, scale: Scale, categorical: boolean) {
  const dx = b.px - a.px
  const dy = b.py - a.py
  const len2 = dx * dx + dy * dy
  if (!(len2 > 1e-6)) throw new RangeError('Axis anchors must be separated')
  const log = !categorical && scale === 'log10'
  if (log && !(a.value > 0 && b.value > 0)) throw new RangeError('log10 requires positive anchors')
  const start = log ? Math.log10(a.value) : a.value
  const span = (log ? Math.log10(b.value) : b.value) - start
  if (!categorical && span === 0) throw new RangeError('Axis values must be distinct')
  const ppu = categorical ? null : Math.sqrt(len2) / Math.abs(span)
  return {
    dx, dy, len2, ppu,
    error: ppu === null ? null : log ? 10 ** (0.5 / ppu) - 1 : 0.5 / ppu,
    project(px: number, py: number) {
      return ((px - a.px) * dx + (py - a.py) * dy) / len2
    },
    value(t: number) {
      const v = start + t * span
      return log ? 10 ** v : v
    },
    fraction(v: number) {
      return ((log ? Math.log10(v) : v) - start) / span
    },
  }
}

function axes(c: CalibrationConfig) {
  return {
    x: axis(c.x1, c.x2, c.x_scale, c.x_is_categorical),
    y: axis(c.y1, c.y2, c.y_scale, false),
  }
}

export function pixelToData(px: number, py: number, c: CalibrationConfig) {
  const { x, y } = axes(c)
  return { x: x.value(x.project(px, py)), y: y.value(y.project(px, py)) }
}

export function computeCalibrationMetrics(c: CalibrationConfig): CalibrationMetrics {
  const { x, y } = axes(c)
  return {
    pixels_per_unit_x: x.ppu,
    pixels_per_unit_y: y.ppu!, // Only categorical X can have null pixels per unit.
    axis_angle_deg: Math.atan2(x.dy, x.dx) * 180 / Math.PI,
    estimated_error_x: x.error,
    estimated_error_y: y.error,
    rms_residual_px_x: null, rms_residual_px_y: null, r2_x: null, r2_y: null,
    matched_ticks_x: 0, matched_ticks_y: 0,
  }
}

// Extraction may return two-anchor precision only. Keep the fit from analysis
// until the user changes calibration, at which point manual metrics replace it.
export function withTickFit(metrics: CalibrationMetrics, previous: CalibrationMetrics | null) {
  if (!previous) return metrics
  const result = { ...metrics }
  for (const k of ['x', 'y'] as const) {
    if (metrics[`matched_ticks_${k}`] || metrics[`r2_${k}`] != null) continue
    result[`matched_ticks_${k}`] = previous[`matched_ticks_${k}`] ?? 0
    result[`r2_${k}`] = previous[`r2_${k}`] ?? null
    result[`rms_residual_px_${k}`] = previous[`rms_residual_px_${k}`] ?? null
  }
  return result
}

export function projectBounds(p: ExtractedPoint, c: CalibrationConfig, y = axes(c).y) {
  const project = (py: number | null | undefined) => py == null ? null : y.value(y.project(p.px, py))
  const low = project(p.py_err_low)
  const high = project(p.py_err_high)
  // Sort in data space, carrying the pixel with its value even on inverted axes.
  const center = y.value(y.project(p.px, p.py))
  const swap = (low ?? center) > (high ?? center)
  return {
    py_err_low: (swap ? p.py_err_high : p.py_err_low) ?? null,
    py_err_high: (swap ? p.py_err_low : p.py_err_high) ?? null,
    y_err_low: swap ? high : low, y_err_high: swap ? low : high,
  }
}

export function recalibrateSeriesLocally(c: CalibrationConfig, series: ExtractedSeries[]): ExtractedSeries[] {
  const { x, y } = axes(c)
  return series.map(s => ({
    ...s,
    points: s.points.map(p => ({
      ...p,
      ...projectBounds(p, c, y),
      x: c.x_is_categorical ? p.x : x.value(x.project(p.px, p.py)),
      y: y.value(y.project(p.px, p.py)),
    })),
  }))
}

// Invert the two projections together so numeric edits remain aligned even for skew axes.
export function dataToPixel(p: ExtractedPoint, c: CalibrationConfig) {
  const { x, y } = axes(c)
  const tx = c.x_is_categorical ? x.project(p.px, p.py) : x.fraction(p.x)
  const ty = y.fraction(p.y)
  const u = tx * x.len2 + c.x1.px * x.dx + c.x1.py * x.dy
  const v = ty * y.len2 + c.y1.px * y.dx + c.y1.py * y.dy
  const det = x.dx * y.dy - y.dx * x.dy
  return { px: (u * y.dy - v * x.dy) / det, py: (v * x.dx - u * y.dx) / det }
}
