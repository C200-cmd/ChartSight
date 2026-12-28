import { useState } from 'react'

// A local draft permits intermediate signs, decimals and exponents during typing.
export function Field({ label, value, commit, numeric = false, placeholder, min, max, compactNumber = false }: {
  label: string; value: string | number; commit: (value: string) => void
  numeric?: boolean; placeholder?: string; min?: number; max?: number; compactNumber?: boolean
}) {
  const [draft, setDraft] = useState<string | null>(null)
  const [focused, focus] = useState(false)
  // Only shorten display text. The original value stays available to assistive
  // technology and is never rounded on focus/blur or in an export.
  const compact = compactNumber && numeric && typeof value === 'number' && String(value).length > 8
    ? Number(value.toPrecision(5)) : value
  return <input min={min} max={max} aria-valuetext={numeric && draft === null ? String(value) : undefined}
    title={String(value)} onFocus={() => focus(true)} aria-label={label} type={numeric ? 'number' : 'text'} step={max !== undefined ? 1 : numeric ? 'any' : undefined}
    placeholder={placeholder} value={draft ?? (focused ? value : compact)} onChange={e => setDraft(e.target.value)}
    onKeyDown={e => {
      if (e.key === 'Enter') e.currentTarget.blur()
      if (e.key === 'Escape') setDraft(null)
    }}
    onBlur={() => {
      focus(false)
      if (draft !== null && draft !== String(value) && (!numeric || (draft && Number.isFinite(+draft)))) commit(draft)
      setDraft(null)
    }} />
}
