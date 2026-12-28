import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Accessibility, Braces, Code2, Copy, Download, FileSpreadsheet, Pause, Play, Square, Table2, Trash2, Volume2 } from 'lucide-react'
import type { AccessibilityOutput, ExportResponse, ExtractedPoint, ExtractedSeries, Language, SeriesStatistics } from '../types/api'
import { fmt, type Selection, type Translate } from '../model'
import { Field } from './Field'

interface Props {
  t: Translate
  language: Language
  series: ExtractedSeries[]
  result: ExportResponse | null
  selected: Selection | null
  select: (point: Selection) => void
  change: (point: Selection, edit: Partial<ExtractedPoint> | null) => void
  notify: (message: string, error?: boolean) => void
  busy: boolean
  title: string
}

function Speech({ t, script, language }: { t: Translate; script: string; language: Language }) {
  const [rate, speed] = useState(1)
  const [state, set] = useState<'playing' | 'paused' | 'idle' | 'error'>('idle')
  const synth = window.speechSynthesis
  const utterance = useRef<SpeechSynthesisUtterance>()
  function stop() {
    if (utterance.current) {
      utterance.current.onend = utterance.current.onerror = null
      synth.cancel()
      utterance.current = undefined
    }
    set('idle')
  }
  useEffect(() => {
    set('idle')
    return stop
  }, [script, language])
  if (!synth || !window.SpeechSynthesisUtterance) return <p>{t('浏览器不支持语音朗读', 'Speech synthesis is unavailable.')}</p>
  function play() {
    if (state === 'paused') synth.resume()
    else {
      const u = new SpeechSynthesisUtterance(script)
      u.lang = language === 'zh' ? 'zh-CN' : 'en-US'
      u.rate = rate
      u.onend = () => set('idle')
      u.onerror = () => set('error')
      utterance.current = u
      synth.speak(u)
    }
    set('playing')
  }
  return <>
    <div className="speech">
      <button aria-label={t('播放', 'Play')} onClick={play} disabled={state === 'playing' || !script}><Play/></button>
      <button aria-label={t('暂停', 'Pause')} onClick={() => { synth.pause(); set('paused') }} disabled={state !== 'playing'}><Pause/></button>
      <button aria-label={t('停止', 'Stop')} onClick={stop}><Square/></button>
      <select value={rate} aria-label={t('语速', 'Speed')} onChange={e => { stop(); speed(+e.target.value) }}>
        {[.8, 1, 1.25, 1.5].map(v => <option value={v} key={v}>{v === 1 ? '1.0' : v}×</option>)}
      </select>
    </div>
    {state === 'error' && <p role="alert">{t('朗读失败，请检查语音设置。', 'Check speech settings and try again.')}</p>}
  </>
}

const trendLabels: Record<SeriesStatistics['trend'], string> = {
  increasing: '上升', decreasing: '下降', stable: '平稳', fluctuating: '波动',
}

