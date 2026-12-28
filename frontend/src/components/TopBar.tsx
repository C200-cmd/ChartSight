import { ChevronDown, Moon, PanelsTopLeft, Sun, Upload } from 'lucide-react'
import { chartNames, type DemoProps } from '../model'
import type { HealthResponse, Language } from '../types/api'

interface Props extends DemoProps {
  language: Language
  setLanguage: (language: Language) => void
  dark: boolean
  toggle: () => void
  health: HealthResponse | null | undefined
}

export function TopBar({ t, language, setLanguage, dark, toggle, health, demos, load, upload, busy }: Props) {
  const contrast = t('高对比度深色模式', 'High-contrast dark mode')
  return <header className="topbar">
    <div className="brand">
      <svg width="42" height="42" viewBox="0 0 42 42" fill="none" aria-hidden="true">
        <rect width="42" height="42" rx="12" fill="#07796f"/>
        <path d="M9 16V10H15M27 10H33V16M9 26V32H15M27 32H33V26" stroke="#93f5d3" strokeWidth="2.2" strokeLinecap="round"/>
        <path d="M12 25L18 19L23 22L30 15" stroke="white" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"/>
        <circle cx="30" cy="15" r="2.5" fill="white"/>
      </svg>
      <div><h1>Chart<span>Sight</span></h1><p>{t('科研图表 CV 精确校准与无障碍还原', 'Scientific chart calibration & accessibility')}</p></div>
    </div>
    <div className={'health ' + (health ? 'online' : '')} title={health?.version}>
      <i/>{health ? t('服务在线', 'Online') : health === null ? t('服务离线', 'Offline') : t('连接中', 'Connecting')}
    </div>
    <div className="top-actions">
      <label className="button demo-select"><PanelsTopLeft/>{t('示例图表', 'Demos')}<ChevronDown/>
        <select aria-label={t('一键加载示例', 'Load demo')} value="" disabled={busy} onChange={e => load(e.target.value)}>
          <option value="" disabled>{t('选择示例', 'Select demo')}</option>
          {demos.map(d => <option key={d.id} value={d.id}>{chartNames(t)[d.chart_type]}</option>)}
        </select>
      </label>
      <button className="primary" onClick={upload} disabled={busy} title={t('支持拖放或 Ctrl+V 粘贴图片', 'Drop a file or paste an image with Ctrl+V')}>
        <Upload/>{t('上传图片 / PDF', 'Image / PDF')}
      </button>
      <div className="segment">{(['zh', 'en'] as const).map(l => <button key={l} lang={l}
        aria-pressed={l === language} onClick={() => setLanguage(l)}>{l === 'zh' ? '中文' : 'EN'}</button>)}</div>
      <button className="icon contrast" title={contrast} aria-label={contrast} aria-pressed={dark} onClick={toggle}>{dark ? <Sun/> : <Moon/>}</button>
    </div>
  </header>
}
