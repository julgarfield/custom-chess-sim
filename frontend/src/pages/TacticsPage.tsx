import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, errorText } from '../api'
import { CoachSays } from '../components/Coach'
import { BoardStage, MoveBoard, uciArrow } from '../components/MoveBoard'
import { useGuidedLine } from '../lib/useGuidedLine'
import { useApp } from '../store'
import type { Tactic, TrainingHome } from '../types'

const LEVELS = [['easiest', 'Easiest'], ['easier', 'Easier'], ['normal', 'Normal'], ['harder', 'Harder'], ['hardest', 'Hardest']]

export default function TacticsPage() {
  const { theme = 'mix' } = useParams()
  const { toastError } = useApp()
  const navigate = useNavigate()
  const [level, setLevel] = useState(() => { try { return localStorage.getItem('tempo.tactics') ?? 'easier' } catch { return 'easier' } })
  const [puzzle, setPuzzle] = useState<Tactic | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [home, setHome] = useState<TrainingHome | null>(null)
  const [tally, setTally] = useState({ right: 0, total: 0 })
  const token = useRef(0)

  useEffect(() => { api.training().then(setHome).catch(toastError) }, [toastError])
  const next = useCallback(() => {
    const t = ++token.current
    setPuzzle(null); setError(null)
    api.tactic(theme, level).then((p) => { if (t === token.current) setPuzzle(p) }).catch((e) => { if (t === token.current) setError(errorText(e)) })
  }, [theme, level])
  useEffect(() => { next() }, [next])

  const controls = (
    <div className="row nowrap">
      <label className="field grow">Theme
        <select value={theme} onChange={(e) => navigate(`/train/tactics/${e.target.value}`)}>{home?.tacticThemes.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
      <label className="field">Difficulty
        <select value={level} onChange={(e) => { setLevel(e.target.value); try { localStorage.setItem('tempo.tactics', e.target.value) } catch { /* private mode */ } }}>
          {LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
    </div>
  )
  const title = <div className="spread"><h1>Tactics</h1>{tally.total > 0 && <span className="muted">{tally.right} of {tally.total} right</span>}</div>

  if (!puzzle) {
    return (
      <div className="page board-page">
        <BoardStage><MoveBoard fen="8/8/8/8/8/8/8/8 w - - 0 1" orientation="white" /></BoardStage>
        <aside className="panel-side">{title}{controls}
          {error ? <CoachSays title="No puzzle this time"><p>{error}</p><div className="row"><button className="btn" onClick={next}>Try again</button><Link className="btn ghost" to="/train">Other training</Link></div></CoachSays>
            : <CoachSays><p className="muted">Finding a puzzle…</p></CoachSays>}
        </aside>
      </div>
    )
  }
  return <Solve key={puzzle.id} puzzle={puzzle} title={title} controls={controls} onNext={next}
    onResult={(ok) => { setTally((t) => ({ right: t.right + (ok ? 1 : 0), total: t.total + 1 })); api.logTraining('tactic', theme, ok).catch(toastError) }} />
}

function Solve({ puzzle, title, controls, onNext, onResult }: { puzzle: Tactic; title: React.ReactNode; controls: React.ReactNode; onNext: () => void; onResult: (ok: boolean) => void }) {
  const g = useGuidedLine(puzzle.steps, puzzle.finalFen, puzzle.side)
  const [shown, setShown] = useState(-1)
  const sent = useRef(false)
  const report = (ok: boolean) => { if (!sent.current) { sent.current = true; onResult(ok) } }
  useEffect(() => { if (g.misses > 0) report(false) }, [g.misses]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (g.finished) report(g.misses === 0) }, [g.finished]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="page board-page">
      <BoardStage>
        <MoveBoard fen={g.fen} legal={g.mine ? g.step!.legal : []} orientation={puzzle.side} onMove={g.play} check={g.step?.check}
          lastMove={g.previous?.uci ?? puzzle.lastMove} arrows={shown === g.at && g.step ? uciArrow(g.step.uci) : []} />
      </BoardStage>
      <aside className="panel-side">
        {title}{controls}
        {g.finished ? (
          <CoachSays title={g.misses ? 'Solved, with some help.' : 'Solved!'} tone="good">
            <p>{puzzle.steps.map((s) => s.san).join(' ')}</p>
            <p className="small muted">Puzzle rating {puzzle.rating}. <a href={puzzle.url} target="_blank" rel="noreferrer">See it on Lichess</a></p>
          </CoachSays>
        ) : g.wrong ? (
          <CoachSays title="Not the move." tone="bad"><p>Look at checks, captures and threats, then try again.</p></CoachSays>
        ) : (
          <CoachSays title={g.at === 0 ? `${puzzle.side === 'white' ? 'White' : 'Black'} to move` : g.mine ? 'Good. Keep going.' : 'Good.'}><p>Find the best move.</p></CoachSays>
        )}
        {g.finished ? <button className="btn primary big" autoFocus onClick={onNext}>Next puzzle</button>
          : <button className="btn" disabled={!g.mine || shown === g.at} onClick={() => { g.addMiss(); setShown(g.at) }}>Show the move</button>}
      </aside>
    </div>
  )
}
