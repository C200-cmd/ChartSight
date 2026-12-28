import type {
  CalibrationConfig, ChartMetadata, ChartProjectState, DemoInfo, ExtractedPoint,
  Language, PixelPoint, PlotBox, SeriesSpec, UploadImageResponse,
} from './types/api'
import { computeCalibrationMetrics, recalibrateSeriesLocally } from './utils/calibration'

export type Mode = 'drag' | 'add' | 'sample' | 'pan'
export type Selection = { seriesId: string; pointId: string }
export type Anchor = 'x1' | 'x2' | 'y1' | 'y2'
export type Target = Anchor | Selection
export interface Model extends Omit<ChartProjectState, 'language' | 'image_id'> {
  image: UploadImageResponse | null
  box: PlotBox
  specs: SeriesSpec[]
  labels: string[]
  samples: number
}
export type Edit = (patch: Partial<Model>, live?: boolean) => void
export type Translate = (zh: string, en: string) => string
export const translator = (lang: Language): Translate => (zh, en) => lang === 'zh' ? zh : en
export const chartNames = (t: Translate) => ({
  line: t('折线图', 'Line'), bar: t('柱状图', 'Bar'), scatter: t('散点图', 'Scatter'),
})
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
  }
}

export function calibrate(model: Model, calibration: CalibrationConfig): Partial<Model> {
  try {
    const metrics = computeCalibrationMetrics(calibration)
    const series = recalibrateSeriesLocally(calibration, model.series)
    if (series.some(s => s.points.some(p => !Number.isFinite(p.x) || !Number.isFinite(p.y)))) {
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

export function moveTarget(model: Model, target: Target, pixel: PixelPoint): Partial<Model> {
  const c = model.calibration
  if (typeof target === 'string') return calibrate(model, { ...c, [target]: { ...c[target], ...pixel } })
  return calibrate({ ...model, series: updatePoint(model, target, pixel) }, c)
}
