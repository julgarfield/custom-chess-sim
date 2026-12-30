import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorText } from '../api'
import { CoachCard, CoachSays } from '../components/Coach'
import { CoachChat } from '../components/CoachChat'
import { defaultEngine } from '../components/EngineSettingsForm'
import { EvalBar } from '../components/EvalBar'
import { Icon } from '../components/Icons'
import { BoardStage, MoveBoard, renderStandardPiece, uciArrow } from '../components/MoveBoard'
import { isSerious, MoveClassIcon } from '../components/MoveClassIcon'
import { MoveTable } from '../components/MoveTable'
import { parseUci } from '../lib/fen'
import { resultText } from '../lib/format'
import { useLiveGame } from '../lib/useLiveGame'
import { useApp } from '../store'
import type { Color, GameState, PlayerConfig } from '../types'

const LEVELS: { name: string; elo: number | null; note: string }[] = [
  { name: 'Beginner', elo: 600, note: 'Leaves pieces hanging' },
  { name: 'Novice', elo: 900, note: 'Knows the rules, misses tactics' },
  { name: 'Casual', elo: 1200, note: 'Punishes simple mistakes' },
  { name: 'Club player', elo: 1500, note: 'Solid, with gaps' },
  { name: 'Strong club', elo: 1800, note: 'Few free gifts' },
  { name: 'Expert', elo: 2100, note: 'Sees most tactics' },
  { name: 'Master', elo: 2400, note: 'Very hard to beat' },
  { name: 'Full strength', elo: null, note: 'No mercy' },
]

interface Prefs { level: number; side: 'white' | 'random' | 'black'; coach: boolean; evalBar: boolean }
const DEFAULTS: Prefs = { level: 2, side: 'white', coach: true, evalBar: false }

function loadPrefs(): Prefs {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem('tempo.play') ?? '{}') } } catch { return DEFAULTS }
}
const remember = (id: string | null) => {
  try { if (id) sessionStorage.setItem('tempo.game', id); else sessionStorage.removeItem('tempo.game') } catch { /* private mode */ }
}

function levelOf(g: GameState) {
  const e = g.white.kind === 'engine' ? g.white.engine : g.black.engine
  return LEVELS.find((l) => l.elo === (e.elo ?? null)) ?? LEVELS[LEVELS.length - 1]
}

