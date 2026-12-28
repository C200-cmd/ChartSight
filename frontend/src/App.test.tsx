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
  metrics: { ...metrics, matched_ticks_y: 6, rms_residual_px_y: .24, r2_y: .9999 },
  detected_series: [spec], category_labels: [], confidence: .9, warnings: ['Check ticks'],
}
const extraction: ExtractResponse = {
  image_id: 'i1', metrics, warnings: [], series: [{
    id: 's1', name: spec.name, color_hex: spec.color_hex,
    points: [{ id: 'p1', x: 25, y: 75, px: 150, py: 100, label: null, manually_adjusted: false, confidence: .91,
      y_err_low: null, y_err_high: null, py_err_low: null, py_err_high: null }],
  }],
}
const output: ExportResponse = {
  csv: 'series,label,x,y,px,py\nMethod A,,25,75,150,100\n', csv_wide: 'x,Method A\n25,75\n',
  matplotlib_code: 'import matplotlib.pyplot as plt', r_code: 'library(ggplot2)',
  latex_pgfplots_code: '\\begin{tikzpicture}\\begin{axis}\\end{axis}\\end{tikzpicture}',
  provenance_json: '{"schema":"chartsight-provenance/v2","image_id":"i1"}',
  accessibility: {
    short_alt: 'Loss over time', speech_script: 'Read this', long_description_md: '## Chart details',
    aria_html: '<figure id="server-html">Loss</figure>',
    statistics: [{ series_id: 's1', series_name: 'Method A', count: 1, min_y: 75, max_y: 75, mean_y: 75, median_y: 75, trend: 'fluctuating',
      std_y: 0, slope: null, pearson_r: null, peak_x: 25, peak_y: 75, trough_x: 25, trough_y: 75, has_error_bars: false }],
  },
}
const responses: Record<string, unknown> = {
  '/health': { status: 'ok', version: '2.0.0', ocr_available: true, pdf_available: true },
  '/demos': { demos: ['line', 'bar', 'scatter', 'error_bar', 'log_mono'].map((name,i) => ({
    id: 'demo_' + name, name, description: name, chart_type: ['line','bar','scatter','bar','line'][i],
  })) },
  '/demos/demo_line/load': image, '/analyze': analysis, '/extract': extraction, '/export': output,
  '/pdf/upload': { pdf_id: 'paper', page_count: 3, filename: 'Paper.pdf' }, '/pdf/paper/crop': image,
  '/sample-color': { color_hex: '#cc0000', rgb: [204,0,0] }, '/upload': image,
  '/pdf/paper/page/1/regions': { pdf_id: 'paper', page_num: 1, regions: [
    { id: 'fig-1', label: 'Figure 1', crop: { x: .08, y: .12, width: .84, height: .36 }, confidence: .88 },
    { id: 'fig-2', label: 'Figure 2', crop: { x: .08, y: .6, width: .84, height: .23 }, confidence: .82 },
  ] },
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
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.clearAllMocks()
  responses['/extract'] = extraction
  responses['/export'] = output
})

function captureDownloads() {
  const files = new Map<string, Blob>()
  const blobs = new Map<string, Blob>()
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) {
      const url = 'blob:mock' + blobs.size
      blobs.set(url, blob)
      return url
    }
    static revokeObjectURL(url: string) { blobs.delete(url) }
  })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function(this: HTMLAnchorElement) {
    files.set(this.download, blobs.get(this.href)!)
  })
  return (name: string) => new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = reject
    reader.onload = () => resolve(String(reader.result))
    reader.readAsText(files.get(name)!)
  })
}

async function demo() {
  render(<App/>)
  await screen.findByText('服务在线')
  fireEvent.click(screen.getByRole('button', { name: '折线图' }))
  return await screen.findByRole('spinbutton', { name: 'Method A #1 Y' })
}

