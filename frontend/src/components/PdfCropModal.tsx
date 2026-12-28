import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { ChevronLeft, ChevronRight, Crop, X } from 'lucide-react'
import { api } from '../api/client'
import type { Crop as CropBox, PdfRegion, PdfUploadResponse } from '../types/api'
import type { Translate } from '../model'
import { Field } from './Field'

function placement(rect: CropBox) {
  return { left: rect.x * 100 + '%', top: rect.y * 100 + '%', width: rect.width * 100 + '%', height: rect.height * 100 + '%' }
}

interface Props {
  t: Translate
  pdf: PdfUploadResponse
  close: () => void
  importPage: (page: number, crop: CropBox | null) => void
}

export function PdfCropModal({ pdf, t, close, importPage }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [page, setPage] = useState(1)
  const [rect, setRect] = useState<CropBox | null>(null)
  const [regions, suggest] = useState<PdfRegion[]>([])
  useEffect(() => {
    let active = true
    api.pdfRegions(pdf.pdf_id, page).then(r => {
      if (active && r.pdf_id === pdf.pdf_id && r.page_num === page) suggest(r.regions)
    }).catch(() => { /* Suggestions are optional. Manual cropping remains available. */ })
    return () => { active = false }
  }, [pdf.pdf_id, page])
  const [failed, fail] = useState(false)
  const origin = useRef<{ x: number; y: number; region?: PdfRegion }>()
  useLayoutEffect(() => {
    const el = dialog.current!
    if (el.showModal) el.showModal()
    else el.open = true
    return () => el.close?.()
  }, [])
  function go(n: number) {
    const next = Math.max(1, Math.min(pdf.page_count, Math.round(n)))
    if (next === page) return
    origin.current = undefined
    suggest([])
    setPage(next)
    setRect(null)
    fail(false)
  }
  function position(e: PointerEvent) {
    const b = e.currentTarget.getBoundingClientRect()
    const unit = (v: number) => Math.min(1, Math.max(0, v))
    return { x: unit((e.clientX - b.left) / b.width), y: unit((e.clientY - b.top) / b.height) }
  }
  function draw(e: PointerEvent) {
    const a = origin.current
    if (!a) return
    const b = position(e)
    if (a.region && Math.hypot(b.x - a.x, b.y - a.y) < .005) return
    a.region = undefined
    setRect({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), width: Math.abs(a.x - b.x), height: Math.abs(a.y - b.y) })
  }
  function candidate(region: PdfRegion, overlay: boolean) {
    return <button key={region.id} aria-pressed={rect === region.crop}
      data-region={region.id} className={overlay ? 'region' : 'chip'} style={overlay ? placement(region.crop) : undefined}
      title={Math.round(region.confidence * 100) + '%'}
      aria-label={overlay ? t('框选 ', 'Select region ') + region.label : region.label}
      onClick={() => setRect(region.crop)}><span>{region.label}</span></button>
  }
  return <dialog ref={dialog} role="dialog" aria-modal="true" aria-labelledby="crop-title"
    onCancel={close} onKeyDown={e => { if (e.key === 'Escape') close() }}>
    <h2 id="crop-title"><Crop/>{t('裁剪 PDF 图表', 'Crop PDF figure')}
      <button className="icon" aria-label={t('关闭', 'Close')} onClick={close}><X/></button>
    </h2>
    <div className="pagination">
      <button disabled={page === 1} onClick={() => go(page - 1)}><ChevronLeft/>{t('上一页', 'Previous')}</button>
      <Field label={t('页码', 'Page')} numeric min={1} max={pdf.page_count} value={page} commit={v => go(+v)}/> / {pdf.page_count}
      <button disabled={page >= pdf.page_count} onClick={() => go(page + 1)}>{t('下一页', 'Next')}<ChevronRight/></button>
    </div>
    <p>{t('拖动框选图表区域，或输入百分比。', 'Drag over the figure or enter percentages.')}</p>
    {!!regions.length && <div className="suggestions">
      {t('检测到的图表', 'Detected figures')}{regions.map(r => candidate(r, false))}
    </div>}
    {failed && <p role="alert">{t('页面预览加载失败', 'Page preview failed')}</p>}
    <div className="paper" key={page}
      onPointerDown={e => {
        if (e.button !== 0) return
        e.currentTarget.setPointerCapture(e.pointerId)
        const button = (e.target as HTMLElement).closest('button')
        const region = regions.find(r => r.id === button?.dataset.region)
        origin.current = { ...position(e), region }
        setRect(region?.crop ?? null)
      }}
      onPointerMove={draw} onPointerUp={e => { draw(e); origin.current = undefined }}
      onPointerCancel={() => { origin.current = undefined }}>
      <img draggable={false} alt={pdf.filename + ' · ' + page} onError={() => fail(true)} src={api.pageUrl(pdf.pdf_id, page)}/>
      {regions.map(r => candidate(r, true))}
      {rect && <div style={placement(rect)}/>}
    </div>
    <div className="crop-fields">{(['x', 'y', 'width', 'height'] as const).map((k, i) =>
      <label key={k}>{['X','Y',t('宽','Width'),t('高','Height')][i]} %
        <Field numeric label={k + ' %'} value={Number(((rect?.[k] ?? 0) * 100).toFixed(3))} commit={v => {
          const next = { x: 0, y: 0, width: 0, height: 0, ...rect, [k]: Math.max(0, Math.min(100, +v)) / 100 }
          next.width = Math.min(1 - next.x, next.width)
          next.height = Math.min(1 - next.y, next.height)
          setRect(next)
        }}/>
      </label>)}</div>
    <footer>
      <button onClick={() => importPage(page, null)}>{t('导入整页', 'Import page')}</button>
      <button className="primary" disabled={!rect?.width || !rect.height} onClick={() => importPage(page, rect)}>
        {t('裁剪选中图表', 'Crop selected chart')}
      </button>
    </footer>
  </dialog>
}
