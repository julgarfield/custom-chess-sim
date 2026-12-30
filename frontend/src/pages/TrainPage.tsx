import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { plural } from '../lib/format'
import { useApp } from '../store'
import type { TrainingHome } from '../types'

export default function TrainPage() {
  const { toastError } = useApp()
  const [t, setT] = useState<TrainingHome | null>(null)
  useEffect(() => { api.training().then(setT).catch(toastError) }, [toastError])
  if (!t) return <div className="page narrow" />
  const s = t.stats
  return (
    <div className="page narrow">
      <h1 className="page-title">Train</h1>

      <section className="feature">
        <div>
          <h2 className="big-title">Your own mistakes</h2>
          {s.total === 0 ? <p>Mistakes from your reviewed games turn into puzzles here. <Link to="/review">Import games</Link> or <Link to="/play">play one</Link> to fill this up.</p>
            : <p>{s.due ? `${plural(s.due, 'position is', 'positions are')} ready.` : 'Nothing is due today.'} Each one you solve comes back after a longer gap, until it sticks. {s.mastered > 0 && `You've mastered ${s.mastered} of ${s.total}.`}</p>}
          {t.mistakeThemes.length > 1 && (
            <div className="chips">{t.mistakeThemes.map((m) => <Link key={m.id} className="chip" to={`/train/mistakes?theme=${m.id}`}>{m.name} <span className="muted">{m.count}</span></Link>)}</div>
          )}
        </div>
        {s.due > 0 && <Link className="btn primary big" to="/train/mistakes">Start</Link>}
      </section>

      <section>
        <div className="section-head"><h2>Tactics</h2><p className="muted">Puzzles from real games, by theme. Needs an internet connection.</p></div>
        <div className="chips large">{t.tacticThemes.map((x) => <Link key={x.id} className="chip" to={`/train/tactics/${x.id}`}>{x.name}</Link>)}</div>
      </section>

      <section>
        <div className="section-head"><h2>Openings</h2><p className="muted">Learn the moves and the reason for each, then play them from memory.</p></div>
        {(['white', 'black'] as const).map((side) => (
          <div key={side}>
            <h3>With {side}</h3>
            <div className="tiles">
              {t.openings.filter((o) => o.side === side).map((o) => (
                <Link key={o.id} className="tile" to={`/train/openings/${o.id}`}><b>{o.name}</b><span className="small">{o.summary}</span><span className="small muted">{o.level}</span></Link>
              ))}
            </div>
          </div>
        ))}
      </section>

      <section>
        <div className="section-head"><h2>Endgames</h2><p className="muted">Play the positions everyone should know against the engine at full strength.</p></div>
        <div className="tiles">
          {t.endgames.map((d) => (
            <Link key={d.id} className="tile" to={`/train/endgames/${d.id}`}><b>{d.name}</b><span className="small">{d.summary}</span><span className="small muted">{d.level} · {d.goal === 'win' ? 'Win it' : 'Hold the draw'}</span></Link>
          ))}
        </div>
      </section>
    </div>
  )
}
