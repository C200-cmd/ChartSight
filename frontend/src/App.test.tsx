import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { initialModel } from './model'
import { computeCalibrationMetrics } from './utils/calibration'
import type { AnalyzeResponse, ExportResponse, ExtractResponse, UploadImageResponse } from './types/api'

const image: UploadImageResponse = {
  image_id: 'i1', filename: 'figure.png', image_url: '/api/v1/images/i1', width: 600, height: 400, source_type: 'demo',
}
const { calibration, metadata, box } = initialModel(image)
const metrics = computeCalibrationMetrics(calibration)
const spec = { id: 's1', name: 'Method A', tolerance: 35, color_hex: '#2563EB' }
const analysis: AnalyzeResponse = {
  image_id: 'i1', plot_box: box, detected_chart_type: 'line', calibration, metadata: { ...metadata, title: 'Loss' },
  metrics, detected_series: [spec], category_labels: [], confidence: .9, warnings: ['Check ticks'],
}
const extraction: ExtractResponse = {
  image_id: 'i1', metrics, warnings: [], series: [{
    id: 's1', name: spec.name, color_hex: spec.color_hex,
    points: [{ id: 'p1', x: 25, y: 75, px: 150, py: 100, label: null, manually_adjusted: false, confidence: .91 }],
  }],
}
const output: ExportResponse = {
  csv: 'series,x,y', csv_wide: 'x,Method A', matplotlib_code: 'import matplotlib.pyplot as plt', r_code: 'library(ggplot2)',
  accessibility: {
    short_alt: 'Loss over time', speech_script: 'Read this', long_description_md: '## Chart details',
    aria_html: '<figure id="server-html">Loss</figure>',
    statistics: [{ series_id: 's1', series_name: 'Method A', count: 1, min_y: 75, max_y: 75, mean_y: 75, median_y: 75, trend: 'fluctuating' }],
  },
}
const responses: Record<string, unknown> = {
  '/health': { status: 'ok', version: '1.0', ocr_available: true, pdf_available: true },
  '/demos': { demos: [{ id: 'demo_line', name: 'Test', description: 'Test', chart_type: 'line' }] },
  '/demos/demo_line/load': image, '/analyze': analysis, '/extract': extraction, '/export': output,
  '/pdf/upload': { pdf_id: 'paper', page_count: 3, filename: 'Paper.pdf' }, '/pdf/paper/crop': image,
  '/sample-color': { color_hex: '#cc0000', rgb: [204,0,0] }, '/upload': image,
}

const request = vi.fn(async (url: string, _init?: RequestInit) => {
  const data = responses[url.replace(/^\/api\/v1/, '')]
  if (!data) throw new Error('Unexpected URL ' + url)
  return { ok: true, json: async (): Promise<unknown> => data }
})
const copy = vi.fn()
function body(path: string) {
  const calls = request.mock.calls.filter(([url]) => url === '/api/v1' + path)
  return JSON.parse(String(calls[calls.length - 1]?.[1]?.body ?? 'null'))
}
beforeEach(() => {
  vi.stubGlobal('fetch', request)
  Object.defineProperty(navigator, 'clipboard', { value: { writeText: copy }, configurable: true })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.clearAllMocks() })

async function demo() {
  render(<App/>)
  await screen.findByText('服务在线')
  fireEvent.click(screen.getByRole('button', { name: '折线图' }))
  return await screen.findByRole('spinbutton', { name: 'Method A #1 Y' })
}