type CopyText = (text: string) => void
function AccessibleReport({ t, series, language, title, data, copy }: Pick<Props, 't' | 'series' | 'language' | 'title'> & {
  data: AccessibilityOutput; copy: CopyText
}) {
  return <div className="report">
    <article><h3>{t('简短替代文本', 'Short alt text')}</h3><p>{data.short_alt}</p>
      <button onClick={() => copy(data.short_alt)}><Copy/>{t('复制替代文本', 'Copy alt text')}</button>
    </article>
    <article><h3><Volume2/>{t('语音朗读预览', 'Speech preview')}</h3>
      <Speech script={data.speech_script} language={language} t={t}/>
    </article>
    <h3>{t('系列统计', 'Series statistics')}</h3>
    {data.statistics.map(s => <article key={s.series_id}>
      <h4>{s.series_name}<span className="badge">{t(trendLabels[s.trend] ?? s.trend, s.trend)}</span></h4>
      <dl>{[
        [t('数量','Count'), s.count], [t('最小值','Min'), s.min_y], [t('最大值','Max'), s.max_y],
        [t('均值','Mean'), s.mean_y], [t('中位数','Median'), s.median_y],
      ].map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{fmt(value as number | null)}</dd></div>)}</dl>
    </article>)}
    <article><h3>{t('结构化长描述', 'Structured long description')}</h3>
      <p>{data.long_description_md}</p>
      <button onClick={() => copy(data.long_description_md)}><Copy/>{t('复制 Markdown 长描述', 'Copy Markdown description')}</button>
    </article>
    <table>
      <caption>{title} · {t('无障碍数据表', 'Accessible data table')}</caption>
      <thead><tr>{[t('系列', 'Series'),t('标签', 'Label'),'X','Y'].map(h => <th key={h} scope="col">{h}</th>)}</tr></thead>
      <tbody>{series.map(s => s.points.map(p => <tr key={s.id + '/' + p.id}>
        <th scope="row">{s.name}</th><td>{p.label ?? '—'}</td><td>{p.x}</td><td>{p.y}</td>
      </tr>))}</tbody>
    </table>
    <button onClick={() => copy(data.aria_html)}><Copy/>{t('复制无障碍 ARIA HTML', 'Copy accessible ARIA HTML')}</button>
  </div>
}

function Empty({ t }: { t: Translate }) {
  return <div className="no-data">
    <div><Table2/></div>
    <strong>{t('暂无提取数据', 'No data yet')}</strong>
    <p>{t('导入图表后，在这里核对与导出数据', 'Import a chart to review and export its data.')}</p>
  </div>
}

function DataTable({ t, series, select, selected, change, busy }: Props) {
  const [filter, setFilter] = useState('')
  const filtered = series.some(s => s.id === filter) ? filter : ''
  const shown = series.filter(s => !filtered || filtered === s.id)
  const count = shown.reduce((n,s) => n + s.points.length, 0)
  const row = useRef<HTMLTableRowElement>(null)
  useEffect(() => {
    if (selected && filtered && selected.seriesId !== filtered) setFilter('')
  }, [selected?.pointId, selected?.seriesId])
  useEffect(() => {
    // Keep the canvas in view on stacked layouts by scrolling only the table.
    const node = row.current
    const container = node?.closest('fieldset')
    if (!node || !container) return
    const bounds = container.getBoundingClientRect()
    const item = node.getBoundingClientRect()
    const header = container.querySelector('thead')?.offsetHeight ?? 0
    if (item.top < bounds.top + header) container.scrollTop += item.top - bounds.top - header
    else if (item.bottom > bounds.bottom) container.scrollTop += item.bottom - bounds.bottom
  }, [selected?.seriesId, selected?.pointId, filtered])
  const label = t('标签', 'Label')
  return <>
    <div className="filter">
      <select aria-label={t('按系列筛选', 'Filter series')} value={filtered} onChange={e => setFilter(e.target.value)}>
        <option value="">{t('全部系列', 'All series')}</option>
        {series.map(s => <option value={s.id} key={s.id}>{s.name}</option>)}
      </select>
      <span className="badge">{count} {t('个点', 'points')}</span>
    </div>
    <fieldset disabled={busy} className="table-scroll">
      <table className="data-table">
        <caption className="sr-only">{t('可信数据表', 'Verified data table')}</caption>
        <thead><tr><th scope="col">{t('系列', 'Series')}</th><th scope="col">{label}</th>
          <th scope="col">X</th><th scope="col">Y</th><th scope="col"><span className="sr-only">{t('操作', 'Actions')}</span></th></tr></thead>
        <tbody>{shown.map(s => s.points.map((p,i) => {
          const target = { seriesId: s.id, pointId: p.id }
          const active = selected?.seriesId === s.id && selected.pointId === p.id
          const name = s.name + ' #' + (i+1)
          return <tr key={s.id + '/' + p.id} ref={active ? row : null} className={active ? 'selected' : ''}
            onClick={() => select(target)} onFocus={() => select(target)}>
            <th scope="row"><button title={name} onClick={() => select(target)}><i style={{ background: s.color_hex }}/>{s.name}</button>
              {p.manually_adjusted && <small>{t('手动微调', 'Edited')}</small>}</th>
            <td><Field label={name + ' ' + label} value={p.label ?? ''} placeholder="—" commit={v => change(target, { label: v || null })}/></td>
            {(['x','y'] as const).map(k => <td key={k}><Field numeric compactNumber label={name + ' ' + k.toUpperCase()}
              value={p[k]} commit={v => change(target, { [k]: +v })}/></td>)}
            <td><button className="icon danger" aria-label={t('删除点 ', 'Delete point ') + name}
              onClick={e => { e.stopPropagation(); change(target, null) }}><Trash2/></button></td>
          </tr>
        }))}</tbody>
      </table>
      {!count && <Empty t={t}/>}
    </fieldset>
  </>
}

