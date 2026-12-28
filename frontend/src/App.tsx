import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, CheckCircle2, X } from 'lucide-react'
import { api } from './api/client'
import { Stepper, TopBar } from './components/TopBar'
import { CalibrationPanel } from './components/CalibrationPanel'
import { VerificationCanvas } from './components/VerificationCanvas'
import { OutputWorkbench } from './components/OutputWorkbench'
import { PdfCropModal } from './components/PdfCropModal'
import { extractionSettings, initialModel, translatePoint, translator, updatePoint, type Edit, type Mode, type Model, type Selection } from './model'
import { dataToPixel, pixelToData, withTickFit } from './utils/calibration'
import { readSession, restoreSession } from './utils/session'
import type {
  ChartProjectState, DemoInfo, ExportResponse, ExtractedPoint, HealthResponse, Language,
  PdfUploadResponse, PixelPoint, UploadImageResponse,
} from './types/api'

const fallback: DemoInfo[] = [
  { id: 'demo_line', chart_type: 'line', name: 'Line', description: '' },
  { id: 'demo_bar', chart_type: 'bar', name: 'Bar', description: '' },
  { id: 'demo_scatter', chart_type: 'scatter', name: 'Scatter', description: '' },
  { id: 'demo_error_bar', chart_type: 'bar', name: 'Error bars', description: '' },
  { id: 'demo_log_mono', chart_type: 'line', name: 'Mono / log', description: '' },
]
type History = { past: Model[]; present: Model; future: Model[] }
const fresh = (present: Model): History => ({ past: [], present, future: [] })
const append = (past: Model[], m: Model) => [...past.slice(-79), m]

