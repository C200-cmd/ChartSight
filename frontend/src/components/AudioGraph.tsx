import { useEffect, useRef, useState } from 'react'
import { AudioLines, Play, Square } from 'lucide-react'
import type { ExtractedSeries } from '../types/api'
import type { Selection, Translate } from '../model'
import { audioAvailable, playSeries, speeds } from '../utils/sonify'

export function AudioGraph({ t, series, onPointChange }: {
  t: Translate; series: ExtractedSeries[]; onPointChange: (selection: Selection | null) => void
}) {
  const [id, select] = useState('')
  const [speed, rate] = useState(1)
  const [playing, setPlaying] = useState(false)
  const [error, fail] = useState(false)
  const stopPlayback = useRef<() => void>()
  const available = audioAvailable()
  const current = series.find(s => s.id === id && s.points.length) ?? series.find(s => s.points.length)
  function stop() {
    stopPlayback.current?.()
    stopPlayback.current = undefined
    setPlaying(false)
  }
  useEffect(() => {
    setPlaying(false)
    return () => stopPlayback.current?.()
  }, [series])
  function play() {
    if (!current) return
    fail(false)
    try {
      stopPlayback.current = playSeries(current, series.indexOf(current), speed, onPointChange,
        failed => { setPlaying(false); fail(failed) })
      setPlaying(true)
    } catch { fail(true) }
  }
  return <article>
    <h3><AudioLines/>{t('音频听图', 'Audio graph sonification')}</h3>
    <p>{t('从左到右播放，Y 值越高，音调越高。', 'Left to right. Higher Y values sound higher.')} 220–880 Hz</p>
    <fieldset className="player" disabled={!available || !current}>
      <select aria-label={t('听图系列', 'Audio series')} value={current?.id ?? ''} onChange={e => { stop(); select(e.target.value) }}>
        {series.map(s => <option key={s.id} value={s.id} disabled={!s.points.length}>{s.name}</option>)}
      </select>
      <select aria-label={t('听图速度', 'Playback speed')} value={speed} onChange={e => { stop(); rate(+e.target.value) }}>
        {speeds.map(v => <option value={v} key={v}>{v.toFixed(1)}×</option>)}
      </select>
      <button className="primary" disabled={playing} onClick={play}><Play/>{t('播放听图', 'Play audio')}</button>
      <button disabled={!playing} onClick={stop}><Square/>{t('停止听图', 'Stop audio')}</button>
    </fieldset>
    {!available && <p>浏览器不支持音频听图。<br/><span lang="en">Web Audio (AudioContext) is unavailable.</span></p>}
    {error && <p role="alert">{t('无法播放，请检查浏览器音频权限。', 'Check browser audio permissions.')}</p>}
  </article>
}
