import { useEffect, useMemo, useState } from 'react'
import { ClipboardCheck, Copy, Download, Fingerprint } from 'lucide-react'
import type { Model, Translate } from '../model'
import type { ChartProjectState, ExportResponse } from '../types/api'
import { sessionBundle } from '../utils/session'
import { Diagnostics } from './CalibrationPanel'

async function csvDigest(csv: string) {
  const bytes = new TextEncoder().encode(csv)
  const hash = await crypto.subtle.digest('SHA-256', bytes)
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('')
}

function parse(raw: string): unknown {
  try { return JSON.parse(raw) }
  catch { return null }
}

export function AuditPanel({ project, model, result, t, copy, download }: {
  project: ChartProjectState; model: Model; result: ExportResponse; t: Translate
  copy: (value: string) => void; download: (value: string, name: string, type: string) => void
}) {
  const { csv, provenance_json } = result
  const provenance = useMemo(() => parse(provenance_json), [provenance_json])
  const formatted = JSON.stringify(provenance, null, 2)
  const [digest, setDigest] = useState<string | null>()
  useEffect(() => {
    let current = true
    setDigest(undefined)
    csvDigest(csv).then(hash => { if (current) setDigest(hash) }).catch(() => { if (current) setDigest(null) })
    return () => { current = false }
  }, [csv])
  const claimed = provenance && typeof provenance === 'object' && 'csv_sha256' in provenance &&
    typeof provenance.csv_sha256 === 'string' ? provenance.csv_sha256.toLowerCase() : null
  const total = project.series.reduce((n,s) => n + s.points.length, 0)
  const edited = project.series.reduce((n,s) => n + s.points.filter(p => p.manually_adjusted).length, 0)
  const ratio = (n: number) => total ? `${n} · ${(n/total*100).toFixed(1)}%` : '0 · —'
  function save() {
    const bundle = sessionBundle(project, model, provenance, digest ?? claimed)
    download(JSON.stringify({ ...bundle, csv }, null, 2), 'chart.chartsight.json', 'application/json')
  }

  return <div className="report audit">
    <article>
      <h3><ClipboardCheck/>{t('数据完整性', 'Data integrity')}</h3>
      <dl>
        <div><dt>{t('总点数', 'Total points')}</dt><dd>{total}</dd></div>
        <div><dt>{t('自动提取', 'Automatic')}</dt><dd>{ratio(total-edited)}</dd></div>
        <div><dt>{t('人工核验', 'Manual edits')}</dt><dd>{ratio(edited)}</dd></div>
      </dl>
      <Diagnostics model={model} t={t}/>
      <h4><Fingerprint/>CSV SHA-256</h4>
      <code>{digest ?? claimed ?? (digest === null ? t('浏览器无法计算摘要', 'Digest unavailable') : '…')}</code>
      {claimed && digest && (claimed === digest ?
        <p className="verified">{t('与溯源记录一致', 'Matches provenance')}</p> :
        <p role="alert">{t('CSV 摘要与溯源记录不一致', 'CSV digest differs from provenance')}</p>)}
      {!digest && claimed && <p>{t('服务端摘要，浏览器尚未核对。', 'Server digest. Not verified locally.')}</p>}
    </article>
    <h3>{t('溯源记录', 'Provenance')} · JSON</h3>
    {provenance ? <pre><code>{formatted}</code></pre> : <p role="alert">{t('缺少有效的溯源 JSON。', 'Missing valid provenance JSON.')}</p>}
    <button disabled={!provenance} onClick={() => copy(provenance_json)}><Copy/>{t('复制 JSON', 'Copy JSON')}</button>
    <button className="primary" disabled={!provenance || digest === undefined} onClick={save}>
      <Download/>{t('下载溯源审计包', 'Download audit bundle')} (.chartsight.json)
    </button>
    <p>{t('包含长表 CSV、溯源记录与完整项目。重新打开时请先载入原图。', 'Includes long CSV, provenance and project state. Load the source image before reopening.')}</p>
  </div>
}
