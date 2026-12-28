export type Scale = 'linear' | 'log10'
export type ChartType = 'line' | 'bar' | 'scatter'
export type Language = 'zh' | 'en'
export interface PixelPoint { px: number; py: number }
export interface CalibrationAnchor extends PixelPoint { value: number }
export interface PlotBox { x: number; y: number; width: number; height: number }
/** Fractional coordinates in the PDF page, independent of render DPI. */
export type Crop = PlotBox
export interface CalibrationConfig {
  x_scale: Scale
  y_scale: Scale
  x_is_categorical: boolean
  x1: CalibrationAnchor
  x2: CalibrationAnchor
  y1: CalibrationAnchor
  y2: CalibrationAnchor
}
export interface CalibrationMetrics {
  pixels_per_unit_x: number | null
  pixels_per_unit_y: number
  axis_angle_deg: number
  estimated_error_x: number | null
  estimated_error_y: number | null
  rms_residual_px_x?: number | null
  rms_residual_px_y?: number | null
  r2_x?: number | null
  r2_y?: number | null
  matched_ticks_x?: number
  matched_ticks_y?: number
}
export interface SeriesSpec {
  id: string
  name: string
  color_hex: string
  tolerance: number
}
export interface ExtractedPoint extends PixelPoint {
  id: string
  x: number
  y: number
  label: string | null
  confidence: number
  manually_adjusted: boolean
  y_err_low?: number | null
  y_err_high?: number | null
  py_err_low?: number | null
  py_err_high?: number | null
}
export interface ExtractedSeries extends Omit<SeriesSpec, 'tolerance'> {
  points: ExtractedPoint[]
}
export interface ChartMetadata {
  title: string
  x_label: string
  y_label: string
  chart_type: ChartType
  units_x: string
  units_y: string
}
export interface ChartProjectState {
  image_id: string
  metadata: ChartMetadata
  calibration: CalibrationConfig
  metrics: CalibrationMetrics | null
  series: ExtractedSeries[]
  language: Language
}
export interface HealthResponse {
  status: 'ok'
  version: string
  ocr_available: boolean
  pdf_available: boolean
}
export interface DemoInfo {
  id: string
  name: string
  chart_type: ChartType
  description: string
}
export interface DemosResponse { demos: DemoInfo[] }
export interface UploadImageResponse {
  image_id: string
  filename: string
  width: number
  height: number
  image_url: string
  source_type: string
  suggested_analysis?: AnalyzeResponse
  ground_truth_hint?: unknown
}
export interface PdfUploadResponse { pdf_id: string; filename: string; page_count: number }
export interface PdfCropRequest { page_num: number; dpi: number; crop: Crop | null }
export interface PdfRegion { id: string; label: string; crop: Crop; confidence: number }
export interface PdfRegionsResponse { pdf_id: string; page_num: number; regions: PdfRegion[] }
export interface AnalyzeRequest { image_id: string; chart_type_hint: ChartType | null }
export interface AnalyzeResponse {
  image_id: string
  plot_box: PlotBox
  detected_chart_type: ChartType
  metadata: ChartMetadata
  calibration: CalibrationConfig
  metrics: CalibrationMetrics
  detected_series: SeriesSpec[]
  category_labels: string[]
  confidence: number
  warnings: string[]
}
export interface ExtractRequest {
  image_id: string
  chart_type: ChartType
  plot_box: PlotBox
  calibration: CalibrationConfig
  series_specs: SeriesSpec[]
  category_labels: string[]
  options: { num_samples: number; min_blob_area: number; extract_error_bars: boolean; bridge_dashed_gaps: boolean }
}
export interface RecalibrateRequest { calibration: CalibrationConfig; series: ExtractedSeries[] }
export interface RecalibrateResponse { metrics: CalibrationMetrics; series: ExtractedSeries[] }
export interface ExtractResponse extends RecalibrateResponse { image_id: string; warnings: string[] }
export interface SampleColorRequest extends PixelPoint { image_id: string; radius: number }
export interface SampleColorResponse { color_hex: string; rgb: [number, number, number] }
export interface SeriesStatistics {
  series_id: string
  series_name: string
  count: number
  min_y: number | null
  max_y: number | null
  mean_y: number | null
  median_y: number | null
  std_y: number | null
  slope: number | null
  pearson_r: number | null
  peak_x: number | null
  peak_y: number | null
  trough_x: number | null
  trough_y: number | null
  has_error_bars: boolean
  trend: 'increasing' | 'decreasing' | 'stable' | 'fluctuating'
}
export interface AccessibilityOutput {
  short_alt: string
  long_description_md: string
  aria_html: string
  speech_script: string
  statistics: SeriesStatistics[]
}
export interface ExportResponse {
  csv: string
  csv_wide: string
  matplotlib_code: string
  r_code: string
  latex_pgfplots_code: string
  provenance_json: string
  accessibility: AccessibilityOutput
}
