import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { outcomeText, plural, shortDate } from '../lib/format'
import { useApp } from '../store'
import type { Habit, Insights } from '../types'

const cap = (s: string) => s[0].toUpperCase() + s.slice(1)

export default function InsightsPage() {
  const { toastError } = useApp()
  const navigate = useNavigate()
  const [d, setD] = useState<Insights | null>(null)
  const [habits, setHabits] = useState<Habit[]>([])
  useEffect(() => { api.habits().then(setHabits).catch(() => undefined) }, [])
  useEffect(() => { api.insights().then(setD).catch(toastError) }, [toastError])
  if (!d) return <div className="page narrow" />
  if (!d.analysed) {
    return (
      <div className="page narrow">
        <h1 className="page-title">Insights</h1>
        <p className="lead">This page shows your patterns across games: which mistakes repeat, which openings work, and whether you're improving. It fills in once your games are reviewed.</p>
        {d.unassigned > 0 && <p>{plural(d.unassigned, 'game has', 'games have')} no side set. Open one and choose who you were, or add your username in <Link to="/settings">Settings</Link>.</p>}
        <div><Link className="btn primary" to="/review">Import games</Link></div>
      </div>
    )
  }
  const phases = ['opening', 'middlegame', 'endgame'].filter((p) => d.phases[p] != null)
  const weakest = phases.length > 1 ? phases.reduce((a, b) => (d.phases[b] < d.phases[a] ? b : a)) : null
  const max = Math.max(...d.themes.map((t) => t.count), 1)
  const trend = d.trend.map((t, i) => ({ ...t, n: i + 1 }))
  const delta = d.recentAccuracy != null && d.accuracy != null ? d.recentAccuracy - d.accuracy : 0
  return (
    <div className="page narrow">
      <h1 className="page-title">Insights</h1>
      <p className="muted">From {plural(d.analysed, 'reviewed game')} and {plural(d.moves, 'move')} of yours.
        {d.analysed < 10 && ' Small sample: patterns get reliable from about ten games.'}</p>

      <section>
        <div className="section-head"><h2>What goes wrong</h2><p className="muted">The cause behind each of your mistakes and blunders.</p></div>
        {d.themes.length === 0 ? <p>No serious mistakes so far.</p> : (
          <div className="themes">
            {d.themes.map((t, i) => (
              <details key={t.id} open={i === 0}>
                <summary>
                  <span className="theme-name">{t.name}</span>
                  <span className="theme-bar"><span style={{ width: `${(t.count / max) * 100}%` }} /></span>
                  <span className="theme-n">{t.count}</span>
                </summary>
                <div className="theme-body">
                  <p>{t.advice}</p>
                  <div className="row">
                    <Link className="btn small" to={`/train/mistakes?theme=${t.id}`}>Replay these positions</Link>
                    {t.practice && <Link className="btn small" to={`/train/tactics/${t.practice}`}>Practice puzzles</Link>}
                    <span className="small muted">Seen in {t.examples.map((e, k) => <span key={k}>{k > 0 && ', '}<Link to={`/review/${e.gameId}?ply=${e.ply}`}>{e.san}</Link></span>)}</span>
                  </div>
                </div>
              </details>
            ))}
          </div>
        )}
      </section>

      {habits.length > 0 && (
        <section>
          <h2>How you think</h2>
          <p className="muted">Thinking habits the coach noticed when you explained your moves.</p>
          <ul className="habits">{habits.map((h) => (
            <li key={h.id}><span>{h.text}</span>
              {h.gameId && h.ply ? <Link className="small" to={`/review/${h.gameId}?ply=${h.ply}&coach=1`}>{h.about}</Link> : <span className="small muted">{h.about}</span>}
              <button className="btn ghost small" aria-label={`Remove: ${h.text}`} onClick={() => api.forgetHabit(h.id).then(setHabits).catch(toastError)}>Remove</button></li>
          ))}</ul>
        </section>
      )}

      <div className="two">
        <section className="card">
          <h2>Accuracy</h2>
          <p className="stat">{d.recentAccuracy?.toFixed(1) ?? '–'} <span className="muted small">{d.trend.length > 10
            ? `last 10 games, ${Math.abs(delta) < 0.5 ? 'level with' : `${Math.abs(delta).toFixed(1)} ${delta > 0 ? 'above' : 'below'}`} your average` : 'average'}</span></p>
          {trend.length > 1 && (
            <div style={{ height: 180 }}>
              <ResponsiveContainer>
                <LineChart data={trend} margin={{ top: 6, right: 6, bottom: 0, left: -22 }} onClick={(e: any) => { const id = e?.activePayload?.[0]?.payload?.id; if (id) navigate(`/review/${id}`) }}>
                  <CartesianGrid stroke="#34322e" vertical={false} />
                  <XAxis dataKey="n" hide />
                  <YAxis domain={[(m: number) => Math.max(0, Math.floor(m / 10) * 10 - 5), 100]} tick={{ fill: '#a19e97', fontSize: 12 }} stroke="#34322e" tickLine={false} />
                  <Tooltip cursor={{ stroke: '#6b6862' }} content={({ payload }) => {
                    const p = payload?.[0]?.payload as (typeof trend)[number] | undefined
                    return p ? <div className="tip"><b>{p.accuracy.toFixed(1)}</b> vs {p.opponent}<br /><span className="muted">{[outcomeText(p.outcome), shortDate(p.at)].filter(Boolean).join(', ')}</span></div> : null
                  }} />
                  <Line dataKey="accuracy" stroke="#7dbb52" strokeWidth={2} dot={trend.length < 25 ? { r: 4, fill: '#7dbb52', strokeWidth: 0 } : false} activeDot={{ r: 5 }} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
        <section className="card">
          <h2>By phase</h2>
          <div className="phases">
            {phases.map((p) => (
              <div key={p}><div className="spread"><span>{cap(p)}</span><b>{d.phases[p].toFixed(0)}</b></div>
                <div className="bar neutral"><div style={{ width: `${d.phases[p]}%` }} /></div></div>
            ))}
          </div>
          {weakest && <p className="small muted">Your {weakest} has the most room to improve.{weakest === 'endgame' ? <> Try the <Link to="/train">endgame drills</Link>.</> : weakest === 'opening' ? <> Try an <Link to="/train">opening lesson</Link>.</> : null}</p>}
          <h2 style={{ marginTop: 20 }}>Results</h2>
          {(['white', 'black'] as const).map((c) => {
            const r = d.results[c], n = r.win + r.draw + r.loss
            return n > 0 && <div key={c} className="spread result-line"><span>{cap(c)}</span><span>{r.win} won, {r.draw} drew, {r.loss} lost</span><b>{Math.round(((r.win + r.draw / 2) / n) * 100)}%</b></div>
          })}
        </section>
      </div>

      {d.openings.length > 0 && (
        <section>
          <div className="section-head"><h2>Your openings</h2></div>
          <div className="scroll-x"><table className="data">
            <thead><tr><th>Opening</th><th>Side</th><th className="num">Games</th><th className="num">Won</th><th className="num">Drew</th><th className="num">Lost</th><th className="num">Accuracy</th></tr></thead>
            <tbody>{d.openings.map((o) => (
              <tr key={o.name + o.color}><td>{o.name}</td><td>{cap(o.color)}</td><td className="num">{o.games}</td><td className="num">{o.win}</td><td className="num">{o.draw}</td><td className="num">{o.loss}</td><td className="num">{o.accuracy?.toFixed(0) ?? '–'}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
      )}
    </div>
  )
}
