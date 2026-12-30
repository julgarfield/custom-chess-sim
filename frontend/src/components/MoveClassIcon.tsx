import type { MoveClassification } from '../types'

export const CLASS_META: Record<MoveClassification['label'], { symbol: string; color: string; name: string }> = {
  brilliant: { symbol: '!!', color: '#1baca6', name: 'Brilliant' },
  great: { symbol: '!', color: '#5c8bb0', name: 'Great move' },
  book: { symbol: '📖', color: '#a88865', name: 'Book' },
  best: { symbol: '★', color: '#81b64c', name: 'Best' },
  excellent: { symbol: '👍', color: '#81b64c', name: 'Excellent' },
  good: { symbol: '✓', color: '#95b776', name: 'Good' },
  inaccuracy: { symbol: '?!', color: '#f7c045', name: 'Inaccuracy' },
  miss: { symbol: '✕', color: '#e0645a', name: 'Miss' },
  mistake: { symbol: '?', color: '#e58f2a', name: 'Mistake' },
  blunder: { symbol: '??', color: '#ca3431', name: 'Blunder' },
  forced: { symbol: '□', color: '#97af8b', name: 'Forced' },
}

export const CLASS_ORDER: MoveClassification['label'][] =
  ['brilliant', 'great', 'book', 'best', 'excellent', 'good', 'inaccuracy', 'miss', 'mistake', 'blunder', 'forced']

export function classTooltip(c: MoveClassification): string {
  const meta = CLASS_META[c.label]
  const parts = [meta.name]
  if (c.label !== 'forced') parts.push(`winning chance ${(c.wpBefore * 100).toFixed(0)}% → ${(c.wpAfter * 100).toFixed(0)}%`)
  if (c.accuracy !== undefined && c.label !== 'forced') parts.push(`move accuracy ${c.accuracy.toFixed(0)}`)
  if (c.bestSan && !['best', 'brilliant', 'great', 'forced', 'book'].includes(c.label)) parts.push(`best was ${c.bestSan}`)
  return parts.join(' · ')
}

export function MoveClassIcon({ c, size = 16, style, title }: { c: Pick<MoveClassification, 'label'> & Partial<MoveClassification>; size?: number; style?: React.CSSProperties; title?: string }) {
  const meta = CLASS_META[c.label]
  const emoji = c.label === 'excellent' || c.label === 'book'
  return (
    <span
      className="mclass"
      title={title ?? (c.wpBefore === undefined ? meta.name : classTooltip(c as MoveClassification))}
      aria-label={meta.name}
      style={{ width: size, height: size, fontSize: emoji ? size * 0.58 : size * (meta.symbol.length > 1 ? 0.56 : 0.68), background: meta.color, ...style }}
    >
      {meta.symbol}
    </span>
  )
}

export const isBad = (l: MoveClassification['label']) => ['inaccuracy', 'miss', 'mistake', 'blunder'].includes(l)
export const isSerious = (l: MoveClassification['label']) => ['miss', 'mistake', 'blunder'].includes(l)
