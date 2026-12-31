import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { GameRow } from '../components/GameRow'
import { ImportForm } from '../components/ImportForm'
import { ImportNew } from '../components/ImportNew'
import { plural } from '../lib/format'
import { useLibrary } from '../lib/useLibrary'
import { useApp } from '../store'
import type { Insights, Profile, TrainingHome } from '../types'

export default function HomePage() {
  const { toastError } = useApp()
  const { games, reload } = useLibrary()
  const [training, setTraining] = useState<TrainingHome | null>(null)
  const [insights, setInsights] = useState<Insights | null>(null)
  const [profile, setProfile] = useState<Profile | null>(null)
  const reviewed = games?.filter((g) => g.analysisState === 'done').length ?? 0

  useEffect(() => {
    api.training().then(setTraining).catch(toastError)
    api.insights().then(setInsights).catch(toastError)
  }, [reviewed, toastError])
  const loadProfile = useCallback(() => api.profile().then(setProfile).catch(toastError), [toastError])
  useEffect(() => { void loadProfile() }, [loadProfile])

  if (!games || !training) return <div className="page narrow" />
  const s = training.stats
  const focus = insights?.themes.find((t) => t.practice) ?? insights?.themes[0]
  const latest = games.find((g) => g.analysisState === 'done' && g.userColor)

  if (games.length === 0) {
    return (
      <div className="page narrow">
        <h1 className="hero">Get better from your own games.</h1>
        <p className="lead">Bring in games you've already played, or play one here. Each one is reviewed move by move, and your mistakes become puzzles.</p>
        <div className="two">
          <section className="card">
            <h2>Import your games</h2>
            <ImportForm onDone={reload} />
          </section>
          <section className="card">
            <h2>Play a game</h2>
            <p className="muted">Pick an opponent at your level, with a coach commenting on your moves if you want one.</p>
            <Link to="/play" className="btn primary big">Choose an opponent</Link>
            <h2 style={{ marginTop: 28 }}>Start training</h2>
            <p className="muted">Tactics, openings and endgames are ready now, no games needed.</p>
            <Link to="/train" className="btn big">Go to training</Link>
          </section>
        </div>
      </div>
    )
  }

  const goalPct = Math.min(100, (s.today / training.dailyGoal) * 100)
  return (
    <div className="page narrow">
      <ImportNew title={profile?.name ? `Hi ${profile.name}.` : 'Welcome back.'} profile={profile}
        onDone={async () => { await Promise.all([reload(), loadProfile()]) }} />
      <section className="today">
        <div className="today-goal">
          <div className="spread"><b>Today's training</b><span className="muted">{s.today} of {training.dailyGoal}</span></div>
          <div className="bar"><div style={{ width: `${goalPct}%` }} /></div>
          <span className="small muted">
            {s.streak > 0 ? `${plural(s.streak, 'day')} in a row` : 'Solve one position to start a streak'}
          </span>
        </div>
        <Link className="btn primary big" to={s.due ? '/train/mistakes' : `/train/tactics/${focus?.practice ?? 'mix'}`}>
          {s.due ? 'Practice your mistakes' : 'Practice tactics'}
        </Link>
      </section>

      <div className="two">
        {focus ? (
          <section className="card">
            <h3>Work on this</h3>
            <h2 className="big-title">{focus.name}</h2>
            <p>{focus.advice}</p>
            <p className="muted small">Behind {plural(focus.count, 'mistake')} in your {plural(insights!.analysed, 'reviewed game')}.</p>
            <div className="row">
              {focus.practice && <Link className="btn" to={`/train/tactics/${focus.practice}`}>Practice it</Link>}
              <Link className="btn ghost" to={`/train/mistakes?theme=${focus.id}`}>See your positions</Link>
            </div>
          </section>
        ) : (
          <section className="card">
            <h3>Work on this</h3>
            <p className="muted">Once a few of your games are reviewed, the pattern behind most of your mistakes shows up here.
              {insights && insights.unassigned > 0 && ' Tell us which side you played by opening a game.'}</p>
          </section>
        )}
        <section className="card">
          <h3>Next</h3>
          {latest && (
            <>
              <h2 className="big-title">Review your last game</h2>
              <p>Against {latest.userColor === 'white' ? latest.black : latest.white}
                {latest.accuracy?.[latest.userColor!] != null && <>, with {latest.accuracy[latest.userColor!]!.toFixed(0)} accuracy</>}.</p>
            </>
          )}
          {!latest && <h2 className="big-title">Play a game</h2>}
          <div className="row" style={{ marginTop: 'auto' }}>
            {latest && <Link className="btn" to={`/review/${latest.id}`}>Open review</Link>}
            <Link className={latest ? 'btn ghost' : 'btn'} to="/play">Play a new game</Link>
          </div>
        </section>
      </div>

      <section>
        <div className="spread section-head"><h2>Recent games</h2><Link to="/review">All games</Link></div>
        <div className="list">{games.slice(0, 5).map((g) => <GameRow key={g.id} g={g} />)}</div>
      </section>
    </div>
  )
}
