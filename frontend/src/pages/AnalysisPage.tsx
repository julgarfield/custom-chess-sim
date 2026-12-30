import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, errorText } from '../api'
import { BranchPanel } from '../components/BranchPanel'
import { CoachSays } from '../components/Coach'
import { CoachChat } from '../components/CoachChat'
import { Icon } from '../components/Icons'
import { EvalBar } from '../components/EvalBar'
import { BoardStage, MoveBoard, uciArrow } from '../components/MoveBoard'
import { MoveClassIcon } from '../components/MoveClassIcon'
import { formatScore, parseUci } from '../lib/fen'
import { useExplorer } from '../lib/useExplorer'
import { STANDARD_FEN, useApp } from '../store'
import type { Color, Evaluation } from '../types'

/** Any position, any moves, with the engine's opinion on demand. */
export default function AnalysisPage() {
  const { toastError } = useApp()
  const [params] = useSearchParams()
  const [base, setBase] = useState(params.get('fen') || STANDARD_FEN)
  const [input, setInput] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [side, setSide] = useState<Color>('white')
  const [engine, setEngine] = useState(true)
  const [baseEval, setBaseEval] = useState<Evaluation | null>(null)
  const x = useExplorer(base)
  const [talking, setTalking] = useState(false)
  useEffect(() => { setBaseEval(null); api.evaluate(base).then(setBaseEval).catch(toastError) }, [base, toastError])
  const ev = x.branch ? x.evaluation : baseEval

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (['INPUT', 'TEXTAREA'].includes((e.target as HTMLElement)?.tagName) || !x.branch) return
      if (e.key === 'ArrowLeft') x.go(x.branch.at - 1)
      if (e.key === 'ArrowRight') x.go(x.branch.at + 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [x])

  const load = async (e: React.FormEvent) => {
    e.preventDefault()
    try { const p = await api.position(input.trim()); setBase(p.fen); setError(null); setInput('') } catch (err) { setError(errorText(err)) }
  }
  return (
    <div className="page board-page">
      <BoardStage bar={engine ? <EvalBar score={ev?.score} orientation={side} /> : undefined}>
        <MoveBoard fen={x.fen} legal={x.position?.legal ?? []} check={x.position?.check} orientation={side} lastMove={x.step?.uci} onMove={x.play}
          arrows={engine ? uciArrow(ev?.best) : []} badges={x.verdict && x.step ? { [parseUci(x.step.uci!)!.to]: <MoveClassIcon c={x.verdict} /> } : undefined} />
      </BoardStage>
      <aside className="panel-side">
        <h1>Analysis board</h1>
        {x.branch ? <BranchPanel x={x} onBack={x.reset} backLabel="Back to the start" /> : (
          <CoachSays><p>Play moves for either side and I'll tell you what I think of each one.</p>
            {ev && engine && <p className="small muted"><b>{formatScore(ev.score)}</b> {ev.line.join(' ')}</p>}</CoachSays>
        )}
        <label className="check"><input type="checkbox" checked={engine} onChange={(e) => setEngine(e.target.checked)} />Show the engine's best move</label>
        <button className="btn" onClick={() => setSide(side === 'white' ? 'black' : 'white')}>Flip board</button>
        {talking ? (
          <CoachChat about={{ kind: 'analysis', baseFen: x.branch?.baseFen ?? base, line: x.branch ? x.branch.steps.slice(0, x.branch.at).map((s) => s.uci!) : [] }}
            starters={[{ label: "What's going on here?", send: 'What matters most in this position, for both sides?' }, { label: 'My plan is…', draft: 'My plan here is ' }]} />
        ) : <button className="btn" onClick={() => setTalking(true)}><Icon name="chat" size={17} /> Talk to the coach</button>}
        <form className="stack tight" onSubmit={load}>
          <label className="field">Set up a position (FEN)<input type="text" className="mono" value={input} placeholder={x.fen} onChange={(e) => setInput(e.target.value)} /></label>
          {error && <div className="banner error">{error}</div>}
          <button className="btn" disabled={!input.trim()}>Load position</button>
        </form>
      </aside>
    </div>
  )
}