describe('ChartSight workbench', () => {
  it('offers five identifiable demos, workflow status, print preview and v2 extraction options', async () => {
    render(<App/>)
    await screen.findByText('服务在线')
    const steps = screen.getByRole('list', { name: '工作流程' })
    const items = within(steps).getAllByRole('listitem')
    expect(items).toHaveLength(4)
    expect(items[0]).toHaveAttribute('aria-current', 'step')
    expect(document.querySelectorAll('.demo-cards .mini')).toHaveLength(5)
    expect(screen.getByRole('button', { name: '含误差棒' })).toBeEnabled()
    expect(screen.getByRole('button', { name: '黑白/对数' })).toBeEnabled()
    fireEvent.click(screen.getByText('打开会话 (.json)'))
    expect(document.querySelector('.toast')).toHaveTextContent('请先导入')
    const demoList = screen.getByRole('combobox', { name: '一键加载示例' })
    fireEvent.click(demoList)
    expect(within(screen.getByRole('listbox')).getAllByRole('option')).toHaveLength(5)
    fireEvent.keyDown(demoList, { key: 'Home' })
    fireEvent.keyDown(demoList, { key: 'Enter' })
    await screen.findByText(/Y 拟合 R²=0.9999 · RMS 0.24px · 6 刻度/)
    await waitFor(() => expect(items[3]).toHaveAttribute('aria-current', 'step'))
    const gray = screen.getByText('打印灰度预览')
    fireEvent.click(gray)
    expect(gray).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('img', { name: 'Loss' })).toHaveStyle({ filter: 'grayscale(100%)' })
    fireEvent.click(gray)
    expect(screen.getByRole('img', { name: 'Loss' }).style.filter).toBe('')
    for (const name of [/提取误差棒/, /虚线断点桥接/]) {
      const checkbox = screen.getByRole('checkbox', { name })
      expect(checkbox).toBeChecked()
      fireEvent.click(checkbox)
    }
    fireEvent.click(screen.getByLabelText('Method A #0072B2'))
    fireEvent.click(screen.getByText('CV 像素级提取'))
    await waitFor(() => expect(body('/extract').options).toMatchObject({ extract_error_bars: false, bridge_dashed_gaps: false }))
    expect(body('/extract').series_specs[0].color_hex).toBe('#0072B2')
    fireEvent.change(screen.getByLabelText('图表类型'), { target: { value: 'bar' } })
    expect(screen.queryByRole('checkbox', { name: /虚线断点桥接/ })).toBeNull()
  })

  it('copies and downloads long/wide CSV and all three reproduction formats verbatim', async () => {
    const read = captureDownloads()
    await demo()
    await waitFor(() => expect(screen.getByText('复制 CSV')).toBeEnabled())
    const formats = [
      ['长表 CSV', 'csv', 'chart.csv', output.csv], ['宽表 CSV', 'csv', 'chart_wide.csv', output.csv_wide],
      ['Matplotlib', 'py', 'reproduce_chart.py', output.matplotlib_code],
      ['R', 'R', 'reproduce_chart.R', output.r_code], ['LaTeX', 'tex', 'reproduce_chart.tex', output.latex_pgfplots_code],
    ]
    for (const [tab, ext, name, content] of formats) {
      fireEvent.click(screen.getByText(tab))
      await act(async () => { fireEvent.click(screen.getByText(ext === 'csv' ? '复制 CSV' : '复制代码')) })
      expect(copy).toHaveBeenLastCalledWith(content)
      fireEvent.click(screen.getByText('下载 .' + ext))
      expect(await read(name)).toBe(content)
    }
  })

  it('computes the CSV digest and reopens an audit bundle without replacing the loaded image', async () => {
    const { webcrypto } = await vi.importActual<{ webcrypto: Crypto }>('node:crypto')
    vi.stubGlobal('crypto', webcrypto)
    const read = captureDownloads()
    const y = await demo()
    fireEvent.change(y, { target: { value: '62.5' } })
    fireEvent.blur(y)
    fireEvent.click(screen.getByText('溯源'))
    const hash = '31f269d81b7bad37f8ac8855bfcff37a308bb30a6eb8dd8ad2775eca428d2d57'
    await screen.findByText(hash)
    expect(screen.getByText('1 · 100.0%')).toBeVisible()
    await act(async () => { fireEvent.click(screen.getByText('复制 JSON')) })
    expect(copy).toHaveBeenCalledWith(output.provenance_json)
    fireEvent.click(screen.getByText(/下载溯源审计包/))
    const saved = await read('chart.chartsight.json')
    expect(JSON.parse(saved)).toMatchObject({
      project: body('/export'), provenance: JSON.parse(output.provenance_json), csv_sha256: hash,
      extraction: { series_specs: [spec], options: { extract_error_bars: true } },
    })
    fireEvent.click(screen.getByText('数据表'))
    fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
    expect(screen.getByLabelText('Method A #1 Y')).toHaveValue(75)
    const input = screen.getByLabelText('会话文件')
    const load = (raw: string) => fireEvent.change(input, { target: { files: [new File([raw], 'test.chartsight.json')] } })
    load('{"calibration":{}}')
    await screen.findByText(/无法打开会话/, { selector: '.toast' })
    expect(screen.getByLabelText('Method A #1 Y')).toHaveValue(75)
    load(saved)
    await screen.findByText(/已恢复会话/, { selector: '.toast' })
    expect(screen.getByLabelText('Method A #1 Y')).toHaveValue(62.5)
    expect(screen.getByRole('img', { name: 'Loss' })).toHaveAttribute('src', image.image_url)
  })

  it('shows distinguishable markers and edits a whisker vertically as one undo step', async () => {
    const first = extraction.series[0]
    responses['/extract'] = { ...extraction, series: [
      { ...first, points: [{ ...first.points[0], py_err_low: 140, py_err_high: 60, y_err_low: 65, y_err_high: 85 }] },
      ...[2,3,4].map(i => ({ ...first, id: 's' + i, name: 'Series ' + i })),
    ] }
    responses['/export'] = { ...output, accessibility: { ...output.accessibility, statistics: [
      { ...output.accessibility.statistics[0], std_y: 8.2, slope: 0, pearson_r: .98, has_error_bars: true },
    ] } }
    await demo()
    expect([...document.querySelectorAll('.sheet [data-marker]')].map(n => n.getAttribute('data-marker')))
      .toEqual(['circle', 'square', 'triangle', 'diamond'])
    fireEvent.change(screen.getByLabelText('按系列筛选'), { target: { value: 's4' } })
    expect(document.querySelector('.data-table [data-marker]')).toHaveAttribute('data-marker', 'diamond')
    fireEvent.change(screen.getByLabelText('按系列筛选'), { target: { value: '' } })
    const toggle = screen.getByText('显示误差棒')
    expect(document.querySelectorAll('.cap')).toHaveLength(2)
    fireEvent.click(toggle)
    expect(document.querySelector('.whisker')).toBeNull()
    fireEvent.click(toggle)
    vi.stubGlobal('PointerEvent', MouseEvent)
    const surface = screen.getByRole('group', { name: /方向键移动/ })
    surface.setPointerCapture = vi.fn()
    const cap = screen.getByRole('button', { name: /下误差限 65/ })
    fireEvent.pointerDown(cap, { clientX: 100, clientY: 50 })
    fireEvent.pointerMove(surface, { clientX: 150, clientY: 97 })
    await waitFor(() => expect(screen.getByText('52.5')).toBeInTheDocument())
    fireEvent.pointerMove(surface, { clientX: 250, clientY: 144 })
    fireEvent.pointerUp(surface)
    expect(screen.getByText('40')).toBeVisible()
    await waitFor(() => expect(body('/export')?.series[0].points[0]).toMatchObject({
      px: 150, py: 100, py_err_low: 240, py_err_high: 60, y_err_low: 40, y_err_high: 85, manually_adjusted: true,
    }))
    fireEvent.click(screen.getByRole('button', { name: /撤销/ }))
    expect(screen.getByText('65')).toBeVisible()
    expect(screen.getByRole('button', { name: /撤销/ })).toBeDisabled()
    fireEvent.keyDown(screen.getByRole('button', { name: /上误差限/ }), { key: 'ArrowUp', shiftKey: true })
    expect(screen.getByText('85.25')).toBeVisible()
    fireEvent.click(screen.getByText('无障碍'))
    await screen.findByText('Pearson r')
    expect(screen.getByText('0.98')).toBeVisible()
    expect(screen.getByText('8.2')).toBeVisible()
    const table = screen.getByRole('table', { name: /无障碍数据表/ })
    expect(within(table).getByRole('columnheader', { name: 'Y-' })).toBeVisible()
    expect(within(table).getByRole('columnheader', { name: 'Y+' })).toBeVisible()
    expect(within(table).getByText('85.25')).toBeVisible()
  })

  it('applies a calibration-only session to the current pixels and clears stale OCR fits', async () => {
    const first = extraction.series[0]
    responses['/extract'] = { ...extraction, series: [
      { ...first, points: [{ ...first.points[0], py_err_low: 200, py_err_high: 0, y_err_low: 50, y_err_high: 100 }] },
    ] }
    await demo()
    const log = { ...calibration, y_scale: 'log10', y1: { ...calibration.y1, value: .01 } }
    const file = new File([JSON.stringify({ calibration: log })], 'axes.json')
    fireEvent.drop(window, { dataTransfer: { files: [file] } })
    await waitFor(() => expect(body('/export')?.series[0].points[0]).toMatchObject({
      y: 10, y_err_low: 1, y_err_high: 100, py_err_low: 200, py_err_high: 0, manually_adjusted: false,
    }))
    expect(body('/export').metrics).toMatchObject({ matched_ticks_y: 0, r2_y: null, rms_residual_px_y: null })
    expect(screen.queryByText(/Y 拟合/)).toBeNull()
  })

  it('synchronizes the playhead with the audio clock and cancels playback on stop or tab change', async () => {
    const first = extraction.series[0]
    const p = first.points[0]
    responses['/extract'] = { ...extraction, series: [first, { ...first, id: 's2', name: 'Method B',
      points: [{ ...p, id: 'right', px: 300, y: 300 }, { ...p, id: 'left', px: 50, y: 10 }] }] }
    let time = 0
    const close = vi.fn(async () => {})
    const ramp = vi.fn()
    const oscillators: { type: string; frequency: { value: number } }[] = []
    vi.stubGlobal('AudioContext', class {
      get currentTime() { return time }
      close = close
      resume = async () => {}
      createGain() { return { gain: { setValueAtTime: vi.fn(), linearRampToValueAtTime: ramp }, connect: vi.fn() } }
      createBiquadFilter() { return { frequency: {}, Q: {}, connect: vi.fn() } }
      createOscillator() {
        const osc = { type: '', frequency: { value: 0 }, start: vi.fn(), stop: vi.fn(), connect: vi.fn() }
        oscillators.push(osc)
        return osc
      }
    })
    await demo()
    fireEvent.click(screen.getByText('无障碍'))
    fireEvent.change(await screen.findByLabelText('听图系列'), { target: { value: 's2' } })
    fireEvent.change(screen.getByLabelText('听图速度'), { target: { value: '2' } })
    vi.useFakeTimers()
    try {
      await act(async () => { fireEvent.click(screen.getByText('播放听图')) })
      expect(oscillators).toMatchObject([{ type: 'triangle', frequency: { value: 220 } }, { frequency: { value: 880 } }])
      time = .05
      await act(() => vi.advanceTimersByTimeAsync(20))
      expect(document.querySelector('.playhead line')).toHaveAttribute('x1', '50')
      time = .16
      await act(() => vi.advanceTimersByTimeAsync(20))
      expect(document.querySelector('.playhead line')).toHaveAttribute('x1', '300')
      fireEvent.click(screen.getByText('停止听图'))
      expect(document.querySelector('.playhead')).toBeNull()
      expect(ramp).toHaveBeenLastCalledWith(0, time + .018)
      await act(async () => { fireEvent.click(screen.getByText('播放听图')) })
      fireEvent.click(screen.getByText('数据表'))
      await act(() => vi.advanceTimersByTimeAsync(100))
      expect(close).toHaveBeenCalledTimes(2)
      expect(document.querySelector('.playhead')).toBeNull()
    } finally { vi.useRealTimers() }
  })

  it('selects PDF regions from both the overlay and chips for one-click cropping', async () => {
    render(<App/>)
    fireEvent.drop(window, { dataTransfer: { files: [new File(['pdf'], 'paper.pdf')] } })
    const chip = await screen.findByRole('button', { name: 'Figure 1' })
    fireEvent.click(screen.getByRole('button', { name: '框选 Figure 2' }))
    expect(screen.getByLabelText('height %')).toHaveValue(23)
    fireEvent.click(chip)
    expect(screen.getByLabelText('height %')).toHaveValue(36)
    fireEvent.click(screen.getByText('裁剪选中图表'))
    await screen.findByLabelText('Method A #1 Y')
    expect(body('/pdf/paper/crop')).toEqual({ page_num: 1, dpi: 220, crop: { x: .08, y: .12, width: .84, height: .36 } })
  })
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
      category_labels: [], options: { num_samples: 25, min_blob_area: 12, extract_error_bars: true, bridge_dashed_gaps: true },
    })
    expect(body('/export')).toEqual({
      image_id: 'i1', metadata: analysis.metadata, calibration, metrics: analysis.metrics, language: 'zh', series: extraction.series,
    })
    fireEvent.click(screen.getByText('宽表 CSV'))
    await act(async () => { fireEvent.click(screen.getByText('复制 CSV')) })
    expect(copy).toHaveBeenCalledWith(output.csv_wide)
    const tabs = within(screen.getByRole('tablist')).getAllByRole('tab')
    expect(tabs.map(el => el.textContent)).toEqual(['数据表','Matplotlib','R','LaTeX','无障碍','溯源'])
    fireEvent.click(tabs[1])
    expect(screen.getByRole('tabpanel')).toHaveTextContent(output.matplotlib_code)
    fireEvent.keyDown(tabs[1], { key: 'ArrowRight' })
    expect(tabs[2]).toHaveFocus()
    expect(screen.getByRole('tabpanel')).toHaveTextContent(output.r_code)
    fireEvent.click(tabs[3])
    expect(screen.getByRole('tabpanel')).toHaveTextContent(output.latex_pgfplots_code)
    fireEvent.click(tabs[4])
    expect(screen.getByText(/AudioContext/)).toBeVisible()
    expect(screen.getByText('播放听图')).toBeDisabled()
    expect(screen.getByText('Loss over time')).toBeVisible()
    expect(within(screen.getByRole('tabpanel')).getByText('波动')).toBeVisible()
    const table = screen.getByRole('table', { name: 'Loss · 无障碍数据表' })
    expect(table.querySelector('caption')).toBeVisible()
    expect(within(table).getByRole('rowheader')).toHaveAttribute('scope','row')
    expect(table.querySelectorAll('th[scope=col]')).toHaveLength(4)
    expect(document.getElementById('server-html')).toBeNull()
    await act(async () => { fireEvent.click(screen.getByText('复制替代文本')) })
    expect(copy).toHaveBeenLastCalledWith(output.accessibility.short_alt)
    await act(async () => { fireEvent.click(screen.getByText('复制 Markdown 长描述')) })
    expect(copy).toHaveBeenLastCalledWith(output.accessibility.long_description_md)
    await act(async () => { fireEvent.click(screen.getByText('复制无障碍 ARIA HTML')) })
    expect(copy).toHaveBeenCalledWith(output.accessibility.aria_html)
    fireEvent.keyDown(tabs[4], { key: 'End' })
    expect(tabs[5]).toHaveFocus()
    expect(screen.getByRole('tabpanel')).toHaveTextContent('chartsight-provenance/v2')
    fireEvent.keyDown(tabs[5], { key: 'ArrowRight' })
    expect(tabs[0]).toHaveAttribute('aria-selected','true')
  })

  it('synchronizes table edits, marker selection, history and export language', async () => {
    const y = await demo()
    fireEvent.click(y)
    expect(document.querySelector('.selection-ring')).toBeInTheDocument()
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

  it('checks the 24 MP limit before sending decodable images', async () => {
    const close = vi.fn()
    vi.stubGlobal('createImageBitmap', async () => ({ width: 6000, height: 4001, close }))
    render(<App/>)
    await screen.findByText('服务在线')
    fireEvent.drop(window, { dataTransfer: { files: [new File([], 'chart.png')] } })
    await screen.findByText(/2400 万像素/, { selector: '.toast' })
    expect(close).toHaveBeenCalledOnce()
    expect(request.mock.calls.map(([url]) => url)).toEqual(['/api/v1/health', '/api/v1/demos'])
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
