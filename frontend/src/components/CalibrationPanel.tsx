import { ChartNoAxesCombined, ChevronDown, Crosshair, LoaderCircle, Palette, Pipette, ScanLine, SlidersHorizontal, Trash2, ScanSearch } from 'lucide-react'
import type { ReactNode } from 'react'
import type { ChartType, Scale, SeriesSpec } from '../types/api'
import { anchors, calibrate, chartNames, fmt, type Edit, type Model, type Translate } from '../model'
import { Field } from './Field'

function Section({ title, icon, children }: { title: string; icon: ReactNode; children: ReactNode }) {
  return <details open>
    <summary>{icon}{title}<ChevronDown/></summary>
    <div className="settings">{children}</div>
  </details>
}

export function Diagnostics({ model, t }: { model: Model; t: Translate }) {
  const { metrics: m, calibration: c } = model
  return <div className="metrics">
    <div><strong>{t('校准精度', 'Precision')}</strong><span>±0.5 px</span><span>∠ {fmt(m?.axis_angle_deg)}°</span></div>
    <div>px/{t('单位', 'unit')} <span>X {fmt(m?.pixels_per_unit_x)}</span><span>Y {fmt(m?.pixels_per_unit_y)}</span></div>
    {m && <div>{t('误差', 'Error')} <span>X {m.estimated_error_x === null ? '—' : '±' + (c.x_scale === 'log10' ? fmt(m.estimated_error_x * 100) + '%' : fmt(m.estimated_error_x))}</span>
      <span>Y {m.estimated_error_y === null ? '—' : '±' + (c.y_scale === 'log10' ? fmt(m.estimated_error_y * 100) + '%' : fmt(m.estimated_error_y))}</span></div>}
    {m && (['x','y'] as const).map(axis => {
      const n = m[`matched_ticks_${axis}`] ?? 0
      const r2 = m[`r2_${axis}`]
      const rms = m[`rms_residual_px_${axis}`]
      return (n > 0 || r2 != null) && <p key={axis} className="fit">
        {axis.toUpperCase()} {t('拟合', 'fit')} R²={r2?.toFixed(4) ?? '—'} · RMS {rms?.toFixed(2) ?? '—'}px · {n} {t('刻度', 'ticks')}
      </p>
    })}
  </div>
}

const okabeIto = ['#000000','#E69F00','#56B4E9','#009E73','#F0E442','#0072B2','#D55E00','#CC79A7']

