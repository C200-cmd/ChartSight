// The chart and data table share the same shapes, even when filtering rows.
export function SeriesMarker({ index }: { index: number }) {
  switch (index % 4) {
    case 0: return <circle r="4.8" data-marker="circle"/>
    case 1: return <rect x="-4.5" y="-4.5" width="9" height="9" data-marker="square"/>
    case 2: return <path d="M0 -6L5.6 4.4H-5.6Z" data-marker="triangle"/>
    default: return <path d="M0 -6L5.5 0L0 6L-5.5 0Z" data-marker="diamond"/>
  }
}

export function SeriesSymbol({ index, color }: { index: number; color: string }) {
  return <svg className="series-symbol" viewBox="-7 -7 14 14" aria-hidden="true" fill={color} stroke="var(--muted)" strokeWidth=".7">
    <SeriesMarker index={index}/>
  </svg>
}
