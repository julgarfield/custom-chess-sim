import { formatScore, scoreToBar } from '../lib/fen'
import type { Score } from '../types'

export function EvalBar({ score, orientation }: { score: Score | null | undefined; orientation: 'white' | 'black' }) {
  const share = scoreToBar(score)
  const pct = Math.round(share * 1000) / 10
  const flipped = orientation === 'black'
  const label = formatScore(score)
  const whiteAhead = share >= 0.5
  return (
    <div className="eval-bar" title={`Evaluation (White's view): ${label}`} style={flipped ? { transform: 'rotate(180deg)' } : undefined}>
      <div className="white-part" style={{ height: `${pct}%` }} />
      <div
        className="label"
        style={{
          ...(whiteAhead ? { bottom: 3, color: '#222' } : { top: 3, color: '#eee' }),
          ...(flipped ? { transform: 'rotate(180deg)' } : {}),
        }}
      >
        {score?.cp != null ? Math.abs(score.cp / 100).toFixed(1) : label.replace(/[-+]/, '')}
      </div>
    </div>
  )
}
