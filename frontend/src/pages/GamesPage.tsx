import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { GameRow } from '../components/GameRow'
import { ImportForm } from '../components/ImportForm'
import { plural } from '../lib/format'
import { useLibrary } from '../lib/useLibrary'

export default function GamesPage() {
  const { games, reload } = useLibrary()
  const [adding, setAdding] = useState(false)
  const [q, setQ] = useState('')
  const [show, setShow] = useState<'all' | 'win' | 'loss' | 'draw'>('all')
  const [limit, setLimit] = useState(40)
  const waiting = games?.filter((g) => g.analysisState === 'queued' || g.analysisState === 'running').length ?? 0

  const shown = useMemo(() => (games ?? []).filter((g) =>
    (show === 'all' || g.outcome === show)
    && (!q || `${g.white} ${g.black} ${g.opening?.name ?? ''}`.toLowerCase().includes(q.toLowerCase()))), [games, q, show])

  if (!games) return <div className="page narrow" />
  const open = adding || games.length === 0
  return (
    <div className="page narrow">
      <div className="spread page-title">
        <h1>Game review</h1>
        <div className="row">
          <Link className="btn ghost" to="/analysis">Analysis board</Link>
          {games.length > 0 && <button className="btn primary" onClick={() => setAdding(!adding)}>{adding ? 'Close' : 'Import games'}</button>}
        </div>
      </div>
      {open && <section className="card" style={{ maxWidth: 560 }}><ImportForm onDone={reload} /></section>}
      {games.length === 0 ? <p className="muted">Games you finish on the <Link to="/play">Play</Link> page are saved here too.</p> : (
        <>
          <div className="row filters">
            <input type="text" placeholder="Player or opening" aria-label="Filter by player or opening" value={q} onChange={(e) => setQ(e.target.value)} />
            <div className="seg">
              {([['all', 'All'], ['win', 'Won'], ['loss', 'Lost'], ['draw', 'Drew']] as const).map(([k, l]) => (
                <button key={k} className={show === k ? 'on' : ''} aria-pressed={show === k} onClick={() => setShow(k)}>{l}</button>
              ))}
            </div>
            <span className="muted small right">{waiting > 0 ? `Reviewing, ${plural(waiting, 'game')} to go` : plural(shown.length, 'game')}</span>
          </div>
          <div className="list">
            {shown.slice(0, limit).map((g) => <GameRow key={g.id} g={g} />)}
            {shown.length === 0 && <div className="empty">No games match.</div>}
          </div>
          {shown.length > limit && <button className="btn" onClick={() => setLimit(limit + 40)}>Show more</button>}
        </>
      )}
    </div>
  )
}
