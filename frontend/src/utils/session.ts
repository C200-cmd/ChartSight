import { anchors, calibrate, extractionSettings, initialModel, type Model } from '../model'
import type { CalibrationConfig, ChartProjectState, ExtractedPoint, ExtractedSeries, SeriesSpec, UploadImageResponse } from '../types/api'
import { computeCalibrationMetrics, projectBounds } from './calibration'

export function sessionBundle(project: ChartProjectState, model: Model, provenance: unknown, digest: string | null) {
  return {
    schema: 'chartsight-session/v2', provenance, csv_sha256: digest, project,
    image_size: { width: model.image!.width, height: model.image!.height },
    extraction: extractionSettings(model),
  }
}

function check(condition: unknown): asserts condition {
  if (!condition) throw new Error('Invalid session')
}
function record(value: unknown): Record<string, unknown> {
  check(value && typeof value === 'object' && !Array.isArray(value))
  return value as Record<string, unknown>
}
function numeric(value: unknown) {
  check(typeof value === 'number' && Number.isFinite(value))
  return value
}
function string(value: unknown) {
  check(typeof value === 'string')
  return value
}
function list(value: unknown): unknown[] {
  check(Array.isArray(value))
  return value
}
function flag(value: unknown) {
  check(typeof value === 'boolean')
  return value
}
function seriesInfo(value: unknown) {
  const s = record(value)
  const id = string(s.id)
  const color_hex = string(s.color_hex)
  check(id && /^#[0-9a-f]{6}$/i.test(color_hex))
  return { id, name: string(s.name), color_hex }
}
function unique<T extends { id: string }>(values: T[]) {
  check(new Set(values.map(v => v.id)).size === values.length)
  return values
}

// Only copy contract fields. A session cannot replace the loaded image or its URL.
export function restoreSession(value: unknown, current: Model & { image: UploadImageResponse }) {
  const file = record(value)
  const raw = record(file.project ?? file.project_state ?? file)
  const { image } = current
  if (file.image_size) {
    const size = record(file.image_size)
    check(size.width === image.width && size.height === image.height)
  }
  const c = record(raw.calibration ?? raw)
  const model = initialModel(image)
  const calibration: CalibrationConfig = model.calibration
  for (const key of anchors) {
    const a = record(c[key])
    calibration[key] = { px: numeric(a.px), py: numeric(a.py), value: numeric(a.value) }
  }
  for (const key of ['x_scale', 'y_scale'] as const) {
    const scale = c[key]
    check(scale === 'linear' || scale === 'log10')
    calibration[key] = scale
  }
  calibration.x_is_categorical = flag(c.x_is_categorical)
  if (raw.series === undefined) {
    const patch = calibrate(current, calibration)
    check(patch.metrics)
    return { model: { ...current, ...patch }, language: undefined }
  }
  const base = computeCalibrationMetrics(calibration)
  const meta = record(raw.metadata)
  const chart_type = meta.chart_type
  check(chart_type === 'line' || chart_type === 'bar' || chart_type === 'scatter')
  model.metadata = { chart_type, title: string(meta.title), x_label: string(meta.x_label),
    y_label: string(meta.y_label), units_x: string(meta.units_x), units_y: string(meta.units_y) }
  const language = raw.language
  check(language === 'zh' || language === 'en')
  const metrics = record(raw.metrics ?? {})
  for (const k of ['x', 'y'] as const) {
    const count = numeric(metrics[`matched_ticks_${k}`] ?? 0)
    check(Number.isInteger(count) && count >= 0)
    base[`matched_ticks_${k}`] = count
    for (const key of [`r2_${k}`, `rms_residual_px_${k}`] as const) {
      if (metrics[key] != null) base[key] = numeric(metrics[key])
    }
  }
  model.metrics = base
  model.series = unique(list(raw.series).map((value): ExtractedSeries => {
    const points = list(record(value).points).map((item): ExtractedPoint => {
      const p = record(item)
      const point: ExtractedPoint = {
        id: string(p.id), label: p.label == null ? null : string(p.label),
        x: numeric(p.x), y: numeric(p.y), px: numeric(p.px), py: numeric(p.py),
        confidence: numeric(p.confidence), manually_adjusted: flag(p.manually_adjusted),
        py_err_low: p.py_err_low == null ? null : numeric(p.py_err_low),
        py_err_high: p.py_err_high == null ? null : numeric(p.py_err_high),
      }
      check(point.id && point.confidence >= 0 && point.confidence <= 1)
      const bounds = projectBounds(point, calibration)
      for (const key of ['y_err_low', 'y_err_high'] as const) {
        if (p[key] != null) {
          const v = numeric(p[key])
          check(bounds[key] != null && Math.abs(v - bounds[key]) <= 1e-6 * Math.max(1, Math.abs(v)))
          bounds[key] = v
        }
      }
      return { ...point, ...bounds }
    })
    return { ...seriesInfo(value), points: unique(points) }
  }))
  const extraction = record(file.extraction ?? {})
  model.specs = unique(list(extraction.series_specs ?? raw.series).map((v): SeriesSpec => {
    const tolerance = numeric(record(v).tolerance ?? 35)
    check(tolerance > 0)
    return { ...seriesInfo(v), tolerance }
  }))
  check(model.series.every(s => model.specs.some(spec => spec.id === s.id)))
  model.labels = list(extraction.category_labels ?? []).map(string)
  const box = record(extraction.plot_box ?? current.box)
  model.box = { x: numeric(box.x), y: numeric(box.y), width: numeric(box.width), height: numeric(box.height) }
  const { x, y, width, height } = model.box
  check(Object.values(model.box).every(Number.isInteger) && x >= 0 && y >= 0 && width > 0 && height > 0 &&
    x + width <= image.width && y + height <= image.height)
  const options = record(extraction.options ?? {})
  model.samples = numeric(options.num_samples ?? 25)
  check(Number.isInteger(model.samples) && model.samples >= 2 && model.samples <= 10000)
  model.extractErrorBars = flag(options.extract_error_bars ?? true)
  model.bridgeDashedGaps = flag(options.bridge_dashed_gaps ?? true)
  return { model, language } as const
}

export function readSession(file: File) {
  return new Promise<unknown>((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = reject
    reader.onload = () => {
      try { resolve(JSON.parse(String(reader.result))) }
      catch (error) { reject(error) }
    }
    reader.readAsText(file)
  })
}
