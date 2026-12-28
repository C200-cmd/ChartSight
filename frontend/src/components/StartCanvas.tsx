import { Upload } from 'lucide-react'
import { demoName, type DemoProps } from '../model'
import type { DemoInfo } from '../types/api'

export function MiniChart({ demo }: { demo: DemoInfo }) {
  const errors = demo.id === 'demo_error_bar'
  return <svg className="mini" viewBox="0 0 100 56" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
    <path d="M5 4V51H97M5 11H97M5 31H97" opacity=".28" strokeWidth="1"/>
    {demo.id === 'demo_log_mono' ? <g stroke="var(--ink)">
      <path d="M10 6L92 44M1 11H8M1 31H8M1 51H8"/>
      <path d="M10 14L92 33" strokeDasharray="6 4"/>
    </g> : demo.chart_type === 'bar' ? [27,37,20,31,39].map((h,i) =>
      <g key={i} transform={`translate(${17 + i * 17} ${51-h})`}>
        <rect x="-5.5" width="11" height={h} fill="currentColor" stroke="none" opacity={errors ? .42 : i%2 ? 1 : .65}/>
        {errors && <path d="M-4 -7H4M0 -7V7M-4 7H4" stroke="var(--ink)"/>}
      </g>) : demo.chart_type === 'scatter' ? <>
        <path d="M10 46L94 10" strokeDasharray="4 3" opacity=".55"/>
        {[[11,35],[17,46],[24,30],[31,37],[40,21],[43,40],[51,27],[59,15],[64,32],[72,22],[80,9],[89,23],[95,12]].map(([x,y]) =>
          <circle key={x} cx={x} cy={y} r="2.3" fill="currentColor"/>)}
      </> : <>
        <path d="M10 45L26 29L42 34L62 17L78 22L95 7" strokeWidth="2.5"/>
        {[[10,45],[26,29],[42,34],[62,17],[78,22],[95,7]].map(([x,y]) =>
          <circle key={x} cx={x} cy={y} r="2.4" fill="var(--panel)"/>)}
      </>}
  </svg>
}

export function StartCanvas({ t, upload, load, demos, busy }: DemoProps) {
  return <div className="start">
    <svg className="illustration" viewBox="0 0 208 114" fill="none" aria-hidden="true">
      <defs><pattern id="paper" width="12" height="12" patternUnits="userSpaceOnUse">
        <path d="M0 12V0H12" stroke="var(--line)"/></pattern></defs>
      <rect x="21" y="9" width="166" height="96" fill="url(#paper)" stroke="var(--line)"/>
      <path d="M17 24V5H36M172 5H191V24M17 90V109H36M172 109H191V90" stroke="var(--accent)" strokeWidth="2"/>
      <path d="M35 22V92H172M30 32H35M30 52H35M30 72H35M58 92V97M90 92V97M122 92V97M154 92V97" stroke="var(--muted)" strokeWidth="1.4"/>
      <path d="M46 79L74 56L101 63L128 31L159 39" stroke="var(--accent)" strokeWidth="2.5"/>
      <path d="M46 85L74 77L101 80L128 58L159 51" stroke="var(--muted)" strokeWidth="2" strokeDasharray="4 3"/>
      {[[46,79],[74,56],[101,63],[128,31],[159,39]].map(([x,y]) =>
        <g key={x} transform={`translate(${x} ${y})`} stroke="var(--accent)" strokeWidth="1.6">
          <path d="M-4 -9H4M0 -9V9M-4 9H4"/><circle r="3.5" fill="var(--panel)"/>
        </g>)}
    </svg>
    <h3>{t('将图表拖放到这里', 'Drop your chart here')}</h3>
    <p>{t('支持 PNG、JPG、WebP 或 PDF，也可', 'PNG, JPG, WebP or PDF. Paste with')} <kbd>Ctrl</kbd> + <kbd>V</kbd> {t('粘贴图片', '')}</p>
    <button className="primary" disabled={busy} onClick={upload}><Upload/>{t('选择本地文件', 'Choose a file')}</button>
    <div className="divider">{t('或一键体验示例', 'Or try a demo')}</div>
    <div className="demo-cards">
      {demos.map(d => <button key={d.id} disabled={busy} title={d.description} onClick={() => load(d.id)}>
        <MiniChart demo={d}/><span>{demoName(d,t)}</span>
      </button>)}
    </div>
  </div>
}
