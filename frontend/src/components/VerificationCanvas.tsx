import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import {
  BoxSelect, Contrast, Eye, Hand, LoaderCircle, Maximize, Minus, MousePointer2, Pipette, Plus,
  Redo2, Scan, Undo2, CirclePlus, MoveVertical,
} from 'lucide-react'
import { anchors, fmt, moveTarget, type DemoProps, type Edit, type Mode, type Model, type Selection, type Target, type Translate } from '../model'
import type { PixelPoint } from '../types/api'
import { pixelToData } from '../utils/calibration'
import { StartCanvas } from './StartCanvas'
import { SeriesMarker, SeriesSymbol } from './SeriesMarker'

interface Props extends DemoProps {
  model: Model
  edit: Edit
  active?: string
  mode: Mode
  setMode: (mode: Mode) => void
  selected: Selection | null
  select: (s: Selection | null) => void
  add: (pixel: PixelPoint) => void
  sample: (pixel: PixelPoint) => void
  undo?: () => void
  redo?: () => void
  endDrag: () => void
  status: string
  sonifyPoint?: Selection | null
}

const clamp = (n: number, max: number) => Math.max(0, Math.min(n, max))
const reset = { zoom: 1, x: 0, y: 0 }
type Gesture = { id: number; x: number; y: number; target?: Target; origin: PixelPoint }

function Tool({ title, action, children, pressed, disabled }: {
  title: string; action?: () => void; children: ReactNode; pressed?: boolean; disabled?: boolean
}) {
  return <button className="icon" type="button" title={title} aria-label={title}
    disabled={disabled} aria-pressed={pressed} onClick={action}>{children}</button>
}

function Loupe({ pixel, source, coords, left }: {
  pixel: PixelPoint; source: HTMLImageElement; coords: string; left: boolean
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useLayoutEffect(() => {
    if (!source.naturalWidth) return
    const ctx = canvas.current?.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, 156, 120)
    ctx.imageSmoothingEnabled = false
    ctx.drawImage(source, 78 - pixel.px * 4, 60 - pixel.py * 4, source.naturalWidth * 4, source.naturalHeight * 4)
    ctx.beginPath()
    ctx.moveTo(0, 60.5); ctx.lineTo(156, 60.5)
    ctx.moveTo(78.5, 0); ctx.lineTo(78.5, 120)
    ctx.strokeStyle = '#B91C1C'
    ctx.stroke()
  }, [source, pixel])
  return <div className={'loupe ' + (left ? 'left' : '')} aria-hidden="true">
    <canvas width="156" height="120" ref={canvas}/><b>4×</b>
    <div>px ({pixel.px.toFixed(2)}, {pixel.py.toFixed(2)})<br/>xy {coords}</div>
  </div>
}

function barBaseline({ calibration, metrics, box }: Model) {
  const { y1, y2, y_scale } = calibration
  const bottom = box.y + box.height
  if (!metrics || y_scale !== 'linear' || y1.value === y2.value ||
      Math.min(y1.value, y2.value) > 0 || Math.max(y1.value, y2.value) < 0) return bottom

  const t = -y1.value / (y2.value - y1.value)
  const zero = y1.py + t * (y2.py - y1.py)
  return Math.max(box.y, Math.min(zero, bottom))
}

