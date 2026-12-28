import { ArrowUpRight, Upload } from 'lucide-react'
import { chartNames, type DemoProps } from '../model'
import type { ChartType } from '../types/api'

function MiniChart({ type }: { type: ChartType }) {
  const line = 'M8 43L26 29L42 34L62 17L78 22L96 7'
  return <svg viewBox="0 0 104 55" fill="none" aria-hidden="true">
    <path d="M7 9H97M7 28H97M7 47H97" stroke="currentColor" opacity=".18" strokeDasharray="3 3"/>
    {type === 'line' ? <>
      <path d={line + 'V48H8Z'} fill="currentColor" opacity=".11"/>
      <path d={line} stroke="currentColor" strokeWidth="2.6" strokeLinejoin="round"/>
      {[[8,43],[26,29],[42,34],[62,17],[78,22],[96,7]].map(([x,y]) =>
        <circle key={x} cx={x} cy={y} r="3.5" stroke="var(--panel)" fill="currentColor"/>)}
    </> : type === 'bar' ? [24,37,19,43,32].map((h,i) =>
      <rect key={i} x={11+i*17} y={49-h} width="11" height={h} rx="2" fill="currentColor" opacity={i%2 ? 1 : .55}/>) :
      <>
        <path d="M8 45L96 11" stroke="currentColor" strokeDasharray="4 3" opacity=".55"/>
        {[[10,35],[17,46],[24,30],[31,37],[40,21],[43,40],[51,27],[59,15],[64,32],[72,22],[80,9],[89,23],[95,12]].map(([x,y],i) =>
          <circle key={x} cx={x} cy={y} r="3.6" fill="currentColor" opacity={i%3 ? .92 : .55}/>)}
      </>}
  </svg>
}

export function StartCanvas({ t, upload, load, demos, busy }: DemoProps) {
  return <div className="start">
    <svg className="illustration" viewBox="0 0 214 140" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="area" x2="0" y2="1"><stop stopColor="#14b8a6" stopOpacity=".35"/><stop offset="1" stopColor="#14b8a6" stopOpacity=".02"/></linearGradient>
        <pattern id="paper" width="16" height="16" patternUnits="userSpaceOnUse"><path d="M0 16V0H16" stroke="var(--line)"/></pattern>
      </defs>
      <ellipse cx="112" cy="121" rx="84" ry="7" fill="#0d9488" opacity=".08"/>
      <g transform="rotate(-8 95 65)"><rect x="28" y="18" width="138" height="94" rx="9" fill="var(--tint)" stroke="var(--accent)" opacity=".5"/></g>
      <rect x="39" y="22" width="140" height="96" rx="8" fill="var(--panel)" stroke="var(--muted)" strokeWidth="1.6"/>
      <rect x="54" y="35" width="110" height="68" fill="url(#paper)"/>
      <path d="M54 36V103H164" stroke="var(--muted)" strokeWidth="1.5"/>
      <path d="M55 90L75 68L91 75L118 46L137 53L159 36V102H55Z" fill="url(#area)"/>
      <path d="M55 90L75 68L91 75L118 46L137 53L159 36" stroke="var(--accent)" strokeWidth="3" strokeLinejoin="round"/>
      <path d="M55 95L75 87L91 89L118 69L137 76L159 58" stroke="var(--indigo)" strokeWidth="2" strokeDasharray="4 3"/>
      {[[75,68],[91,75],[118,46],[137,53],[159,36]].map(([x,y]) =>
        <circle key={x} cx={x} cy={y} r="4" fill="var(--accent)" stroke="var(--panel)" strokeWidth="1.5"/>)}
      <path d="M166 103L190 126" stroke="var(--ink)" strokeWidth="10" strokeLinecap="round"/>
      <circle cx="148" cy="86" r="26" fill="var(--tint)" stroke="var(--ink)" strokeWidth="4"/>
      <path d="M127 97L148 86L159 90L171 79" stroke="var(--indigo)" strokeWidth="3"/>
      <path d="M148 66V106M128 86H168M16 66H28M22 60V72M188 42H200M194 36V48" stroke="var(--accent)" strokeWidth="1.6"/>
      <circle cx="148" cy="86" r="5" fill="var(--accent)" stroke="var(--panel)" strokeWidth="2"/>
    </svg>
    <h3>{t('将图表拖放到这里', 'Drop your chart here')}</h3>
    <p>{t('支持 PNG、JPG、WebP 或 PDF，也可', 'PNG, JPG, WebP or PDF. Paste with')} <kbd>Ctrl</kbd> + <kbd>V</kbd> {t('粘贴图片', '')}</p>
    <button className="primary" disabled={busy} onClick={upload}><Upload/>{t('选择本地文件', 'Choose a file')}</button>
    <div className="divider">{t('或一键体验示例', 'Or try a demo')}</div>
    <div className="demo-cards">
      {demos.map(d => <button key={d.id} disabled={busy} className={d.chart_type} onClick={() => load(d.id)}>
        <MiniChart type={d.chart_type}/><span>{chartNames(t)[d.chart_type]}<ArrowUpRight/></span>
      </button>)}
    </div>
  </div>
}
