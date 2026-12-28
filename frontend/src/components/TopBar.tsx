import { useRef, useState } from 'react'
import { Check, ChevronDown, ChevronRight, FolderOpen, Moon, PanelsTopLeft, Sun, Upload } from 'lucide-react'
import { demoName, type DemoProps, type Translate } from '../model'
import { MiniChart } from './StartCanvas'
import type { HealthResponse, Language } from '../types/api'

interface Props extends DemoProps {
  openSession: () => void
  language: Language
  setLanguage: (language: Language) => void
  dark: boolean
  toggle: () => void
  health: HealthResponse | null | undefined
}

export function Stepper({ t, stage }: { t: Translate; stage: number }) {
  const steps = [t('导入图表 / PDF', 'Import chart / PDF'), t('坐标轴校准', 'Calibrate axes'),
    t('CV 提取与核验', 'Extract & verify'), t('复现与无障碍输出', 'Reproduce & share')]
  return <ol aria-label={t('工作流程', 'Workflow')} className="stepper">
    {steps.map((label, i) => <li key={i} className={stage > i+1 ? 'complete' : ''} aria-current={stage === i+1 ? 'step' : undefined}>
      <b>{stage > i+1 ? <Check aria-label={t('已完成', 'Completed')}/> : i+1}</b>
      {label}{i < 3 && <ChevronRight aria-hidden="true"/>}
    </li>)}
  </ol>
}

function DemoPicker({ t, demos, load, busy }: DemoProps) {
  const [open, show] = useState(false)
  const [index, highlight] = useState(0)
  const trigger = useRef<HTMLButtonElement>(null)
  function choose(i: number) {
    show(false)
    trigger.current?.focus()
    load(demos[i].id)
  }
  return <div className="demo-select" onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) show(false) }}>
    <button ref={trigger} role="combobox" aria-label={t('一键加载示例', 'Load demo')} aria-controls="demos"
      aria-expanded={open} aria-activedescendant={open ? 'demo-' + index : undefined}
      disabled={busy} onClick={() => show(!open)} onKeyDown={e => {
        if (e.key === 'Escape') return show(false)
        if (open && ['Enter', ' '].includes(e.key)) {
          e.preventDefault()
          return choose(index)
        }
        if (!['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return
        e.preventDefault()
        const n = demos.length
        highlight(e.key === 'Home' ? 0 : e.key === 'End' ? n-1 : !open ? 0 : (index + (e.key === 'ArrowUp' ? -1 : 1) + n) % n)
        show(true)
      }}><PanelsTopLeft/>{t('示例图表', 'Demos')}<ChevronDown/></button>
    <ul id="demos" hidden={!open} role="listbox" aria-label={t('示例图表', 'Demos')}>
      {demos.map((d, i) => <li key={d.id} id={'demo-' + i} role="option" aria-selected={index === i}
        onMouseDown={e => e.preventDefault()} onMouseEnter={() => highlight(i)} onClick={() => choose(i)}>
        <MiniChart demo={d}/>{demoName(d, t)}
      </li>)}
    </ul>
  </div>
}

export function TopBar(props: Props) {
  const { t, language, setLanguage, dark, toggle, health, openSession, upload, busy } = props
  const contrast = t('高对比度深色模式', 'High-contrast dark mode')
  return <header className="topbar">
    <div className="brand">
      <svg width="38" height="38" viewBox="0 0 38 38" fill="none" aria-hidden="true">
        <rect width="38" height="38" rx="5" fill="var(--solid)"/>
        <path d="M8 8V30H30M6 14H10M6 22H10M16 28V32M24 28V32" stroke="white" strokeWidth="1.5"/>
        <path d="M11 24L17 16L22 20L30 9" stroke="white" strokeWidth="2"/>
        <circle cx="30" cy="9" r="2.5" fill="white"/>
      </svg>
      <div><h1>Chart<span>Sight</span></h1><p>{t('科研图表 CV 精确校准与无障碍还原', 'Scientific chart calibration & accessibility')}</p></div>
    </div>
    <div className={'health ' + (health ? 'online' : '')} title={health?.version}>
      <i/>{health ? t('服务在线', 'Online') : health === null ? t('服务离线', 'Offline') : t('连接中', 'Connecting')}
    </div>
    <div className="top-actions">
      <DemoPicker {...props}/>
      <button disabled={busy} onClick={openSession}><FolderOpen/>{t('打开会话 (.json)', 'Open session (.json)')}</button>
      <button className="primary" onClick={upload} disabled={busy} title={t('支持拖放或 Ctrl+V 粘贴图片', 'Drop a file or paste an image with Ctrl+V')}>
        <Upload/>{t('上传图片 / PDF', 'Image / PDF')}
      </button>
      <div className="segment">{(['zh', 'en'] as const).map(l => <button key={l} lang={l}
        aria-pressed={l === language} onClick={() => setLanguage(l)}>{l === 'zh' ? '中文' : 'EN'}</button>)}</div>
      <button className="icon contrast" title={contrast} aria-label={contrast} aria-pressed={dark} onClick={toggle}>{dark ? <Sun/> : <Moon/>}</button>
    </div>
  </header>
}