function Overlay({ model, scale, selected, box, bars, t, start, nudge, select, enabled }: {
  bars: boolean
  model: Model; scale: number; selected: Selection | null; box: boolean; t: Translate
  start: (e: PointerEvent, target: Target, p: PixelPoint) => void
  nudge: (target: Target, p: PixelPoint) => void
  select: Props['select']; enabled: boolean
}) {
  const { calibration: c, metadata, series, image } = model
  if (!image) return null
  const baseline = metadata.chart_type === 'bar' ? barBaseline(model) : null
  function handle(target: Target, p: PixelPoint, label: string) {
    return {
      role: 'button', tabIndex: enabled ? 0 : -1, 'aria-label': label,
      className: typeof target !== 'string' && target.cap ? 'handle cap' : 'handle', transform: 'translate(' + p.px + ' ' + p.py + ') scale(' + 1 / scale + ')',
      onPointerDown: (e: PointerEvent) => start(e, target, p),
      onFocus: () => select(typeof target === 'string' ? null : target),
      onKeyDown: (e: React.KeyboardEvent) => {
        const d = e.shiftKey ? 1 : 0.25
        const delta: Record<string, number[]> = { ArrowLeft: [-d, 0], ArrowRight: [d, 0], ArrowUp: [0, -d], ArrowDown: [0, d] }
        if (!delta[e.key]) return
        e.preventDefault()
        if (!enabled || (typeof target !== 'string' && target.cap && !delta[e.key][1])) return
        nudge(target, { px: p.px + delta[e.key][0], py: p.py + delta[e.key][1] })
      },
    }
  }
  return <>
    {box && <rect {...model.box} fill="none" stroke="var(--accent)" strokeWidth="1.2" strokeDasharray="6 4" vectorEffect="non-scaling-stroke"/>}
    {series.map((s,index) => <g key={s.id} className="trace" fill={s.color_hex} stroke={s.color_hex}>
      {metadata.chart_type === 'line' && <polyline points={s.points.map(p => p.px + ',' + p.py).join(' ')}
        strokeOpacity=".64" fill="none" strokeWidth="2.5" vectorEffect="non-scaling-stroke"/>}
      {s.points.map(p => {
        const target = { seriesId: s.id, pointId: p.id }
        const marked = selected?.seriesId === s.id && selected.pointId === p.id
        const label = s.name + ' ' + (p.label ?? p.x) + ', ' + p.y
        return <g key={p.id}>
          {bars && (p.py_err_low != null || p.py_err_high != null) &&
            <line className="whisker" x1={p.px} x2={p.px} y1={p.py_err_low ?? p.py} y2={p.py_err_high ?? p.py}
              strokeWidth="1.8" vectorEffect="non-scaling-stroke" pointerEvents="none"/>}
          <g {...handle(target, p, label)}>
            {baseline !== null && <path d={'M0 0V' + (baseline - p.py) * scale + 'M-10 0H10'} strokeWidth="3" strokeOpacity=".8" pointerEvents="none"/>}
            {marked && <circle r="11" stroke="var(--accent)" strokeWidth="2.5" fill="none" className="selection-ring"/>}
            <g stroke="white" strokeWidth="1.35"><SeriesMarker index={index}/></g>
            <circle r="8" fill="transparent" stroke="none"/>
          </g>
          {bars && (['py_err_low', 'py_err_high'] as const).map(cap => {
            const py = p[cap]
            if (py == null) return null
            const name = cap === 'py_err_low' ? t('下误差限', 'Lower bound') : t('上误差限', 'Upper bound')
            const value = cap === 'py_err_low' ? p.y_err_low : p.y_err_high
            return <g key={cap} {...handle({ ...target, cap }, { px: p.px, py }, label + ' · ' + name + ' ' + fmt(value))}>
              <path d="M-9 0H9" strokeWidth="2"/>
              <path d={Math.abs(py - p.py)*scale < 7 ? 'M-11 0H-5M5 0H11' : 'M-11 0H11'}
                stroke="transparent" strokeWidth="10"/>
              <title>{name} · {t('上下拖动或用方向键微调', 'Drag vertically or use arrow keys')}</title>
            </g>
          })}
        </g>
      })}
    </g>)}
    {anchors.map(key => {
      const p = c[key]
      const text = key.toUpperCase() + '=' + fmt(p.value)
      const width = text.length * 7 + 12
      const isX = key[0] === 'x'
      const spaceLeft = p.px * scale + 32
      const x = isX ? -width / 2 : spaceLeft > width + 12 ? -width - 12 : 12
      const y = isX ? 12 : -10
      return <g key={key} {...handle(key, p, text)} fill={isX ? 'var(--accent)' : 'var(--indigo)'}>
        <circle r="7" stroke="white" strokeWidth="1.5"/>
        <path d="M-11 0H11M0 -11V11" stroke="var(--anchor-text)" strokeWidth="1.4"/>
        <rect x={x} y={y} width={width} height="20" rx="3" stroke="white"/>
        <text x={x+width/2} y={y+14} fill="var(--anchor-text)" fontSize="11" textAnchor="middle">{text}</text>
        <title>{text + t(' · 方向键微调', ' · Adjust with arrow keys')}</title>
      </g>
    })}
  </>
}

