import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, errorText } from '../api'
import { CoachSays } from '../components/Coach'
import { defaultEngine } from '../components/EngineSettingsForm'
import { BoardStage, MoveBoard, uciArrow } from '../components/MoveBoard'
import { MoveTable } from '../components/MoveTable'
import { useLiveGame } from '../lib/useLiveGame'
import { useApp } from '../store'
import type { Drill } from '../types'

const HOLD_MOVES = 20 // surviving this long counts as holding the draw

export default function EndgamePage() {
  const { id = '' } = useParams()
  const { toastError } = useApp()
  const { game, setGame, start } = useLiveGame()
  const [drill, setDrill] = useState<Drill | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [hint, setHint] = useState<{ fen: string; uci: string } | null>(null)
  const sent = useRef<string | null>(null)

  useEffect(() => {
    api.training().then((t) => {
      const d = t.endgames.find((e) => e.id === id)
      if (d) setDrill(d); else setError('There is no such exercise.')
    }).catch((e) => setError(errorText(e)))
  }, [id])

  const begin = useCallback(async (d: Drill) => {
    const human = { kind: 'human' as const, engine: defaultEngine() }
    const bot = { kind: 'engine' as const, engine: { ...defaultEngine(), movetimeMs: 700 } }
    try {
      await start({ fen: d.fen, white: d.side === 'white' ? human : bot, black: d.side === 'black' ? human : bot, analysis: false })
      setHint(null)
    } catch (e) { setError(errorText(e)) }
  }, [start])
  const begun = useRef<string | null>(null)
  useEffect(() => { if (drill && begun.current !== drill.id) { begun.current = drill.id; begin(drill) } }, [drill, begin])

  const mine = game && drill ? game.moves.filter((m) => m.color === drill.side).length : 0
  const over = !!game?.status.over
  const held = !!drill && drill.goal === 'draw' && !over && mine >= HOLD_MOVES
  const finished = over || held
  const success = !!drill && !!game && finished && (held || (drill.goal === 'win' ? game.status.winner === drill.side : game.status.winner === null))
  useEffect(() => {
    if (!finished || !game || !drill || sent.current === game.id) return
    sent.current = game.id
    api.logTraining('endgame', drill.id, success).catch(toastError)
  }, [finished, success, game, drill, toastError])

  const legal = useMemo(() => (game && drill && !finished && game.turn === drill.side ? game.legalMoves : []), [game?.legalMoves, game?.turn, drill, finished]) // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <div className="page narrow"><p>{error}</p><Link className="btn" to="/train">Back to training</Link></div>
  if (!drill || !game) return <div className="page" />
  const run = async (p: Promise<typeof game>) => { try { setGame(await p) } catch (e) { toastError(e) } }
  return (
    <div className="page board-page">
      <BoardStage>
        <MoveBoard fen={game.fen} legal={legal} orientation={drill.side} onMove={(u) => run(api.move(game.id, u))} check={game.status.check}
          lastMove={game.moves[game.moves.length - 1]?.uci} arrows={hint?.fen === game.fen ? uciArrow(hint.uci) : []} />
      </BoardStage>
      <aside className="panel-side">
        <div><h1>{drill.name}</h1><p className="muted" style={{ margin: '4px 0 0' }}>{drill.summary}</p></div>
        {finished ? (
          <CoachSays title={success ? 'Well done.' : 'That slipped away.'} tone={success ? 'good' : 'bad'}>
            <p>{held ? `You held for ${HOLD_MOVES} moves. That counts as a draw.` : success ? `${drill.goal === 'win' ? 'Checkmate' : `Drawn by ${game.status.reason}`} in ${mine} moves.`
              : drill.goal === 'win' ? `The game ended in ${game.status.winner ? 'a loss' : `a draw by ${game.status.reason}`}. It was winning from the start.` : 'White broke through. The position can be held.'}</p>
            <button className="btn primary" onClick={() => begin(drill)}>{success ? 'Play it again' : 'Try again'}</button>
          </CoachSays>
        ) : (
          <CoachSays title={drill.goal === 'win' ? 'Win this position' : 'Hold the draw'}>
            <ul>{drill.tips.map((t) => <li key={t}>{t}</li>)}</ul>
          </CoachSays>
        )}
        {game.error && <div className="banner error">{game.error}</div>}
        <MoveTable moves={game.moves} startFen={game.startFen} current={game.moves.length} onSelect={() => { /* drills run forward; use Take back */ }} />
        <div className="row">
          {!finished && <button className="btn grow" disabled={!legal.length} onClick={async () => {
            try { const e = await api.evaluate(game.fen); if (e.best) setHint({ fen: game.fen, uci: e.best }) } catch (err) { toastError(err) }
          }}>Hint</button>}
          <button className="btn grow" disabled={!mine || game.thinking} onClick={() => run(api.gameAction(game.id, 'undo'))}>Take back</button>
          {!finished && <button className="btn grow" onClick={() => begin(drill)}>Restart</button>}
        </div>
        <Link className="small" to="/train">All endgames</Link>
      </aside>
    </div>
  )
}
