import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError, errorText } from '../api'
import { BranchPanel } from '../components/BranchPanel'
import { CoachCard, CoachSays } from '../components/Coach'
import { CoachExplain } from '../components/CoachExplain'
import { CoachChat, type Starter } from '../components/CoachChat'
import { EvalBar } from '../components/EvalBar'
import { EvalGraph } from '../components/EvalGraph'
import { Icon } from '../components/Icons'
import { BLUE, BoardStage, GREEN, MoveBoard, renderStandardPiece, uciArrow } from '../components/MoveBoard'
import { CLASS_META, CLASS_ORDER, isBad, isSerious, MoveClassIcon } from '../components/MoveClassIcon'
import { MoveTable } from '../components/MoveTable'
import { captured } from '../lib/captured'
import { formatScore, parseUci } from '../lib/fen'
import { plural, resultText, shortDate, timeControl } from '../lib/format'
import { useExplorer } from '../lib/useExplorer'
import { useApp } from '../store'
import type { About, Color, FullGame, Judgement } from '../types'

export default function ReviewPage() {
  const { id = '' } = useParams()
  const [game, setGame] = useState<FullGame | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => api.libraryGame(id).then(setGame), [id])
  useEffect(() => {
    setGame(null); setError(null)
    load().catch((e) => setError(e instanceof ApiError && e.status === 404 ? 'This game is no longer in your library.' : errorText(e)))
  }, [load])
  const pending = game && ['queued', 'running'].includes(game.analysisState)
  useEffect(() => {
    if (!pending) return
    const t = setInterval(() => { load().catch(() => { /* keep trying */ }) }, 800)
    return () => clearInterval(t)
  }, [pending, load])

  if (error) return <div className="page narrow"><p>{error}</p><Link className="btn" to="/review">All games</Link></div>
  if (!game) return <div className="page" />
  return <Review key={game.id} game={game} setGame={setGame} />
}

