import { useState } from 'react'
import { CLASS_META } from './MoveClassIcon'
import { formatScore } from '../lib/fen'
import type { ReviewedMove, Score } from '../types'

const W = 1000, H = 220

/** White's winning chances through the game. Click anywhere to jump to that move. */
export function EvalGraph({ wins, scores, moves, current, onSelect }: {
  wins: number[]; scores: Score[]; moves: ReviewedMove[]; current: number; onSelect: (ply: number) => void
}) {
  const [hover, setHover] = useState<number | null>(null)
  const n = Math.max(1, wins.length - 1)
  const x = (i: number) => (i / n) * W
  const y = (w: number) => H - (w / 100) * H
  const line = wins.map((w, i) => `${x(i)},${y(w)}`).join(' L')
  const at = (e: React.PointerEvent | React.MouseEvent) => {
    const r = e.currentTarget.getBoundingClientRect()
    return Math.max(0, Math.min(n, Math.round(((e.clientX - r.left) / r.width) * n)))
  }
  const key = moves.map((m, i) => ({ m, i: i + 1 })).filter(({ m }) => ['brilliant', 'great', 'miss', 'mistake', 'blunder'].includes(m.label))
  return (
    <div className="eval-graph" role="img" aria-label="White's winning chances through the game"
      onPointerMove={(e) => setHover(at(e))} onPointerLeave={() => setHover(null)} onClick={(e) => onSelect(at(e))}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
        <path d={`M0,${H} L${line} L${W},${H} Z`} fill="#e8e6e1" />
        <line x1="0" x2={W} y1={H / 2} y2={H / 2} stroke="#8b8984" strokeWidth="1" strokeDasharray="6 6" vectorEffect="non-scaling-stroke" />
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1="0" y2={H} stroke="#9a9892" strokeWidth="1" vectorEffect="non-scaling-stroke" />}
        <line x1={x(current)} x2={x(current)} y1="0" y2={H} stroke="#6fae45" strokeWidth="2" vectorEffect="non-scaling-stroke" />
      </svg>
      {key.map(({ m, i }) => (
        <span key={i} className="eval-dot" style={{ left: `${(i / n) * 100}%`, top: `${100 - wins[i]}%`, background: CLASS_META[m.label].color }} />
      ))}
      {hover !== null && (
        <div className="eval-tip" style={{ left: `${Math.min(82, Math.max(18, (hover / n) * 100))}%` }}>
          {hover === 0 ? 'Start' : `${moves[hover - 1].coach.san} · ${CLASS_META[moves[hover - 1].label].name}`} · {formatScore(scores[hover])}
        </div>
      )}
    </div>
  )
}