export function VerificationCanvas(props: Props) {
  const { t, mode, model, edit, setMode, selected, select, active, busy, endDrag } = props
  const { image, calibration: c } = model
  const stage = useRef<HTMLDivElement>(null)
  const source = useRef<HTMLImageElement>(null)
  const gesture = useRef<Gesture>()
  const frame = useRef<number>()
  const pending = useRef<() => void>()
  useEffect(() => () => {
    if (frame.current !== undefined) cancelAnimationFrame(frame.current)
  }, [])
  const [size, resize] = useState({ w: 640, h: 500 })
  const [view, setView] = useState(reset)
  const [cursor, point] = useState<PixelPoint>()
  const [drag, dragging] = useState(false)
  const [space, setSpace] = useState(false)
  const [compare, hide] = useState(false)
  const [box, showBox] = useState(true)
  const [bars, showBars] = useState(true)
  const [gray, grayscale] = useState(false)
  const [opacity, fade] = useState(100)
  const pan = space || mode === 'pan'
  const scale = image ? view.zoom * Math.min(Math.max(1, size.w - 76) / image.width, Math.max(1, size.h - 80) / image.height) : 1
  const width = (image?.width ?? 0) * scale
  const height = (image?.height ?? 0) * scale
  const left = (size.w - width) / 2 + view.x
  const top = (size.h - height) / 2 + view.y
  const spec = model.specs.find(s => s.id === active)
  const seriesIndex = model.series.findIndex(s => s.id === active)

  useLayoutEffect(() => {
    const el = stage.current!
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => resize({ w: el.clientWidth, h: el.clientHeight }))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.code !== 'Space') return
      if (e.type === 'keydown') {
        const control = (e.target as HTMLElement)?.closest?.('input, textarea, select, button, summary, dialog')
        if (control && !(control.matches('button') && stage.current?.matches(':hover'))) return
      }
      e.preventDefault()
      setSpace(e.type === 'keydown')
    }
    function release() { hide(false); setSpace(false) }
    window.addEventListener('keydown', key)
    window.addEventListener('keyup', key)
    window.addEventListener('blur', release)
    return () => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('keyup', key)
      window.removeEventListener('blur', release)
    }
  }, [])
  function zoom(factor: number, x = 0, y = 0) {
    setView(v => {
      const z = Math.max(.2, Math.min(24, v.zoom * factor))
      return { zoom: z, x: x + (v.x - x) * z / v.zoom, y: y + (v.y - y) * z / v.zoom }
    })
  }
  useEffect(() => {
    const el = stage.current!
    if (!image) return
    function wheel(e: WheelEvent) {
      e.preventDefault()
      if (gesture.current) return
      const r = el.getBoundingClientRect()
      zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2)
      point(undefined)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [image])

  function bounded(p: PixelPoint) {
    return { px: clamp(p.px, image!.width), py: clamp(p.py, image!.height) }
  }
  function position(e: PointerEvent) {
    const r = stage.current!.getBoundingClientRect()
    const px = (e.clientX - r.left - left) / scale
    const py = (e.clientY - r.top - top) / scale
    return image && px >= 0 && py >= 0 && px <= image.width && py <= image.height ? { px, py } : undefined
  }
  function start(e: PointerEvent, target?: Target, p?: PixelPoint) {
    if (!image || busy || gesture.current || e.button !== 0) return
    if (target && typeof target !== 'string' && !model.metrics) return
    if (target && (pan || mode !== 'drag')) return
    e.stopPropagation()
    if (target) {
      select(typeof target === 'string' ? null : target)
      dragging(true)
      point(p)
    } else if (!pan) {
      const pixel = position(e)
      if (mode === 'add' && pixel) props.add(pixel)
      else if (mode === 'sample' && pixel) props.sample(pixel)
      else select(null)
      return
    }
    if (!target) stage.current?.focus({ preventScroll: true })
    gesture.current = { id: e.pointerId, target, x: e.clientX, y: e.clientY, origin: p ?? { px: view.x, py: view.y } }
    stage.current!.setPointerCapture(e.pointerId)
  }
  function move(e: PointerEvent) {
    if (!image) return
    const g = gesture.current
    if (!g) return point(position(e))
    if (g.id !== e.pointerId) return
    const dx = e.clientX - g.x
    const dy = e.clientY - g.y
    if (!g.target) {
      setView({ ...view, x: g.origin.px + dx, y: g.origin.py + dy })
      return
    }
    const vertical = typeof g.target !== 'string' && g.target.cap
    const pixel = bounded({ px: g.origin.px + (vertical ? 0 : dx / scale), py: g.origin.py + dy / scale })
    // Only project the latest pointer sample per paint. Flush it on release, too.
    const target = g.target
    pending.current = () => {
      point(pixel)
      edit(moveTarget(model, target, pixel), true)
    }
    if (frame.current === undefined) frame.current = requestAnimationFrame(flush)
  }
  function flush() {
    frame.current = undefined
    pending.current?.()
    pending.current = undefined
  }
  function finish(e: PointerEvent) {
    if (!gesture.current || gesture.current.id !== e.pointerId) return
    if (frame.current !== undefined) cancelAnimationFrame(frame.current)
    flush()
    gesture.current = undefined
    dragging(false)
    endDrag()
  }
  function keyboard(e: React.KeyboardEvent) {
    if (e.currentTarget !== e.target || !image || busy) return
    const p = cursor ?? { px: image.width / 2, py: image.height / 2 }
    if (e.key === 'Enter' && (mode === 'add' || mode === 'sample')) {
      e.preventDefault()
      if (mode === 'add') props.add(p)
      else props.sample(p)
      return
    }
    const d = e.shiftKey ? 10 : 1
    const delta: Record<string, number[]> = { ArrowLeft: [-d,0], ArrowRight: [d,0], ArrowUp: [0,-d], ArrowDown: [0,d] }
    if (!delta[e.key]) return
    e.preventDefault()
    const [dx, dy] = delta[e.key]
    if (pan) setView(v => ({ ...v, x: v.x + 10 * dx, y: v.y + 10 * dy }))
    else point(bounded({ px: p.px + dx, py: p.py + dy }))
  }
  const data = cursor && model.metrics ? pixelToData(cursor.px, cursor.py, c) : null
  const coords = data ? '(' + (c.x_is_categorical ? '—' : fmt(data.x)) + ', ' + fmt(data.y) + ')' : '(—, —)'
  const tools: [Mode, string, ReactNode][] = [
    ['drag', t('选择 / 拖拽微调', 'Select / drag'), <MousePointer2/>],
    ['add', t('添加数据点', 'Add point'), <CirclePlus/>],
    ['sample', t('吸管取色', 'Eyedropper'), <Pipette/>],
    ['pan', t('平移画布 (空格)', 'Pan (Space)'), <Hand/>],
  ]
  const compareText = t('按住对比原图', 'Hold to compare')
  const enabled = mode === 'drag' && !pan && !busy && !compare
  // Reuse SVG elements when only the pointer readout or pan offset changes.
  const overlay = useMemo(() => <Overlay model={model} t={t} box={box} bars={bars} selected={selected} scale={scale}
    enabled={enabled} select={select} start={start} nudge={(target, p) => edit(moveTarget(model, target, bounded(p)))}/>,
  [model, t, box, bars, selected, scale, enabled, select, edit, mode, pan])
  const sounding = props.sonifyPoint && model.series.find(s => s.id === props.sonifyPoint?.seriesId)
    ?.points.find(p => p.id === props.sonifyPoint?.pointId)
  const tickPixels = scale * 10 ** Math.ceil(Math.log10(5 / scale))
  const grayLabel = t('打印灰度预览', 'Print grayscale preview')
  return <section className="panel canvas-panel" aria-labelledby="canvas-title">
    <h2 id="canvas-title"><Scan/>{t('交互验证画布', 'Verification canvas')}
      {image && <small title={image.filename}>{image.width} × {image.height} px</small>}
      <span className="zoom">
        <Tool title={t('缩小', 'Zoom out')} disabled={!image} action={() => zoom(.8)}><Minus/></Tool>
        <output>{Math.round(view.zoom * 100)}%</output>
        <Tool title={t('放大', 'Zoom in')} disabled={!image} action={() => zoom(1.25)}><Plus/></Tool>
        <Tool title={t('适应画布', 'Fit')} disabled={!image} action={() => setView(reset)}><Maximize/></Tool>
      </span>
    </h2>
    {image && <fieldset disabled={busy} className="toolbar">
      {tools.map(([m, title, icon]) => <Tool key={m} title={title} pressed={mode === m} action={() => setMode(m)}>{icon}</Tool>)}
      <i/>
      <Tool title={t('撤销', 'Undo') + ' (Ctrl+Z)'} disabled={!props.undo} action={props.undo}><Undo2/></Tool>
      <Tool title={t('重做', 'Redo') + ' (Ctrl+Y)'} disabled={!props.redo} action={props.redo}><Redo2/></Tool>
      <i/>
      <Tool title={t('显示绘图区边框', 'Show plot box')} pressed={box} action={() => showBox(!box)}><BoxSelect/></Tool>
      <label>{t('叠加', 'Overlay')}<input type="range" value={opacity} min="0" max="100" onChange={e => fade(+e.target.value)}/>{opacity}%</label>
      <div className="view-tools">
        <button className="compare" aria-pressed={compare} onPointerDown={e => { e.currentTarget.setPointerCapture(e.pointerId); hide(true) }}
          onLostPointerCapture={() => hide(false)} onPointerUp={() => hide(false)} onBlur={() => hide(false)}
          onKeyDown={e => { if ([' ', 'Enter'].includes(e.key)) hide(true) }} onKeyUp={() => hide(false)}>
          <Eye/>{compareText}
        </button>
        <button className="view-option" aria-pressed={bars} onClick={() => showBars(!bars)}>
          <MoveVertical/>{t('显示误差棒', 'Show error bars')}
        </button>
        <button className="view-option" aria-pressed={gray} onClick={() => grayscale(!gray)} title={grayLabel}>
          <Contrast/>{grayLabel}
        </button>
      </div>
    </fieldset>}
    <div ref={stage} role="group" tabIndex={image ? 0 : undefined} onKeyDown={keyboard}
      aria-label={t('方向键移动，Shift 加速，回车加点或取色', 'Arrows to move, Shift for larger steps, Enter to add or sample')}
      className={'stage ' + (image ? pan ? 'pan' : mode : 'empty')}
      onPointerDown={e => start(e)} onPointerMove={move} onPointerUp={finish} onLostPointerCapture={finish}
      onPointerCancel={finish} onPointerLeave={() => !gesture.current && point(undefined)}>
      {!image ? <StartCanvas {...props}/> : <>
        <div className="sheet" style={{ width, height, left, top }}>
          <span aria-hidden="true" className="ruler horizontal" style={{ backgroundSize: tickPixels + 'px 100%' }}/>
          <span aria-hidden="true" className="ruler vertical" style={{ backgroundSize: '100% ' + tickPixels + 'px' }}/>
          <img style={{ filter: gray ? 'grayscale(100%)' : undefined }} ref={source} src={image.image_url} alt={model.metadata.title || image.filename} draggable={false}/>
          <svg className={gray ? 'monochrome' : undefined} viewBox={'0 0 ' + image.width + ' ' + image.height} style={{ opacity: compare ? 0 : opacity / 100, pointerEvents: enabled ? 'auto' : 'none' }}>
            {overlay}
            {sounding && <g className="playhead" aria-hidden="true" pointerEvents="none" stroke="var(--solid)" fill="none">
              <line x1={sounding.px} x2={sounding.px} y1="0" y2={image.height}
                strokeDasharray="5 4" vectorEffect="non-scaling-stroke" strokeWidth="2"/>
              <circle cx={sounding.px} cy={sounding.py} r={12/scale} stroke="white" strokeWidth={6/scale}/>
              <circle cx={sounding.px} cy={sounding.py} r={12/scale} strokeWidth={3/scale}/>
            </g>}
          </svg>
        </div>
        {cursor && (mode === 'add' || mode === 'sample') && !compare &&
          <span className="aim" style={{ left: left + cursor.px * scale, top: top + cursor.py * scale }}/>}
        {cursor && source.current && !compare && (drag || mode === 'sample') &&
          <Loupe source={source.current} pixel={cursor} coords={coords} left={left + cursor.px * scale > size.w / 2}/>}
      </>}
      {busy && <div className="loading"><LoaderCircle className="spin"/>{props.status}</div>}
    </div>
    <footer className="readout">
      <span>px {cursor ? '(' + cursor.px.toFixed(1) + ', ' + cursor.py.toFixed(1) + ')' : '(—, —)'}</span>
      <span>xy {coords}</span><span>
        {spec && seriesIndex >= 0 && <SeriesSymbol index={seriesIndex} color={spec.color_hex}/>}
        {spec?.name || t('未选系列', 'No series')}
      </span>
      <span>±0.5 px</span>
    </footer>
  </section>
}