function Review({ game, setGame }: { game: FullGame; setGame: (g: FullGame) => void }) {
  const { toast, toastError } = useApp()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const a = game.analysis
  const n = game.moves.length
  const [ply, setPlyRaw] = useState(() => Math.max(0, Math.min(n, +(params.get('ply') ?? 0) || 0)))
  const [tab, setTab] = useState<'report' | 'moves' | 'coach'>(params.get('coach') ? 'coach' : params.get('ply') ? 'moves' : 'report')
  const [side, setSide] = useState<Color>(game.userColor ?? 'white')
  const [retry, setRetry] = useState<{ tried?: { uci: string; after: string; j: Judgement | null } } | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const gameFen = ply === 0 ? game.startFen : game.moves[ply - 1].fen
  const beforeFen = ply <= 1 ? game.startFen : game.moves[ply - 2].fen
  const [showBest, setShowBest] = useState(() => localStorage.getItem('review.best') === '1')
  const x = useExplorer(gameFen, showBest)
  const move = ply > 0 ? game.moves[ply - 1] : null
  const c = ply > 0 && a ? a.moves[ply - 1] : null
  const firstWhite = game.startFen.split(' ')[1] === 'w'
  const colorAt = (p: number): Color => (((p - 1) % 2 === 0) === firstWhite ? 'white' : 'black')

  const setPly = useCallback((p: number) => { setRetry(null); setPlyRaw(Math.max(0, Math.min(n, p))) }, [n])

  // positions worth stopping at: the user's (or both sides') real mistakes and best moments
  const key = useMemo(() => (a ? a.moves.flatMap((m, i) => {
    const mine = !game.userColor || colorAt(i + 1) === game.userColor
    return mine && (isSerious(m.label) || m.label === 'brilliant' || m.label === 'great') ? [i + 1] : []
  }) : []), [a, game.userColor]) // eslint-disable-line react-hooks/exhaustive-deps
  const nextKey = key.find((p) => p > ply)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as HTMLElement)?.tagName)) return
      const d = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0
      if (!d) return
      e.preventDefault()
      if (x.branch) { if (d < 0 && x.branch.at === 0) x.reset(); else x.go(x.branch.at + d) }
      else { setTab((t) => (t === 'coach' ? t : 'moves')); setPly(ply + d) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [ply, setPly, x])

  // legal moves for the "try again" position
  const [retryLegal, setRetryLegal] = useState<{ fen: string; legal: string[]; check: boolean } | null>(null)
  useEffect(() => {
    if (!retry) return
    let on = true
    api.position(beforeFen).then((p) => { if (on) setRetryLegal(p) }).catch(toastError)
    return () => { on = false }
  }, [!!retry, beforeFen, toastError]) // eslint-disable-line react-hooks/exhaustive-deps
  const attempt = async (uci: string) => {
    try {
      const { fen: after } = await api.position(beforeFen, uci)
      setRetry({ tried: { uci, after, j: null } })
      const j = await api.judge(beforeFen, uci)
      setRetry((r) => (r?.tried?.uci === uci ? { tried: { uci, after, j } } : r))
    }
    catch (e) { toastError(e); setRetry({}) }
  }

  const tried = retry?.tried
  const board = retry
    ? { fen: tried?.after ?? beforeFen, legal: !tried && retryLegal?.fen === beforeFen ? retryLegal.legal : [], check: !tried && (retryLegal?.check ?? false),
      last: tried?.uci ?? (ply > 1 ? game.moves[ply - 2].uci : null), arrows: [],
      badges: tried?.j ? { [parseUci(tried.uci)!.to]: <MoveClassIcon c={tried.j} /> } : undefined }
    : x.branch
      ? { fen: x.fen, legal: x.position?.legal ?? [], check: x.position?.check ?? false, last: x.step?.uci ?? null, arrows: [],
        badges: x.verdict && x.step ? { [parseUci(x.step.uci!)!.to]: <MoveClassIcon c={x.verdict} /> } : undefined }
      : { fen: gameFen, legal: x.position?.legal ?? [], check: x.position?.check ?? false, last: move?.uci ?? null,
        arrows: c && isBad(c.label) ? uciArrow(c.best, GREEN) : [],
        badges: c && move ? { [parseUci(move.uci)!.to]: <MoveClassIcon c={c} /> } : undefined }
  // the engine's choice in the position on the board; hidden while the user is looking for a better move
  const best = showBest && !retry ? x.evaluation : null
  if (best) board.arrows = [...board.arrows, ...uciArrow(best.best, BLUE)]
  const score = x.branch ? x.evaluation?.score : a ? a.scores[retry ? ply - 1 : ply] : null

  const strip = (color: Color) => (
    <div className="strip">
      <b>{game[color]}</b>
      <span className="muted">{(color === 'white' ? game.whiteElo : game.blackElo) ?? ''}</span>
      {game.userColor === color && game[color] !== 'You' && <span className="tag">You</span>}
      {(() => {
        for (let i = ply - 1; i >= 0; i--) if (colorAt(i + 1) === color && game.moves[i].clock != null) return <span className="clock right">{clock(game.moves[i].clock!)}</span>
        return null
      })()}
    </div>
  )

  const taken = useMemo(() => {
    const fens = [game.startFen, ...game.moves.map((m) => m.fen)]
    if (retry) return captured([...fens.slice(0, ply), ...(retry.tried ? [retry.tried.after] : [])])
    if (!x.branch) return captured(fens.slice(0, ply + 1))
    const from = x.branch.baseFen === gameFen ? ply + 1 : ply // an engine line starts before the move it replaces
    return captured([...fens.slice(0, from), ...x.branch.steps.slice(0, x.branch.at).map((s) => s.fen)])
  }, [game, ply, gameFen, retry, x.branch])
  const other: Color = side === 'white' ? 'black' : 'white'
  const takenBy = (color: Color) => {
    const lead = color === 'white' ? taken.lead : -taken.lead
    const names = taken[color].map((p) => PIECE[p.toLowerCase()]).join(', ')
    return (
      <span className="taken-side" role="img" aria-label={`Taken by ${game[color]}: ${names || 'nothing'}${lead > 0 ? `, ${lead} ahead` : ''}`} title={`Taken by ${game[color]}`}>
        <span className="caps">{taken[color].map((p, i) => <span key={i} className={i && taken[color][i - 1] !== p ? 'gap' : ''}>{renderStandardPiece(p, 'cap-img')}</span>)}</span>
        {lead > 0 && <span className="small muted">+{lead}</span>}
      </span>
    )
  }

  const chooseSide = async (u: Color) => {
    try { setGame(await api.setSide(game.id, u)); setSide(u) } catch (e) { toastError(e) }
  }
  const mistakes = game.trainingPlies.length

  // what the coach is asked about: the move shown, or the last one tried on the board
  const line = tried ? [tried.uci] : x.branch && x.branch.at > 0 ? x.branch.steps.slice(0, x.branch.at).map((s) => s.uci!) : []
  const about: About = { kind: 'review', id: game.id, ply, ...(line.length ? { baseFen: tried ? beforeFen : x.branch!.baseFen, line } : {}) }
  const f = beforeFen.split(' ')
  const explainThis = tried ? `Explain the move I just tried here, ${line[0]}. Is it good, and why?`
    : line.length ? `Explain ${x.step!.san}, the last move of the line on the board. What does it do, and is it good?`
      : move ? `Explain ${f[5]}${f[1] === 'w' ? '.' : '...'}${move.san}. What does it do, and what was better, if anything?` : null
  const own = !!move && (!game.userColor || colorAt(ply) === game.userColor)
  const starters: Starter[] = line.length ? [{ label: 'Is this better?', send: 'Is this better than what happened in the game? Why?' }, { label: 'My idea here', draft: 'My idea here is ' }]
    : !move ? [{ label: 'What decided this game?', send: 'What decided this game, and what is the one thing I should learn from it?' }, { label: 'My plan was…', draft: 'My plan in this game was ' }]
      : own ? [{ label: 'What I was thinking', draft: `I played ${move.san} because ` },
        c && isBad(c.label) ? { label: "What's wrong with it?", send: `What's wrong with ${move.san}?` } : { label: 'Was this a good move?', send: `What was good or bad about ${move.san}?` },
        { label: 'What should I look for?', send: 'What should I have been looking for in this position before I moved?' }]
        : [{ label: "What's the idea?", send: `What is the idea behind ${move.san}?` }, { label: 'How should I answer it?', send: `How should I think about answering ${move.san}?` }]

  return (
    <div className="page board-page">
      <BoardStage top={strip(side === 'white' ? 'black' : 'white')} bottom={<>{strip(side)}<div className="taken">{takenBy(side)}{takenBy(other)}</div></>} bar={<EvalBar score={score} orientation={side} />}>
        <MoveBoard fen={board.fen} legal={board.legal} orientation={side} lastMove={board.last} check={board.check} arrows={board.arrows}
          badges={board.badges} onMove={retry ? attempt : x.play} />
      </BoardStage>

      <aside className="panel-side">
        <div className="review-head">
          <div className="spread"><span className="clip"><b>{game.opening?.name ?? 'Game review'}</b></span>
            <div className="seg">
              <button className={tab === 'report' ? 'on' : ''} aria-pressed={tab === 'report'} onClick={() => { setTab('report'); setRetry(null); x.reset() }}>Report</button>
              <button className={tab === 'moves' ? 'on' : ''} aria-pressed={tab === 'moves'} onClick={() => setTab('moves')}>Moves</button>
              <button className={tab === 'coach' ? 'on' : ''} aria-pressed={tab === 'coach'} onClick={() => setTab('coach')}>Coach</button>
            </div>
          </div>
          <span className="small muted">{[resultText(game), shortDate(game.playedAt), timeControl(game.timeControl)].filter(Boolean).join(' · ')}</span>
        </div>

        {!a && (
          game.analysisState === 'error' || game.analysisState === 'none'
            ? <div className={`banner ${game.analysisState === 'error' ? 'error' : 'info'}`}>{game.analysisError ? `The review stopped: ${game.analysisError}` : 'This game has no review yet.'}{' '}
              <button className="btn small" onClick={async () => { try { await api.analyseGame(game.id); setGame(await api.libraryGame(game.id)) } catch (e) { toastError(e) } }}>Review now</button></div>
            : <CoachSays title={game.progress?.ahead ? `Waiting for ${plural(game.progress.ahead, 'other game')}` : 'Reviewing your game…'}>
              <div className="bar"><div style={{ width: `${game.progress?.total ? (game.progress.done / game.progress.total) * 100 : 0}%` }} /></div>
              {!!game.progress?.ahead && <button className="btn" onClick={() => api.analyseGame(game.id).catch(toastError)}>Review this one next</button>}
              <p className="small muted">You can step through the moves while you wait.</p>
            </CoachSays>
        )}
        {a && !game.userColor && (
          <div className="banner info">Which side were you? This picks the mistakes you train on.
            <div className="row" style={{ marginTop: 8 }}>{(['white', 'black'] as Color[]).map((u) => <button key={u} className="btn small" onClick={() => chooseSide(u)}>{game[u]} ({u})</button>)}</div>
          </div>
        )}

        {a && tab === 'report' && <Report game={game} />}
        {a && tab !== 'coach' && <EvalGraph wins={a.wins} scores={a.scores} moves={a.moves} current={ply} onSelect={(p) => { setTab('moves'); x.reset(); setPly(p) }} />}

        {tab === 'coach' ? (
          <>
            <div className="talk-about">
              {tried?.j ? <><MoveClassIcon c={tried.j} size={22} /><b>Your new try</b></>
                : x.branch ? <><b>{x.step?.san ?? 'Start of the line'}</b><span className="muted">tried on the board</span><button className="btn ghost small right" onClick={x.reset}>Back to the game</button></>
                  : move ? <>{c && <MoveClassIcon c={c} size={22} />}<b>{move.san}</b>{c && <span className="muted">{CLASS_META[c.label].name}</span>}</> : <b>The whole game</b>}
            </div>
            <CoachChat about={about} starters={starters} />
          </>
        ) : tab === 'report' && a ? (
          <div className="stack">
            <button className="btn primary big" onClick={() => { setTab('moves'); setPly(nextKey ?? 1) }}>
              {key.length ? `Go through ${plural(key.length, 'key moment')}` : 'Go through the moves'}
            </button>
            {mistakes > 0 && <Link className="btn big" to={`/train/mistakes?game=${game.id}`}>Practice your {plural(mistakes, 'mistake')}</Link>}
            <div className="row small-actions">
              <button className="btn ghost small" onClick={async () => { try { await navigator.clipboard.writeText(await api.libraryPgn(game.id)); toast('PGN copied', 'ok') } catch (e) { toastError(e) } }}>Copy PGN</button>
              {game.url && <a className="btn ghost small" href={game.url} target="_blank" rel="noreferrer">Original game</a>}
              {game.userColor && <button className="btn ghost small" onClick={() => chooseSide(game.userColor === 'white' ? 'black' : 'white')}>I played {game.userColor === 'white' ? 'Black' : 'White'}</button>}
              {confirmDelete
                ? <><button className="btn danger small" onClick={async () => { try { await api.deleteGame(game.id); navigate('/review') } catch (e) { toastError(e) } }}>Delete game and its puzzles</button>
                  <button className="btn ghost small" onClick={() => setConfirmDelete(false)}>Cancel</button></>
                : <button className="btn ghost small" onClick={() => setConfirmDelete(true)}>Delete</button>}
            </div>
          </div>
        ) : (
          <>
            {retry ? (
              <CoachSays title={!tried ? 'Your move' : tried.j ? (tried.j.correct ? 'That works!' : 'Not quite') : 'Checking…'} tone={tried?.j ? (tried.j.correct ? 'good' : 'bad') : undefined}>
                <p>{!tried ? `You played ${move!.san} here. Find something better.` : tried.j ? tried.j.coach.text : <span className="muted">Looking at your move.</span>}</p>
                <div className="row">
                  {tried?.j && !tried.j.correct && <button className="btn" onClick={() => setRetry({})}>Try again</button>}
                  <button className="btn ghost" onClick={() => setRetry(null)}>{tried?.j?.correct ? 'Done' : 'Show the answer'}</button>
                </div>
              </CoachSays>
            ) : x.branch ? <BranchPanel x={x} onBack={x.reset} backLabel="Back to the game" />
              : c ? (
                <CoachCard c={c}>
                  {isBad(c.label) && (
                    <div className="row">
                      <button className="btn" onClick={() => setRetry({})}>Try again</button>
                      {c.pv.length > 0 && <button className="btn" onClick={() => x.load(beforeFen, c.pv)}>Show the better line</button>}
                      {own && <button className="btn" onClick={() => setTab('coach')}>Talk it through</button>}
                    </div>
                  )}
                </CoachCard>
              ) : a ? <CoachSays><p>Step through with the arrow keys. Play a move on the board at any point to see what I think of it.</p></CoachSays> : null}
            {a && explainThis && (!retry || tried?.j) && <CoachExplain about={about} question={explainThis} onReply={() => setTab('coach')} />}
            <MoveTable moves={game.moves.map((m, i) => ({ san: m.san, label: a?.moves[i].label }))} startFen={game.startFen} current={ply} onSelect={(p) => { x.reset(); setPly(p) }} quiet />
          </>
        )}
        <div className="review-foot">
        <div className="best">
          <label className="check"><input type="checkbox" checked={showBest} onChange={(e) => { setShowBest(e.target.checked); localStorage.setItem('review.best', e.target.checked ? '1' : '0') }} />Show the engine's best move</label>
          {showBest && (
            <span className="small muted best-line" aria-live="polite">
              {retry ? 'Hidden while you look for a better move' : x.position?.over ? 'The game is over here'
                : best ? <><i className="best-key" /><b>{best.line[0]}</b> <span>{formatScore(score ?? best.score)}</span> {best.line.slice(1, 6).join(' ')}</> : 'Thinking…'}
            </span>
          )}
        </div>
        <div className="nav-row">
          <button className="btn icon" aria-label="First position" onClick={() => { x.reset(); setPly(0) }}><Icon name="first" size={18} /></button>
          <button className="btn icon" aria-label="Previous move" onClick={() => (x.branch ? x.go(x.branch.at - 1) : setPly(ply - 1))}><Icon name="prev" size={18} /></button>
          <button className="btn icon" aria-label="Next move" onClick={() => (x.branch ? x.go(x.branch.at + 1) : setPly(ply + 1))}><Icon name="next" size={18} /></button>
          <button className="btn icon" aria-label="Last position" onClick={() => { x.reset(); setPly(n) }}><Icon name="last" size={18} /></button>
          <button className="btn icon" aria-label="Flip board" onClick={() => setSide(side === 'white' ? 'black' : 'white')}><Icon name="flip" size={18} /></button>
          {tab !== 'report' && a && <button className="btn grow" disabled={!nextKey} onClick={() => { x.reset(); setPly(nextKey!) }}>Next key moment</button>}
        </div>
        </div>
      </aside>
    </div>
  )
}