export default function PlayPage() {
  const { toastError } = useApp()
  const { game, setGame, start, resume, leave } = useLiveGame()
  const [prefs, setPrefsState] = useState(loadPrefs)
  const [ready, setReady] = useState(false)
  const [fen, setFen] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [flipped, setFlipped] = useState(false)

  const setPrefs = (p: Partial<Prefs>) => setPrefsState((old) => {
    const n = { ...old, ...p }
    try { localStorage.setItem('tempo.play', JSON.stringify(n)) } catch { /* private mode */ }
    return n
  })

  useEffect(() => {
    let id: string | null = null
    try { id = sessionStorage.getItem('tempo.game') } catch { /* private mode */ }
    if (!id) { setReady(true); return }
    resume(id).catch(() => remember(null)).finally(() => setReady(true))
  }, [resume])

  const begin = async (side: Color, startFen?: string) => {
    setError(null)
    const engine = { ...defaultEngine(), elo: LEVELS[prefs.level].elo, movetimeMs: LEVELS[prefs.level].elo ? 400 : 1500 }
    const human: PlayerConfig = { kind: 'human', engine: defaultEngine() }
    const bot: PlayerConfig = { kind: 'engine', engine }
    try {
      const g = await start({
        white: side === 'white' ? human : bot, black: side === 'black' ? human : bot, fen: startFen || undefined,
        analysis: prefs.evalBar, review: prefs.coach,
      })
      remember(g.id)
      setFlipped(false)
    } catch (e) { setError(errorText(e)) }
  }
  const pickSide = (): Color => (prefs.side === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : prefs.side)

  if (!ready) return <div className="page" />
  if (game) {
    const side: Color = game.white.kind === 'human' ? 'white' : 'black'
    return (
      <Playing key={game.id} game={game} setGame={setGame} side={side} flipped={flipped} onFlip={() => setFlipped(!flipped)}
        onPrefs={async (p) => {
          setPrefs(p)
          try { setGame(await api.patchGame(game.id, { review: p.coach, analysis: p.evalBar })) } catch (e) { toastError(e) }
        }}
        onNew={() => { remember(null); leave() }}
        onRematch={() => begin(side === 'white' ? 'black' : 'white')} />
    )
  }

  return (
    <div className="page board-page">
      <BoardStage><MoveBoard fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1" orientation={prefs.side === 'black' ? 'black' : 'white'} /></BoardStage>
      <aside className="panel-side">
        <h1>Play</h1>
        <fieldset className="plain">
          <legend>Opponent</legend>
          <div className="levels">
            {LEVELS.map((l, i) => (
              <button key={l.name} className={`level ${prefs.level === i ? 'on' : ''}`} aria-pressed={prefs.level === i} onClick={() => setPrefs({ level: i })}>
                <span><b>{l.name}</b><span className="small muted">{l.note}</span></span>
                <span className="level-elo">{l.elo ? `~${l.elo}` : 'Max'}</span>
              </button>
            ))}
          </div>
        </fieldset>
        <fieldset className="plain">
          <legend>Your side</legend>
          <div className="seg wide">
            {(['white', 'random', 'black'] as const).map((s) => (
              <button key={s} className={prefs.side === s ? 'on' : ''} aria-pressed={prefs.side === s} onClick={() => setPrefs({ side: s })}>{s[0].toUpperCase() + s.slice(1)}</button>
            ))}
          </div>
        </fieldset>
        <Toggles prefs={prefs} onChange={setPrefs} />
        {error && <div className="banner error">{error}</div>}
        <button className="btn primary big" onClick={() => begin(pickSide())}>Start game</button>
        <details>
          <summary>Start from a position</summary>
          <form className="row nowrap" style={{ marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); begin(pickSide(), fen.trim()) }}>
            <input type="text" className="grow mono" placeholder="Paste a FEN" aria-label="FEN" value={fen} onChange={(e) => setFen(e.target.value)} />
            <button className="btn" disabled={!fen.trim()}>Start</button>
          </form>
        </details>
      </aside>
    </div>
  )
}

function Toggles({ prefs, onChange }: { prefs: Pick<Prefs, 'coach' | 'evalBar'>; onChange: (p: { coach: boolean; evalBar: boolean }) => void }) {
  return (
    <div className="stack tight">
      <label className="check"><input type="checkbox" checked={prefs.coach} onChange={(e) => onChange({ coach: e.target.checked, evalBar: prefs.evalBar })} />Coach comments on my moves</label>
      <label className="check"><input type="checkbox" checked={prefs.evalBar} onChange={(e) => onChange({ coach: prefs.coach, evalBar: e.target.checked })} />Show the evaluation bar</label>
    </div>
  )
}