describe('ChartSight workbench', () => {
  it('runs the demo pipeline, switches outputs and copies server HTML without injecting it', async () => {
    expect(await demo()).toHaveValue(75)
    expect(screen.getByRole('link', { name: '跳过导航直达工作区' })).toHaveAttribute('href', '#main-content')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main-content')
    expect(screen.getByRole('main')).toHaveAttribute('tabindex', '-1')
    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('提取完成')
    expect(screen.getByRole('table', { name: '可信数据表' })).toBeVisible()
    expect(screen.getByText('Check ticks')).toBeVisible()
    await waitFor(() => expect(screen.getByRole('button', { name: '复制 CSV' })).toBeEnabled())
    expect(request.mock.calls.map(([u]) => u)).toEqual(['health','demos','demos/demo_line/load','analyze','extract','export'].map(s => '/api/v1/' + s))
    expect(request.mock.calls[2][1]?.method).toBe('POST')
    expect(body('/analyze')).toEqual({ image_id: 'i1', chart_type_hint: null })
    expect(body('/extract')).toEqual({
      image_id: 'i1', chart_type: 'line', calibration, plot_box: box, series_specs: [spec],
      category_labels: [], options: { num_samples: 25, min_blob_area: 12 },
    })
    expect(body('/export')).toEqual({
      image_id: 'i1', metadata: analysis.metadata, calibration, metrics, language: 'zh', series: extraction.series,
    })
    fireEvent.click(screen.getByText('宽表 CSV'))
    await act(async () => { fireEvent.click(screen.getByText('复制 CSV')) })
    expect(copy).toHaveBeenCalledWith(output.csv_wide)
    const tabs = within(screen.getByRole('tablist')).getAllByRole('tab')
    expect(tabs).toHaveLength(4)
    fireEvent.click(tabs[1])
    expect(screen.getByRole('tabpanel')).toHaveTextContent(output.matplotlib_code)
    fireEvent.keyDown(tabs[1], { key: 'ArrowRight' })
    expect(tabs[2]).toHaveFocus()
    expect(screen.getByRole('tabpanel')).toHaveTextContent(output.r_code)
    fireEvent.click(tabs[3])
    expect(screen.getByText('Loss over time')).toBeVisible()
    expect(within(screen.getByRole('tabpanel')).getByText('波动')).toBeVisible()
    const table = screen.getByRole('table', { name: 'Loss · 无障碍数据表' })
    expect(table.querySelector('caption')).toBeVisible()
    expect(within(table).getByRole('rowheader')).toHaveAttribute('scope','row')
    expect(table.querySelectorAll('th[scope=col]')).toHaveLength(4)
    expect(document.getElementById('server-html')).toBeNull()
    await act(async () => { fireEvent.click(screen.getByText('复制无障碍 ARIA HTML')) })
    expect(copy).toHaveBeenCalledWith(output.accessibility.aria_html)
    fireEvent.click(tabs[0])
    expect(tabs[0]).toHaveAttribute('aria-selected','true')
  })

  it('synchronizes table edits, marker selection, history and export language', async () => {
    const y = await demo()
    fireEvent.click(y)
    expect(document.querySelector('.glow')).toBeInTheDocument()
    fireEvent.change(y, { target: { value: '50' } })
    fireEvent.blur(y)
    expect(screen.getByText('手动微调')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Method A 25, 50' })).toHaveAttribute('transform', expect.stringContaining('150 200'))
    fireEvent.keyDown(window, { key: 'Delete' })
    expect(y).not.toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
    fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
    expect(screen.getByLabelText('Method A #1 Y')).toHaveValue(75)
    fireEvent.keyDown(window, { key: 'y', ctrlKey: true })
    fireEvent.click(screen.getByRole('button', { name: '高对比度深色模式' }))
    fireEvent.click(screen.getByRole('button', { name: 'EN' }))
    expect(screen.getByRole('link', { name: 'Skip to workspace' })).toHaveAttribute('href', '#main-content')
    expect(screen.getByRole('button', { name: 'High-contrast dark mode' })).toHaveAttribute('aria-pressed','true')
    await waitFor(() => expect(body('/export')?.language).toBe('en'))
    expect(body('/export').series[0].points[0]).toMatchObject({ px: 150, py: 200, y: 50, manually_adjusted: true })
  })

  it('blocks extraction and export while numeric anchor values coincide', async () => {
    await demo()
    await waitFor(() => expect(body('/export')).toBeTruthy())
    request.mockClear()
    vi.useFakeTimers()
    try {
      const y2 = screen.getByLabelText('Y2')
      fireEvent.change(y2, { target: { value: '0' } })
      fireEvent.blur(y2)
      expect(screen.getByRole('alert')).toHaveTextContent('设置不同的值')
      expect(screen.getByText('CV 像素级提取')).toBeDisabled()
      await act(() => vi.advanceTimersByTimeAsync(500))
      expect(request).not.toHaveBeenCalled()
      fireEvent.change(y2, { target: { value: '50' } })
      fireEvent.blur(y2)
      await act(() => vi.advanceTimersByTimeAsync(500))
      expect(screen.queryByRole('alert')).toBeNull()
      expect(body('/export').metrics.pixels_per_unit_y).toBe(8)
    } finally {
      vi.useRealTimers()
    }
  })

  it('draws bar stems to calibrated zero or the plot bottom when zero is out of range', async () => {
    await demo()
    fireEvent.change(screen.getByRole('combobox', { name: '图表类型' }), { target: { value: 'bar' } })
    const y1 = screen.getByLabelText('Y1')
    fireEvent.change(y1, { target: { value: '-100' } })
    fireEvent.blur(y1)
    // Zero is at py=200. The marker is at py=100 with a fit scale of 0.94.
    const stem = screen.getByRole('button', { name: 'Method A 25, 50' }).querySelector('path')
    expect(stem).toHaveAttribute('d', 'M0 0V94M-10 0H10')
    fireEvent.change(y1, { target: { value: '10' } })
    fireEvent.blur(y1)
    fireEvent.keyDown(screen.getByRole('button', { name: 'Y1=10' }), { key: 'ArrowUp', shiftKey: true })
    expect(stem).toHaveAttribute('d', 'M0 0V282M-10 0H10')
  })

  it('drags an anchor as one undo step and temporarily hides the overlay', async () => {
    await demo()
    vi.stubGlobal('PointerEvent', MouseEvent)
    const drawImage = vi.fn()
    const context = {
      drawImage, clearRect: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), stroke: vi.fn(),
    }
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context as unknown as CanvasRenderingContext2D)
    const source = screen.getByRole('img', { name: 'Loss' })
    Object.defineProperties(source, { naturalWidth: { value: 600 }, naturalHeight: { value: 400 } })
    const surface = screen.getByRole('group', { name: /方向键移动/ })
    surface.setPointerCapture = vi.fn()
    const anchor = screen.getByRole('button', { name: 'Y2=100' })
    const svg = anchor.closest('svg')
    // With no ResizeObserver in jsdom the fit scale is (640 - 76) / 600.
    fireEvent.pointerDown(anchor, { clientX: 38, clientY: 62 })
    fireEvent.pointerMove(surface, { clientX: 38, clientY: 80 })
    await waitFor(() => expect(screen.getByLabelText('Method A #1 Y')).not.toHaveValue(75))
    fireEvent.pointerMove(surface, { clientX: 38, clientY: 156 })
    fireEvent.pointerUp(surface, { clientX: 38, clientY: 156 })
    expect(drawImage).toHaveBeenCalledWith(source, 78, expect.any(Number), 2400, 1600)
    expect(screen.getByLabelText('Method A #1 Y')).toHaveValue(100)
    fireEvent.click(screen.getByRole('button', { name: /撤销/ }))
    expect(screen.getByLabelText('Method A #1 Y')).toHaveValue(75)
    expect(screen.getByRole('button', { name: /撤销/ })).toBeDisabled()
    const compare = screen.getByRole('button', { name: '按住对比原图' })
    compare.setPointerCapture = vi.fn()
    fireEvent.pointerDown(compare)
    expect(svg).toHaveStyle({ opacity: '0' })
    fireEvent.pointerUp(compare)
    expect(svg).toHaveStyle({ opacity: '1' })
    fireEvent.keyDown(anchor, { key: 'ArrowDown', shiftKey: true })
    expect(screen.getByLabelText('Method A #1 Y')).not.toHaveValue(75)
  })

  it('samples a new series and adds a point with keyboard controls', async () => {
    await demo()
    const surface = screen.getByRole('group', { name: /方向键移动/ })
    fireEvent.click(screen.getByRole('button', { name: '吸管取色' }))
    fireEvent.keyDown(surface, { key: 'Enter' })
    await screen.findByRole('radio', { name: '激活 系列 2' })
    expect(body('/sample-color')).toEqual({ image_id: 'i1', px: 300, py: 200, radius: 2 })
    fireEvent.keyDown(surface, { key: 'ArrowRight', shiftKey: true })
    fireEvent.keyDown(surface, { key: 'Enter' })
    expect(screen.getByLabelText('系列 2 #1 Y')).toHaveValue(50)
    await waitFor(() => expect(body('/export')?.series[1]).toMatchObject({
      name: '系列 2', color_hex: '#cc0000', points: [{ px: 310, py: 200, manually_adjusted: true }],
    }))
  })

  it('uploads pasted images as multipart files and reports API errors', async () => {
    render(<App/>)
    await screen.findByText('服务在线')
    request.mockResolvedValueOnce({ ok: false, json: async () => ({ detail: 'Bad PNG' }) })
    const file = new File(['broken'], 'fig.png', { type: 'image/png' })
    fireEvent.paste(window, { clipboardData: { files: [file] } })
    await waitFor(() => expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('Bad PNG'))
    expect(request.mock.calls[2][0]).toBe('/api/v1/upload')
    expect((request.mock.calls[2][1]?.body as FormData).get('file')).toBe(file)
  })

  it.each([['paper.pdf', 'application/pdf'], ['fig.png', 'image/png']])(
    'rejects oversized %s before sending an upload request', async (name, type) => {
      render(<App/>)
      await screen.findByText('服务在线')
      const file = new File([], name, { type })
      Object.defineProperty(file, 'size', { value: 20 * 1024 * 1024 + 1 })
      fireEvent.drop(window, { dataTransfer: { files: [file] } })
      expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('图片和 PDF 文件不能超过 20 MB。')
      expect(request.mock.calls.map(([url]) => url)).toEqual(['/api/v1/health', '/api/v1/demos'])
    },
  )

  it('imports a normalized PDF region from a one-based page', async () => {
    render(<App/>)
    const file = new File(['pdf'], 'paper.pdf', { type: 'application/pdf' })
    Object.defineProperty(file, 'size', { value: 20 * 1024 * 1024 })
    fireEvent.drop(window, { dataTransfer: { files: [file] } })
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect((request.mock.calls[2][1]?.body as FormData).get('file')).toBe(file)
    fireEvent.click(screen.getByText('下一页'))
    expect(within(dialog).getByRole('img')).toHaveAttribute('src','/api/v1/pdf/paper/page/2?dpi=150')
    for (const [key,value] of Object.entries({ x: 10, y: 20, width: 80, height: 45 })) {
      const field = screen.getByLabelText(key + ' %')
      fireEvent.change(field, { target: { value } })
      fireEvent.blur(field)
    }
    fireEvent.click(screen.getByText('裁剪选中图表'))
    await screen.findByLabelText('Method A #1 Y')
    expect(body('/pdf/paper/crop')).toEqual({ page_num: 2, dpi: 220, crop: { x: .1, y: .2, width: .8, height: .45 } })
  })
})
