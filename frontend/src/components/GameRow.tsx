import { Link } from 'react-router-dom'
import { outcomeText, shortDate, SOURCE_NAMES, timeControl } from '../lib/format'
import type { GameSummary } from '../types'

export function GameRow({ g }: { g: GameSummary }) {
  const me = g.userColor
  const acc = me && g.accuracy ? g.accuracy[me] : null
  const state = g.analysisState
  const pct = g.progress?.total ? Math.round((g.progress.done / g.progress.total) * 100) : 0
  return (
    <Link to={`/review/${g.id}`} className="game-row">
      <span className={`outcome ${g.outcome ?? 'none'}`}>{outcomeText(g.outcome) || g.result}</span>
      <span className="game-main">
        <span className="game-players">
          {me ? <>vs {me === 'white' ? g.black : g.white}<span className="muted"> {(me === 'white' ? g.blackElo : g.whiteElo) ?? ''}</span></>
            : <>{g.white} – {g.black}</>}
        </span>
        <span className="small muted clip">{g.opening?.name ?? 'Custom position'}</span>
      </span>
      <span className="game-meta small muted">
        {[me && `as ${me}`, timeControl(g.timeControl), SOURCE_NAMES[g.source]].filter(Boolean).join(' · ')}
      </span>
      <span className="game-date small muted">{shortDate(g.playedAt)}</span>
      <span className="game-acc">
        {state === 'done' ? (acc != null ? <><b>{acc.toFixed(0)}</b><span className="small muted">accuracy</span></> : <span className="small muted">Reviewed</span>)
          : state === 'running' ? <span className="small muted">Reviewing {pct}%</span>
            : state === 'queued' ? <span className="small muted">In line</span>
              : state === 'error' ? <span className="small bad-text">Failed</span> : <span className="small muted">Not reviewed</span>}
      </span>
    </Link>
  )
}