export function OutputWorkbench(props: Props) {
  const { t, result, notify } = props
  const [tab, open] = useState(0)
  const [wide, setWide] = useState(false)
  const tabs: [string, ReactNode][] = [
    [t('数据表', 'Data'), <Table2/>], ['Matplotlib', <Code2/>], ['R', <Braces/>],
    [t('无障碍', 'A11y'), <Accessibility/>],
  ]
  async function copy(value: string) {
    try {
      await navigator.clipboard.writeText(value)
      notify(t('已复制到剪贴板', 'Copied to clipboard'))
    } catch { notify(t('无法复制，请检查剪贴板权限。', 'Check clipboard permissions.'), true) }
  }
  const content = [wide ? result?.csv_wide : result?.csv, result?.matplotlib_code, result?.r_code][tab]
  const ext = ['csv', 'py', 'R'][tab]
  function download() {
    const blob = new Blob([content ?? ''], { type: tab ? 'text/plain;charset=utf-8' : 'text/csv;charset=utf-8' })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = (tab ? 'reproduce_chart' : wide ? 'chart_wide' : 'chart') + '.' + ext
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }
  return <aside className="panel output" aria-labelledby="output-title">
    <h2 id="output-title"><FileSpreadsheet/>{t('数据与无障碍输出', 'Data & accessibility')}</h2>
    <div role="tablist" aria-label={t('输出格式', 'Output format')} onKeyDown={e => {
      const indexes: Record<string, number> = { ArrowRight: (tab+1)%4, ArrowLeft: (tab+3)%4, Home: 0, End: 3 }
      const next = indexes[e.key]
      if (next === undefined) return
      e.preventDefault()
      open(next)
      document.getElementById('tab-' + next)?.focus()
    }}>
      {tabs.map(([name, icon], i) => <button key={i} role="tab" id={'tab-' + i} aria-selected={tab === i}
        aria-controls="result-panel" tabIndex={tab === i ? 0 : -1} onClick={() => open(i)}>{icon}{name}</button>)}
    </div>
    <div id="result-panel" role="tabpanel" aria-labelledby={'tab-' + tab} tabIndex={0}>
      {tab === 0 ? <DataTable {...props}/> : tab === 3 ?
        result ? <AccessibleReport {...props} data={result.accessibility} copy={copy}/> : <Empty t={t}/> :
        <>
          <h3 className="code-title">{tab === 1 ? 'Python · Matplotlib' : 'R · ggplot2'}</h3>
          {content ? <pre><code>{content}</code></pre> : <Empty t={t}/>}
        </>}
      {tab !== 3 && <footer className="exports">
        {!tab && <div className="segment">
          <button aria-pressed={!wide} onClick={() => setWide(false)}>{t('长表 CSV', 'Long CSV')}</button>
          <button aria-pressed={wide} onClick={() => setWide(true)}>{t('宽表 CSV', 'Wide CSV')}</button>
        </div>}
        <div className="pair">
          <button disabled={!content} onClick={() => copy(content!)}><Copy/>{t('复制', 'Copy') + (tab ? t('代码', ' code') : ' CSV')}</button>
          <button className="primary" disabled={!content} onClick={download}><Download/>{t('下载', 'Download')} .{ext}</button>
        </div>
      </footer>}
    </div>
  </aside>
}
