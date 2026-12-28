import type {
  AnalyzeRequest, AnalyzeResponse, ChartProjectState, DemosResponse, ExportResponse,
  ExtractRequest, ExtractResponse, HealthResponse, PdfCropRequest, PdfRegionsResponse, PdfUploadResponse,
  RecalibrateRequest, RecalibrateResponse, SampleColorRequest, SampleColorResponse,
  UploadImageResponse,
} from '../types/api'

const root = '/api/v1'
const id = encodeURIComponent

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(root + path, init)
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const detail = error?.detail ?? error?.message
    throw new Error('HTTP ' + response.status + ' ' + (typeof detail === 'string' ? detail : response.statusText || ''))
  }
  return response.json()
}

function post<T>(path: string, body: object, signal?: AbortSignal) {
  return request<T>(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
  })
}

function upload<T>(path: string, file: File) {
  const data = new FormData()
  data.append('file', file)
  return request<T>(path, { method: 'POST', body: data })
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  demos: () => request<DemosResponse>('/demos'),
  load: (demoId: string) => request<UploadImageResponse>('/demos/' + id(demoId) + '/load', { method: 'POST' }),
  upload: (file: File) => upload<UploadImageResponse>('/upload', file),
  imageUrl: (imageId: string) => root + '/images/' + id(imageId),
  uploadPdf: (file: File) => upload<PdfUploadResponse>('/pdf/upload', file),
  pageUrl: (pdfId: string, page: number) => root + '/pdf/' + id(pdfId) + '/page/' + page + '?dpi=150',
  pdfRegions: (pdfId: string, pageNum: number) =>
    request<PdfRegionsResponse>('/pdf/' + id(pdfId) + '/page/' + pageNum + '/regions'),
  crop: (pdfId: string, data: PdfCropRequest) => post<UploadImageResponse>('/pdf/' + id(pdfId) + '/crop', data),
  analyze: (data: AnalyzeRequest) => post<AnalyzeResponse>('/analyze', data),
  extract: (data: ExtractRequest) => post<ExtractResponse>('/extract', data),
  sample: (data: SampleColorRequest) => post<SampleColorResponse>('/sample-color', data),
  recalibrate: (data: RecalibrateRequest) => post<RecalibrateResponse>('/recalibrate', data),
  export: (data: ChartProjectState, signal?: AbortSignal) => post<ExportResponse>('/export', data, signal),
}
