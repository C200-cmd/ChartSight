import type { ExtractedSeries } from '../types/api'
import type { Selection } from '../model'

// Two octaves. A constant series sits at the geometric midpoint (A4).
export function frequencyForY(y: number, minY: number, maxY: number) {
  if (maxY === minY) return 440
  const ratio = Math.max(0, Math.min(1, (y - minY) / (maxY - minY)))
  return 220 * 2 ** (2 * ratio)
}

export const speeds = [0.5, 1, 1.5, 2] as const
const waveforms: OscillatorType[] = ['sine', 'triangle', 'sawtooth']

export function audioAvailable() {
  return typeof window !== 'undefined' && typeof window.AudioContext === 'function'
}

export function playSeries(
  series: ExtractedSeries, index: number, speed: number,
  onPointChange: (selection: Selection | null) => void,
  onEnd: (failed: boolean) => void,
) {
  const points = series.points.filter(p => Number.isFinite(p.y)).sort((a,b) => a.px - b.px)
  if (!points.length || !(speed > 0) || !audioAvailable()) throw new Error('Audio unavailable')
  const min = points.reduce((v,p) => Math.min(v, p.y), Infinity)
  const max = points.reduce((v,p) => Math.max(v, p.y), -Infinity)
  const context = new AudioContext()
  const master = context.createGain()
  const filter = context.createBiquadFilter()
  filter.type = 'lowpass'
  filter.frequency.value = 1800
  filter.Q.value = .5
  filter.connect(master)
  master.connect(context.destination)

  const duration = .24 / speed
  let start = 0
  let scheduled = 0
  let active = -1
  let timer: number | undefined
  let stopped = false
  function stop() {
    if (stopped) return
    stopped = true
    window.clearTimeout(timer)
    onPointChange(null)
    // Fade even when stopped mid-note. Closing immediately would cut the waveform.
    const now = context.currentTime
    master.gain.setValueAtTime(1, now)
    master.gain.linearRampToValueAtTime(0, now + .018)
    window.setTimeout(() => { void context.close().catch(() => {}) }, 40)
  }
  function finish(failed: boolean) {
    if (stopped) return
    stop()
    onEnd(failed)
  }
  function schedule(i: number) {
    const time = start + i * duration
    const osc = context.createOscillator()
    const envelope = context.createGain()
    osc.type = waveforms[index % waveforms.length]
    osc.frequency.value = frequencyForY(points[i].y, min, max)
    envelope.gain.setValueAtTime(0, time)
    envelope.gain.linearRampToValueAtTime(.12, time + .015)
    envelope.gain.setValueAtTime(.12, time + duration * .65)
    envelope.gain.linearRampToValueAtTime(0, time + duration * .97)
    osc.connect(envelope)
    envelope.connect(filter)
    osc.start(time)
    osc.stop(time + duration)
  }
  function tick() {
    if (stopped) return
    try {
      const now = context.currentTime
      const i = Math.floor((now - start) / duration)
      if (i >= points.length) return finish(false)
      // Bound the number of audio nodes, even for very long or backgrounded runs.
      scheduled = Math.max(scheduled, i)
      while (scheduled < points.length && start + scheduled * duration < now + .25) schedule(scheduled++)
      if (i >= 0 && i !== active) {
        active = i
        onPointChange({ seriesId: series.id, pointId: points[i].id })
      }
      timer = window.setTimeout(tick, 16)
    } catch { finish(true) }
  }
  void context.resume().then(() => {
    start = context.currentTime + .025
    tick()
  }).catch(() => finish(true))
  return stop
}
