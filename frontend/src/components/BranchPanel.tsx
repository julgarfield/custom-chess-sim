import { CoachCard, CoachSays } from './Coach'
import { formatScore } from '../lib/fen'
import type { useExplorer } from '../lib/useExplorer'

/** The side line being explored: its moves, the verdict on the last one, and the engine's view. */
export function BranchPanel({ x, onBack, backLabel }: { x: ReturnType<typeof useExplorer>; onBack: () => void; backLabel: string }) {
  if (!x.branch) return null
  const { steps, at } = x.branch
  return (
    <>
      {x.verdict ? <CoachCard c={x.verdict} /> : (
        <CoachSays title="Exploring">
          <p className="muted">Step through the line with the arrow keys, or play your own moves on the board.</p>
        </CoachSays>
      )}
      <div className="branch">
        <div className="branch-moves">
          <button className={at === 0 ? 'cur' : ''} onClick={() => x.go(0)}>Start</button>
          {steps.map((s, i) => <button key={i} className={at === i + 1 ? 'cur' : ''} onClick={() => x.go(i + 1)}>{s.san}</button>)}
        </div>
        <div className="small muted branch-eval">
          {x.position?.checkmate ? 'Checkmate' : x.position?.over ? 'Draw' : x.evaluation
            ? <><b>{formatScore(x.evaluation.score)}</b> {x.evaluation.line.slice(0, 6).join(' ')}</> : 'Evaluating…'}
        </div>
        <button className="btn" onClick={onBack}>{backLabel}</button>
      </div>
    </>
  )
}