interface Props {
  t: Translate
  model: Model
  edit: Edit
  active?: string
  activate: (id: string) => void
  sample: () => void
  step: string
  analyze: () => void
  extract: () => void
}
export function CalibrationPanel({ t, model, edit, active, activate, sample, step, analyze, extract }: Props) {
  const { metadata: meta, calibration: c, metrics: m, specs, image } = model
  const names = chartNames(t)
  const current = specs.find(s => s.id === active)
  function changeSpec(id: string, change: Partial<SeriesSpec> | null) {
    if (!change) {
      edit({ specs: specs.filter(s => s.id !== id), series: model.series.filter(s => s.id !== id) })
      return
    }
    const { tolerance, ...style } = change
    edit({
      specs: specs.map(s => s.id === id ? { ...s, ...change } : s),
      ...(tolerance !== undefined ? {} : { series: model.series.map(s => s.id === id ? { ...s, ...style } : s) }),
    })
  }
  function text(key: 'title' | 'x_label' | 'y_label' | 'units_x' | 'units_y', label: string) {
    return <label>{label}<Field label={label} value={meta[key]} placeholder="—"
      commit={value => edit({ metadata: { ...meta, [key]: value } })}/></label>
  }
  return <aside className="panel calibration" aria-labelledby="settings-title">
    <h2 id="settings-title"><SlidersHorizontal/>{t('校准与系列', 'Calibration & series')}</h2>
    <fieldset disabled={!image || !!step} className="settings-body">
      <Section title={t('图表语义信息', 'Chart metadata')} icon={<ChartNoAxesCombined/>}>
        <label className="inline-field">{t('图表类型', 'Type')}
          <select value={meta.chart_type} onChange={e => edit({ metadata: { ...meta, chart_type: e.target.value as ChartType } })}>
            {Object.entries(names).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <div className="inline-field title-field">{text('title', t('图表标题', 'Title'))}</div>
        <div className="pair">
          {text('x_label', t('X 轴标签', 'X label'))}{text('y_label', t('Y 轴标签', 'Y label'))}
          {text('units_x', t('X 轴单位', 'X units'))}{text('units_y', t('Y 轴单位', 'Y units'))}
        </div>
      </Section>
      <Section title={t('像素坐标校准', 'Axis calibration')} icon={<Crosshair/>}>
        <div className="pair">
          {anchors.map(k => <label className={'anchor-field ' + k[0]} key={k}>
            <b>{k.toUpperCase()}</b><Field label={k.toUpperCase()} numeric value={c[k].value}
              commit={value => edit(calibrate(model, { ...c, [k]: { ...c[k], value: +value } }))}/>
          </label>)}
          {(['x_scale', 'y_scale'] as const).map(key => <label key={key}>
            {key[0].toUpperCase() + t(' 轴刻度', ' scale')}
            <select disabled={key === 'x_scale' && c.x_is_categorical} value={c[key]}
              onChange={e => edit(calibrate(model, { ...c, [key]: e.target.value as Scale }))}>
              <option value="linear">{t('线性', 'Linear')}</option><option value="log10">{t('对数', 'Log')} (log10)</option>
            </select>
          </label>)}
        </div>
        <label className="check"><input type="checkbox" checked={c.x_is_categorical}
          onChange={e => edit(calibrate(model, { ...c, x_is_categorical: e.target.checked }))}/>{t('X 轴为分类标签', 'Categorical X axis')}</label>
        <Diagnostics model={model} t={t}/>
        {image && !m && <p role="alert">{t(
          '请分开锚点，并为每条数值轴的两个锚点设置不同的值。对数轴的值必须大于 0。',
          'Separate the anchors and set distinct values on each numeric axis. Log scales require positive values.',
        )}</p>}
      </Section>
      <Section title={t('数据系列与颜色', 'Series & colors')} icon={<Palette/>}>
        {specs.map(s => <div key={s.id} className={'spec ' + (active === s.id ? 'active' : '')}>
          <input type="radio" name="series" aria-label={t('激活 ', 'Activate ') + s.name} checked={active === s.id} onChange={() => activate(s.id)}/>
          <input type="color" aria-label={s.name + t(' 颜色', ' color')} title={s.color_hex} value={s.color_hex}
            onChange={e => changeSpec(s.id, { color_hex: e.target.value })}/>
          <Field label={t('系列名称 ', 'Series name ') + s.name} value={s.name} commit={name => changeSpec(s.id, { name })}/>
          <button className="icon danger" aria-label={t('删除系列 ', 'Delete series ') + s.name} onClick={() => changeSpec(s.id, null)}><Trash2/></button>
        </div>)}
        {current && <div className="palette" role="group" aria-label={'Okabe–Ito · ' + current.name}>
          <span>Okabe–Ito</span>
          {okabeIto.map(hex => <button key={hex} type="button" title={hex}
            aria-label={current.name + ' ' + hex} aria-pressed={current.color_hex.toUpperCase() === hex}
            style={{ backgroundColor: hex }} onClick={() => changeSpec(current.id, { color_hex: hex })}/>)}
        </div>}
        <button className="dashed" onClick={sample}><Pipette/>{t('吸管取色添加系列', 'Sample a new series')}</button>
        <label className="range-field">{t('颜色容差', 'Tolerance')}<input type="range" min="10" max="80" disabled={!current}
          value={current?.tolerance ?? 35} onChange={e => current && changeSpec(current.id, { tolerance: +e.target.value })}/>
          <output>{current?.tolerance ?? 35}</output></label>
        {meta.chart_type === 'line' && <label className="range-field">{t('采样密度', 'Samples')}<input type="range" min="5" max="100"
          value={model.samples} onChange={e => edit({ samples: +e.target.value })}/><output>{model.samples}</output></label>}
        <label className="check"><input type="checkbox" checked={model.extractErrorBars}
          onChange={e => edit({ extractErrorBars: e.target.checked })}/>{t('提取误差棒 (Error Bars)', 'Extract error bars')}</label>
        {meta.chart_type === 'line' && <label className="check"><input type="checkbox" checked={model.bridgeDashedGaps}
          onChange={e => edit({ bridgeDashedGaps: e.target.checked })}/>{t('虚线断点桥接 (Dashed Lines)', 'Bridge dashed gaps')}</label>}
      </Section>
    </fieldset>
    <div className="workflow">
      <button disabled={!image || !!step} onClick={analyze}>{step === 'analyze' ? <LoaderCircle className="spin"/> : <ScanLine/>}{t('智能定位坐标轴', 'Detect axes')}</button>
      <button className="primary" disabled={!image || !!step || !m || !specs.length} onClick={extract}>
        {step === 'extract' ? <LoaderCircle className="spin"/> : <ScanSearch/>}{t('CV 像素级提取', 'Extract data with CV')}</button>
    </div>
  </aside>
}