function Playing({ game, setGame, side, flipped, onFlip, onPrefs, onNew, onRematch }: {
  game: GameState; setGame: (g: GameState) => void; side: Color; flipped: boolean; onFlip: () => void
  onPrefs: (p: { coach: boolean; evalBar: boolean }) => void; onNew: () => void; onRematch: () => void
}) {
  const { toastError } = useApp()
  const navigate = useNavigate()
  const [view, setView] = useState<number | null>(null)
  const [hint, setHint] = useState<{ fen: string; uci: string; stage: 1 | 2 } | null>(null)
  const [hinting, setHinting] = useState(false)
  const [resigning, setResigning] = useState(false)
  const [savedId, setSavedId] = useState<string | null>(null)
  const [showBetter, setShowBetter] = useState<number | null>(null)
  const saving = useRef(false)
  const [talking, setTalking] = useState(false)

  const n = game.moves.length
  const ply = view ?? n
  const live = ply === n
  const fen = ply === 0 ? game.startFen : game.moves[ply - 1].fen
  const orientation: Color = flipped ? (side === 'white' ? 'black' : 'white') : side
  const level = levelOf(game)
  const over = game.status.over
  const myTurn = !over && game.turn === side
  const legal = useMemo(() => (live && myTurn ? game.legalMoves : []), [game.legalMoves, live, myTurn])

  // finished games go to the review library by themselves
  useEffect(() => {
    if (!over) { setSavedId(null); return }
    if (!n || saving.current) return
    saving.current = true
    api.saveLiveGame(game.id, `${level.name} bot`).then((r) => setSavedId(r.id)).catch(toastError).finally(() => { saving.current = false })
  }, [over, game.id, n]) // eslint-disable-line react-hooks/exhaustive-deps

  const run = useCallback(async (p: Promise<GameState>) => {
    try { setGame(await p); setView(null) } catch (e) { toastError(e) }
  }, [setGame, toastError])

  const askHint = async () => {
    if (hint?.fen === game.fen) { setHint({ ...hint, stage: 2 }); return }
    setHinting(true)
    try {
      const e = await api.evaluate(game.fen)
      if (e.best) setHint({ fen: game.fen, uci: e.best, stage: 1 })
    } catch (e) { toastError(e) } finally { setHinting(false) }
  }
  const h = hint && hint.fen === fen && live && myTurn ? hint : null

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes((e.target as HTMLElement)?.tagName)) return
      if (e.key === 'ArrowLeft') setView(Math.max(0, ply - 1))
      else if (e.key === 'ArrowRight') setView(ply + 1 >= n ? null : ply + 1)
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [ply, n])

  // the coach talks about the last move the user made (or the one being looked at)
  const mine = game.moves.map((m, i) => ({ m, i })).filter(({ m, i }) => m.color === side && i < ply)
  const last = mine[mine.length - 1]
  const lc = last?.m.classification
  const shown = ply > 0 ? game.moves[ply - 1] : null
  const badge = shown?.classification && game.review ? { [parseUci(shown.uci)!.to]: <MoveClassIcon c={shown.classification} /> } : undefined

  const strip = (color: Color) => {
    const isBot = color !== side
    const caps = game.moves.slice(0, ply).filter((m) => m.color === color && m.captured).map((m) => m.captured!)
      .sort((a, b) => 'pnbrq'.indexOf(a.toLowerCase()) - 'pnbrq'.indexOf(b.toLowerCase()))
    return (
      <div className="strip">
        <b>{isBot ? `${level.name} bot` : 'You'}</b>
        {isBot && level.elo && <span className="muted">~{level.elo}</span>}
        <span className="caps">{caps.map((c, i) => <span key={i}>{renderStandardPiece(c, 'cap-img')}</span>)}</span>
        {isBot && game.thinking && <span className="muted small right">Thinking…</span>}
      </div>
    )
  }

  const won = game.status.winner === side
  return (
    <div className="page board-page">
      <BoardStage top={strip(orientation === 'white' ? 'black' : 'white')} bottom={strip(orientation)}
        bar={game.analysis ? <EvalBar score={live ? game.eval?.score ?? shown?.eval : shown?.eval} orientation={orientation} /> : undefined}>
        <MoveBoard fen={fen} legal={legal} orientation={orientation} lastMove={shown?.uci} check={live && game.status.check} badges={badge}
          onMove={(u) => run(api.move(game.id, u))}
          marks={h ? [parseUci(h.uci)!.from] : undefined} arrows={h?.stage === 2 ? uciArrow(h.uci) : undefined} />
      </BoardStage>
      <aside className="panel-side">
        {game.error && <div className="banner error">{game.error} <button className="btn small" onClick={() => run(api.patchGame(game.id, { paused: false }))}>Resume</button></div>}
        {over ? (
          <CoachSays title={game.status.winner ? (won ? 'You won!' : 'You lost this one.') : 'A draw.'} tone={won ? 'good' : undefined}>
            <p>{resultText({ result: game.status.result, reason: game.status.reason })}. {won ? 'See what else was possible.' : 'The review shows where it turned.'}</p>
            <button className="btn primary big" disabled={!savedId} onClick={() => navigate(`/review/${savedId}`)}>Review this game</button>
            <div className="row">
              <button className="btn grow" onClick={onRematch}>Rematch</button>
              <button className="btn grow" onClick={onNew}>New opponent</button>
            </div>
          </CoachSays>
        ) : h ? (
          <CoachSays title="Hint">
            <p>{h.stage === 1 ? 'Look at what the highlighted piece can do.' : 'This is the move I would play.'}</p>
          </CoachSays>
        ) : game.review ? (
          last ? (lc ? (
            <CoachCard c={lc} hideBetter={showBetter !== last.i}>
              {live && isSerious(lc.label) && (
                <div className="row">
                  <button className="btn" onClick={() => run(api.gameAction(game.id, 'undo'))} disabled={!myTurn}>Take it back</button>
                  {lc.coach?.better && showBetter !== last.i && <button className="btn ghost" onClick={() => setShowBetter(last.i)}>Show a better move</button>}
                </div>
              )}
            </CoachCard>
          ) : <CoachSays><p className="muted">Looking at {last.m.san}…</p></CoachSays>)
            : <CoachSays title="Good luck."><p>{side === 'white' ? 'Make your first move.' : 'White starts.'} I'll comment on each move you make.</p></CoachSays>
        ) : null}

        {talking ? (
          <>
            <div className="talk-about"><b>Coach</b><button className="btn ghost small right" onClick={() => setTalking(false)}>Back to the moves</button></div>
            <CoachChat about={{ kind: 'play', id: game.id, ply }} starters={over
              ? [{ label: 'What decided this game?', send: 'What decided this game?' }, { label: 'My plan was…', draft: 'My plan was ' }]
              : [{ label: 'My plan is…', draft: 'My plan is ' }, { label: 'What should I look at?', send: "What should I be looking at here? Don't tell me the move." },
                ...(last ? [{ label: `Why I played ${last.m.san}`, draft: `I played ${last.m.san} because ` }] : [])]} />
          </>
        ) : <MoveTable moves={game.moves.map((m) => ({ san: m.san, label: game.review ? m.classification?.label : null }))} startFen={game.startFen}
          current={ply} onSelect={(p) => setView(p >= n ? null : p)} quiet />}
        {!talking && <button className="btn" onClick={() => setTalking(true)}><Icon name="chat" size={17} /> Talk to the coach</button>}

        {!over && (
          <div className="row">
            <button className="btn grow" onClick={askHint} disabled={!myTurn || !live || hinting || h?.stage === 2}>{hinting ? 'Looking…' : h ? 'Show the move' : 'Hint'}</button>
            <button className="btn grow" onClick={() => run(api.gameAction(game.id, 'undo'))} disabled={!mine.length || !myTurn}>Take back</button>
            <button className="btn icon" onClick={onFlip} aria-label="Flip board" title="Flip board"><Icon name="flip" size={17} /></button>
          </div>
        )}
        {!over && !talking && <Toggles prefs={{ coach: game.review, evalBar: game.analysis }} onChange={onPrefs} />}
        {!over && !talking && (resigning ? (
          <div className="row"><span className="grow">Resign this game?</span>
            <button className="btn danger" onClick={() => { setResigning(false); run(api.gameAction(game.id, 'resign')) }}>Resign</button>
            <button className="btn ghost" onClick={() => setResigning(false)}>Keep playing</button></div>
        ) : n > 0 ? <button className="btn ghost" onClick={() => setResigning(true)}>Resign</button>
          : <button className="btn ghost" onClick={onNew}>Change opponent</button>)}
      </aside>
    </div>
  )
}