const PIECE: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen' }

function clock(s: number): string {
  const m = Math.floor(s / 60), h = Math.floor(m / 60)
  const ss = String(Math.floor(s % 60)).padStart(2, '0')
  return h ? `${h}:${String(m % 60).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

function Report({ game }: { game: FullGame }) {
  const a = game.analysis!
  const sides: Color[] = ['white', 'black']
  const phases = ['opening', 'middlegame', 'endgame'].filter((p) => sides.some((s) => a.phases[s][p] != null))
  const rows = CLASS_ORDER.filter((l) => l !== 'forced' && sides.some((s) => a.counts[s][l]))
  return (
    <table className="report">
      <thead><tr><th /><th scope="col" className="clip">{game.white}</th><th scope="col" className="clip">{game.black}</th></tr></thead>
      <tbody>
        <tr className="report-acc"><th scope="row">Accuracy</th>{sides.map((s) => <td key={s}><span className={`acc ${s}`}>{a.accuracy[s]?.toFixed(1) ?? '–'}</span></td>)}</tr>
        {phases.map((p) => <tr key={p}><th scope="row" className="muted">{p[0].toUpperCase() + p.slice(1)}</th>{sides.map((s) => <td key={s}>{a.phases[s][p]?.toFixed(0) ?? '–'}</td>)}</tr>)}
        {rows.map((l, i) => (
          <tr key={l} className={i === 0 ? 'report-rule' : ''}><th scope="row"><MoveClassIcon c={{ label: l }} size={18} /> {CLASS_META[l].name}</th>
            {sides.map((s) => <td key={s} className={a.counts[s][l] ? '' : 'muted'}>{a.counts[s][l]}</td>)}</tr>
        ))}
      </tbody>
    </table>
  )
}
