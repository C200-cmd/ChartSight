import type {
  CalibrationConfig, ChartMetadata, ChartProjectState, DemoInfo, ExtractedPoint, ExtractRequest,
  Language, PixelPoint, PlotBox, SeriesSpec, UploadImageResponse,
} from './types/api'
import { computeCalibrationMetrics, pixelToData, projectBounds, recalibrateSeriesLocally } from './utils/calibration'

export type Mode = 'drag' | 'add' | 'sample' | 'pan'
export type Selection = { seriesId: string; pointId: string }
export type Anchor = 'x1' | 'x2' | 'y1' | 'y2'
export type Target = Anchor | (Selection & { cap?: 'py_err_low' | 'py_err_high' })
export interface Model extends Omit<ChartProjectState, 'language' | 'image_id'> {
  image: UploadImageResponse | null
  box: PlotBox
  specs: SeriesSpec[]
  labels: string[]
  samples: number
  extractErrorBars: boolean
  bridgeDashedGaps: boolean
}
export type Edit = (patch: Partial<Model>, live?: boolean) => void
export type Translate = (zh: string, en: string) => string
export const translator = (lang: Language): Translate => (zh, en) => lang === 'zh' ? zh : en
export const chartNames = (t: Translate) => ({
  line: t('折线图', 'Line'), bar: t('柱状图', 'Bar'), scatter: t('散点图', 'Scatter'),
})
export function demoName(d: DemoInfo, t: Translate) {
  if (d.id === 'demo_error_bar') return t('含误差棒', 'Error bars')
  if (d.id === 'demo_log_mono') return t('黑白/对数', 'Mono / log')
  return chartNames(t)[d.chart_type] ?? d.name
}
export const anchors: Anchor[] = ['x1', 'x2', 'y1', 'y2']
export const fmt = (n: number | null | undefined) =>
  n == null || !Number.isFinite(n) ? '—' : String(Number(n.toPrecision(6)))
export interface DemoProps {
  t: Translate
  demos: DemoInfo[]
  load: (id: string) => void
  upload: () => void
  busy: boolean
}

export function initialModel(image: UploadImageResponse | null = null): Model {
  const width = image?.width ?? 100
  const height = image?.height ?? 100
  const metadata: ChartMetadata = {
    chart_type: 'line', title: '', x_label: '', y_label: '', units_x: '', units_y: '',
  }
  const calibration: CalibrationConfig = {
    x_scale: 'linear', y_scale: 'linear', x_is_categorical: false,
    x1: { px: 0, py: height, value: 0 }, x2: { px: width, py: height, value: 100 },
    y1: { px: 0, py: height, value: 0 }, y2: { px: 0, py: 0, value: 100 },
  }
  return {
    image, metadata, calibration, box: { x: 0, y: 0, width, height },
    metrics: image ? computeCalibrationMetrics(calibration) : null,
    specs: [], series: [], labels: [], samples: 25,
    extractErrorBars: true, bridgeDashedGaps: true,
  }
}

export function extractionSettings(model: Model): Omit<ExtractRequest, 'image_id' | 'chart_type' | 'calibration'> {
  return {
    plot_box: model.box, series_specs: model.specs, category_labels: model.labels,
    options: { num_samples: model.samples, min_blob_area: 12,
      extract_error_bars: model.extractErrorBars, bridge_dashed_gaps: model.bridgeDashedGaps },
  }
}

export function calibrate(model: Model, calibration: CalibrationConfig): Partial<Model> {
  try {
    const metrics = computeCalibrationMetrics(calibration)
    const series = recalibrateSeriesLocally(calibration, model.series)
    if (series.some(s => s.points.some(p => ![p.x, p.y, p.y_err_low, p.y_err_high].every(n => n == null || Number.isFinite(n))))) {
      return { calibration, metrics: null }
    }
    return { calibration, metrics, series }
  } catch {
    return { calibration, metrics: null }
  }
}

export function updatePoint(model: Model, target: Selection, change: Partial<ExtractedPoint> | null) {
  return model.series.map(s => s.id !== target.seriesId ? s : {
    ...s,
    points: change === null ? s.points.filter(p => p.id !== target.pointId) :
      s.points.map(p => p.id === target.pointId ? { ...p, ...change, manually_adjusted: true } : p),
  })
}

// Move the measured whiskers with their center, preserving their pixel offsets.
export function translatePoint(model: Model, p: ExtractedPoint, pixel: PixelPoint) {
  const shift = (py?: number | null) => py == null ? null :
    Math.max(0, Math.min(model.image!.height, py + (pixel.py - p.py)))
  return projectBounds({ ...p, ...pixel, py_err_low: shift(p.py_err_low), py_err_high: shift(p.py_err_high) }, model.calibration)
}

export function moveTarget(model: Model, target: Target, pixel: PixelPoint): Partial<Model> {
  const c = model.calibration
  if (typeof target === 'string') return calibrate(model, { ...c, [target]: { ...c[target], ...pixel } })
  const p = model.series.find(s => s.id === target.seriesId)?.points.find(q => q.id === target.pointId)
  if (!p || !model.metrics) return {}
  if (target.cap) {
    const upward = (c.y2.py - c.y1.py) * (c.y2.value - c.y1.value) < 0
    const below = (target.cap === 'py_err_low') === upward
    const py = below ? Math.max(pixel.py, p.py) : Math.min(pixel.py, p.py)
    const bounds = projectBounds({ ...p, [target.cap]: py }, c)
    return { series: updatePoint(model, target, bounds) }
  }
  const data = pixelToData(pixel.px, pixel.py, c)
  const change = { ...pixel, x: c.x_is_categorical ? p.x : data.x, y: data.y, ...translatePoint(model, p, pixel) }
  return { series: updatePoint(model, target, change) }
}