export default function App() {
  const [language, setLanguage] = useState<Language>('zh')
  const t = translator(language)
  const [dark, setDark] = useState(false)
  const [health, setHealth] = useState<HealthResponse | null>()
  const [demos, setDemos] = useState(fallback)
  const [pdf, setPdf] = useState<PdfUploadResponse>()
  const [step, setStep] = useState('')
  const busy = !!step
  const [notice, setNotice] = useState({ message: '', error: false })
  const [warnings, warn] = useState<string[]>([])
  const [mode, setMode] = useState<Mode>('drag')
  const [activeId, activate] = useState('')
  const [selection, selectPoint] = useState<Selection | null>(null)
  const [sonifyPoint, setSonifyPoint] = useState<Selection | null>(null)
  const [history, setHistory] = useState(() => fresh(initialModel()))
  const { present: model, past, future } = history
  const { image, metadata, calibration, metrics, series, specs } = model
  const active = specs.find(s => s.id === activeId)?.id ?? specs[0]?.id
  const [exported, save] = useState<{ project: ChartProjectState; result: ExportResponse }>()
  const [dropping, setDropping] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const sessionInput = useRef<HTMLInputElement>(null)
  const live = useRef(false)
  const [dragging, setDragging] = useState(false)
  const messages: Record<string, string> = {
    load: t('正在载入图表…', 'Loading chart…'), analyze: t('正在定位坐标轴…', 'Detecting axes…'),
    extract: t('正在提取数据…', 'Extracting points…'), sample: t('正在取色…', 'Sampling color…'),
  }
  const status = messages[step] || notice.message

  function notify(message: string, error = false) { setNotice({ message, error }) }
  function report(e: unknown) {
    notify(t('请求失败，请检查文件与后端服务。', 'Request failed. Check the file and backend service. ') +
      (e instanceof Error ? e.message : ''), true)
  }
  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null))
    api.demos().then(r => { if (r.demos.length) setDemos(r.demos) }).catch(() => setDemos(fallback))
  }, [])
  useEffect(() => {
    document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en'
    document.title = 'ChartSight — ' + translator(language)('科研图表 CV 精确校准与无障碍还原', 'Scientific chart calibration & accessibility')
  }, [language])
  useEffect(() => {
    if (!notice.message || notice.error) return
    const timer = setTimeout(() => setNotice({ message: '', error: false }), 3200)
    return () => clearTimeout(timer)
  }, [notice])

  const project = useMemo<ChartProjectState | null>(() => image && metrics && series.length ?
    { image_id: image.image_id, metadata, calibration, metrics, series, language } : null,
  [image, metadata, calibration, metrics, series, language])
  useEffect(() => {
    if (!project || dragging || busy) return
    const controller = new AbortController()
    const { signal } = controller
    const timer = setTimeout(() => {
      api.export(project, signal).then(result => {
        if (!signal.aborted) save({ project, result })
      }).catch(e => { if (!signal.aborted) report(e) })
    }, 250)
    return () => { clearTimeout(timer); controller.abort() }
  }, [project, dragging, busy])

  const edit: Edit = (patch, moving = false) => {
    const merge = moving && live.current
    live.current = moving
    if (moving) setDragging(true)
    setHistory(h => ({
      past: merge ? h.past : append(h.past, h.present),
      present: { ...h.present, ...patch }, future: [],
    }))
  }
  function endDrag() { live.current = false; setDragging(false) }
  function select(s: Selection | null) {
    selectPoint(s)
    if (s) activate(s.seriesId)
  }
  function travel(back: boolean) {
    if (busy || live.current || !(back ? past : future).length) return
    select(null)
    setHistory(back
      ? { past: past.slice(0, -1), present: past[past.length-1], future: [model, ...future] }
      : { past: append(past, model), present: future[0], future: future.slice(1) })
    notify(back ? t('已撤销', 'Undone') : t('已重做', 'Redone'))
  }

  async function run(action: () => Promise<void>) {
    if (busy || live.current) return
    notify('')
    setStep('load')
    try { await action() }
    catch (e) { report(e) }
    finally { setStep('') }
  }
  async function extract(current: Model, reset = false, previous: string[] = []) {
    setStep('extract')
    const response = await api.extract({
      image_id: current.image!.image_id, chart_type: current.metadata.chart_type,
      calibration: current.calibration, ...extractionSettings(current),
    })
    const next = { ...current, series: response.series, metrics: withTickFit(response.metrics, current.metrics) }
    if (reset) setHistory(fresh(next))
    else edit(next)
    select(null)
    setMode('drag')
    warn([...new Set([...previous, ...response.warnings])])
    const total = response.series.reduce((n, s) => n + s.points.length, 0)
    notify(t('提取完成，共 ' + total + ' 个数据点', 'Extracted ' + total + ' points'))
  }
  async function analyze(current: Model, automatic = false) {
    setStep('analyze')
    const r = await api.analyze({
      image_id: current.image!.image_id, chart_type_hint: automatic ? null : current.metadata.chart_type,
    })
    const next = {
      ...current, box: r.plot_box, calibration: r.calibration, metrics: r.metrics,
      metadata: r.metadata, specs: r.detected_series, labels: r.category_labels, series: [],
    }
    select(null)
    activate(r.detected_series[0]?.id ?? '')
    warn(r.warnings)
    if (automatic) {
      setHistory(fresh(next))
      await extract(next, true, r.warnings)
    } else {
      edit(next)
      notify(t('坐标轴已定位，请核对后提取。', 'Axes detected. Review and extract.'))
    }
  }
  async function loadImage(image: UploadImageResponse) {
    const current = initialModel(image)
    setHistory(fresh(current))
    setMode('drag')
    select(null)
    warn([])
    await analyze(current, true)
  }
  function openSession(file?: File) {
    if (!image) return notify(t('请先导入会话对应的图表图片。', 'Load the matching chart image first.'), true)
    if (!file) return sessionInput.current?.click()
    void run(async () => {
      try {
        const restored = restoreSession(await readSession(file), { ...model, image })
        edit(restored.model)
        if (restored.language) setLanguage(restored.language)
        select(null)
        activate(restored.model.specs[0]?.id ?? '')
        setMode('drag')
        warn([])
        notify(t('已恢复会话，请核对图像与校准。', 'Session restored. Check the image and calibration.'))
      } catch {
        notify(t('无法打开会话，请检查 JSON、校准数据和图像尺寸。', 'Check session JSON, calibration and image dimensions.'), true)
      }
    })
  }
  function uploadFile(file: File) {
    if (/\.json$/i.test(file.name)) return openSession(file)
    const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name)
    if (!isPdf && !/\.(png|jpe?g|webp)$/i.test(file.name) && !/^image\/(png|jpeg|webp)$/.test(file.type)) {
      notify(t('请选择 PNG、JPG、WebP 或 PDF。', 'Choose PNG, JPG, WebP or PDF.'), true)
      return
    }
    if (file.size > 20 * 1024 * 1024) {
      notify(t('图片和 PDF 文件不能超过 20 MB。', 'Images and PDFs must be 20 MB or smaller.'), true)
      return
    }
    void run(async () => {
      if (isPdf) return setPdf(await api.uploadPdf(file))
      if (typeof createImageBitmap === 'function') {
        const bitmap = await createImageBitmap(file).catch(() => null)
        if (bitmap) {
          const pixels = bitmap.width * bitmap.height
          bitmap.close()
          if (pixels > 24_000_000) return notify(t('图片不能超过 2400 万像素。', 'Images must be 24 MP or smaller.'), true)
        }
      }
      await loadImage(await api.upload(file))
    })
  }
  function sample(pixel: PixelPoint) {
    void run(async () => {
      const { color_hex } = await api.sample({ image_id: image!.image_id, ...pixel, radius: 2 })
      const id = crypto.randomUUID()
      const name = t('系列 ', 'Series ') + (specs.length + 1)
      edit({ specs: [...specs, { id, name, color_hex, tolerance: 35 }] })
      select(null)
      activate(id)
      setMode('add')
      notify(t('已添加系列，可点击加点或重新提取。', 'Series added. Click to add points or extract again.'))
    })
  }
  function add(pixel: PixelPoint) {
    const spec = specs.find(s => s.id === active)
    if (!spec || !metrics) return notify(t('请先校准并选择系列。', 'Calibrate and select a series first.'), true)
    const existing = series.find(s => s.id === active)
    const points = existing?.points ?? []
    const values = pixelToData(pixel.px, pixel.py, calibration)
    const index = calibration.x_is_categorical ? Math.max(-1, ...points.map(p => p.x)) + 1 : values.x
    const point: ExtractedPoint = {
      id: crypto.randomUUID(), ...pixel, x: index, y: values.y, confidence: 1,
      y_err_low: null, y_err_high: null, py_err_low: null, py_err_high: null,
      label: calibration.x_is_categorical ? model.labels[index] ?? String(index) : null, manually_adjusted: true,
    }
    const next = [...points, point]
    if (metadata.chart_type === 'line') next.sort((a,b) => a.px - b.px)
    edit({ series: existing ? series.map(s => s === existing ? { ...s, points: next } : s)
      : [...series, { id: spec.id, name: spec.name, color_hex: spec.color_hex, points: next }] })
    select({ seriesId: spec.id, pointId: point.id })
  }
  function change(target: Selection, patch: Partial<ExtractedPoint> | null) {
    const p = series.find(s => s.id === target.seriesId)?.points.find(q => q.id === target.pointId)
    if (!p || busy) return
    if (patch && ('x' in patch || 'y' in patch)) {
      if (!metrics) return notify(t('请先修正校准。', 'Correct calibration first.'), true)
      const { px, py } = dataToPixel({ ...p, ...patch }, calibration)
      if (!(px >= -1e-6 && px <= image!.width + 1e-6 && py >= -1e-6 && py <= image!.height + 1e-6)) {
        return notify(t('数值超出图像范围或刻度无效。', 'Value outside image or invalid scale.'), true)
      }
      patch = { ...patch, px, py, ...translatePoint(model, p, { px, py }) }
    }
    edit({ series: updatePoint(model, target, patch) })
    if (!patch) select(null)
  }

  useEffect(() => {
    if (pdf) return
    function key(e: KeyboardEvent) {
      if ((e.target as HTMLElement)?.closest?.('input,textarea,select,[contenteditable=true]') || busy || live.current) return
      const key = e.key.toLowerCase()
      if ((e.ctrlKey || e.metaKey) && (key === 'z' || key === 'y')) {
        e.preventDefault()
        travel(key === 'z' && !e.shiftKey)
      } else if (selection && (key === 'delete' || key === 'backspace')) {
        e.preventDefault()
        change(selection, null)
      }
    }
    function paste(e: ClipboardEvent) {
      const file = e.clipboardData?.files?.[0] ?? Array.from(e.clipboardData?.items ?? []).find(i => i.kind === 'file')?.getAsFile()
      if (file) { e.preventDefault(); uploadFile(file) }
    }
    function over(e: DragEvent) { e.preventDefault(); setDropping(true) }
    function leave(e: DragEvent) { if (!e.relatedTarget) setDropping(false) }
    function drop(e: DragEvent) {
      e.preventDefault()
      setDropping(false)
      const file = e.dataTransfer?.files[0]
      if (file) uploadFile(file)
    }
    window.addEventListener('keydown', key)
    window.addEventListener('paste', paste)
    window.addEventListener('dragover', over)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('paste', paste)
      window.removeEventListener('dragover', over)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  })
  const shared = {
    t, demos, busy, upload: () => input.current?.click(),
    load: (id: string) => void run(async () => loadImage(await api.load(id))),
  }
  const result = exported?.project === project ? exported.result : null
  const stage = !image ? 1 : step === 'analyze' || !metrics ? 2 : step === 'extract' ? 3 : result ? 4 : series.length ? 3 : 2
  return <div className={'studio' + (dark ? ' dark' : '')}>
    <a className="skip-link" href="#main-content">{t('跳过导航直达工作区', 'Skip to workspace')}</a>
    <input type="file" hidden ref={input} accept=".png,.jpg,.jpeg,.webp,.pdf"
      onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) uploadFile(file) }}/>
    <input type="file" hidden ref={sessionInput} accept=".json" aria-label={t('会话文件', 'Session file')}
      onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) openSession(file) }}/>
    <TopBar {...shared} language={language} setLanguage={setLanguage} dark={dark} toggle={() => setDark(!dark)}
      health={health} openSession={() => openSession()}/>
    <Stepper t={t} stage={stage}/>
    <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">{status} {warnings.join(' ')}</div>
    {warnings.length > 0 && <div className="warning"><AlertCircle/>{warnings.join(' ')}
      <button className="icon" onClick={() => warn([])} aria-label={t('关闭警告', 'Dismiss warnings')}><X/></button></div>}
    <main id="main-content" tabIndex={-1}>
      <CalibrationPanel t={t} model={model} edit={edit} step={step} active={active} activate={activate}
        analyze={() => run(() => analyze(model))} extract={() => run(() => extract(model))} sample={() => setMode('sample')}/>
      <VerificationCanvas key={image?.image_id} {...shared} model={model} edit={edit} mode={mode} setMode={setMode}
        active={active} selected={selection} select={select} add={add} sample={sample} status={status} endDrag={endDrag} sonifyPoint={sonifyPoint}
        undo={past.length ? () => travel(true) : undefined} redo={future.length ? () => travel(false) : undefined}/>
      <OutputWorkbench key={image?.image_id + '-out'} t={t} language={language} series={series} title={metadata.title}
        selected={selection} select={select} change={change} busy={busy} notify={notify}
        result={result} project={project} model={model} onPointChange={setSonifyPoint}/>
    </main>
    {notice.message && !busy && <div className={'toast' + (notice.error ? ' error' : '')}>
      {notice.error ? <AlertCircle/> : <CheckCircle2/>}{notice.message}
      <button className="icon" aria-label={t('关闭通知', 'Dismiss notification')} onClick={() => notify('')}><X/></button>
    </div>}
    {dropping && <div className="dropping">{t('松开以导入图表', 'Drop to import chart')}</div>}
    {pdf && <PdfCropModal t={t} pdf={pdf} close={() => setPdf(undefined)} importPage={(page_num, crop) => {
      setPdf(undefined)
      void run(async () => loadImage(await api.crop(pdf.pdf_id, { page_num, dpi: 220, crop })))
    }}/>}
  </div>
}
