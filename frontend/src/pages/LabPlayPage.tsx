import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, errorText, gameSocketUrl } from '../api'
import { Board } from '../components/Board'
import { defaultEngine, EngineSettingsForm } from '../components/EngineSettingsForm'
import { EvalBar } from '../components/EvalBar'
import { CLASS_META, CLASS_ORDER, MoveClassIcon } from '../components/MoveClassIcon'
import { PieceImage } from '../components/PieceImage'
import { formatScore, groupMoves, parseFen, parseUci } from '../lib/fen'
import { useApp } from '../store'
import type { Color, GameState, PieceDef, PlayerConfig, VariantSpec } from '../types'

type Mode = 'white' | 'black' | 'pvp' | 'eve'

function playersFor(mode: Mode, w: PlayerConfig['engine'], b: PlayerConfig['engine']): { white: PlayerConfig; black: PlayerConfig } {
  return {
    white: { kind: mode === 'black' || mode === 'eve' ? 'engine' : 'human', engine: w },
    black: { kind: mode === 'white' || mode === 'eve' ? 'engine' : 'human', engine: b },
  }
}

export default function LabPlayPage() {
  const { setup, toastError, toast } = useApp()
  const [game, setGame] = useState<GameState | null>(null)
  const [variants, setVariants] = useState<VariantSpec[]>([])
  const [source, setSource] = useState<string>('__setup__')
  const [mode, setMode] = useState<Mode>('white')
  const [engW, setEngW] = useState(defaultEngine())
  const [engB, setEngB] = useState(defaultEngine())
  const [orientation, setOrientation] = useState<Color>('white')
  const [viewPly, setViewPly] = useState<number | null>(null)
  const [promo, setPromo] = useState<{ moves: string[]; color: Color } | null>(null)
  const [fenInput, setFenInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [reviewPref, setReviewPref] = useState<boolean>(() => {
    try { return localStorage.getItem('chesslab.review') === '1' } catch { return false }
  })
  const [setupError, setSetupError] = useState<string | null>(null)
  const wsRef = useRef<WebSocket | null>(null)

  useEffect(() => { api.variants().then(setVariants).catch(toastError) }, [toastError])

  // ---------------------------------------------------------------- websocket
  const connect = useCallback((id: string) => {
    wsRef.current?.close()
    let closedByUs = false
    let retry = 0
    const open = () => {
      const ws = new WebSocket(gameSocketUrl(id))
      wsRef.current = ws
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data)
        if (msg.type === 'state') setGame(msg.game)
        else if (msg.type === 'eval') setGame((g) => (g && g.id === msg.id ? { ...g, eval: msg.eval, thinking: msg.thinking } : g))
      }
      ws.onopen = () => { retry = 0 }
      ws.onclose = () => {
        if (closedByUs || wsRef.current !== ws) return
        retry = Math.min(retry + 1, 6)
        setTimeout(open, 300 * 2 ** retry)
      }
      const origClose = ws.close.bind(ws)
      ws.close = () => { closedByUs = true; origClose() }
    }
    open()
  }, [])
  useEffect(() => () => wsRef.current?.close(), [])

  const resolveVariant = useCallback((): { variant?: VariantSpec; variantId?: string } => {
    if (source === '__setup__') return { variant: setup }
    return { variantId: source }
  }, [source, setup])

  const startGame = useCallback(async (opts?: { fen?: string; keepPlayers?: boolean }) => {
    setBusy(true)
    setSetupError(null)
    try {
      const players = opts?.keepPlayers && game ? { white: game.white, black: game.black } : playersFor(mode, engW, engB)
      const v = opts?.keepPlayers && game ? { variant: undefined, variantId: undefined } : resolveVariant()
      const body = opts?.keepPlayers && game
        ? { variant: variantSpecFromGame(game, setup), fen: opts.fen, ...players, analysis: game.analysis, review: game.review }
        : { ...v, fen: opts?.fen, ...players, analysis: true, review: reviewPref }
      const g = await api.newGame(body as any)
      setGame(g)
      setViewPly(null)
      sessionStorage.setItem('chesslab.labgame', g.id)
      connect(g.id)
      if (!opts?.keepPlayers) setOrientation(mode === 'black' ? 'black' : 'white')
    } catch (e) {
      setSetupError(errorText(e))
    } finally {
      setBusy(false)
    }
  }, [game, mode, engW, engB, resolveVariant, connect, setup])

  // resume previous game or start a fresh one
  useEffect(() => {
    const id = sessionStorage.getItem('chesslab.labgame')
    const boot = async () => {
      if (new URLSearchParams(window.location.search).get('new')) {
        window.history.replaceState(null, '', '/lab/play')
        await startGame()
        return
      }
      if (id) {
        try {
          const g = await api.game(id)
          setGame(g)
          connect(g.id)
          setOrientation(g.white.kind === 'engine' && g.black.kind === 'human' ? 'black' : 'white')
          return
        } catch { /* gone: start new */ }
      }
      try {
        const g = await api.newGame({ variantId: 'standard', white: { kind: 'human', engine: defaultEngine() }, black: { kind: 'engine', engine: defaultEngine() }, analysis: true, review: reviewPref })
        setGame(g)
        sessionStorage.setItem('chesslab.labgame', g.id)
        connect(g.id)
      } catch (e) { setSetupError(errorText(e)) }
    }
    boot()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------------------------------------------------------- derived
  const W = game?.variant.width ?? 8
  const H = game?.variant.height ?? 8
  const pieceByLetter = game?.variant.pieces ?? {}
  const live = viewPly === null || (game && viewPly >= game.moves.length)
  const shownFen = !game ? '' : live ? game.fen : viewPly === 0 ? game.startFen : game.moves[viewPly! - 1].fen
  const board = useMemo(() => (game ? parseFen(shownFen, W, H).board : {}), [shownFen, W, H, game])
  const humanTurn = !!game && !game.status.over && game[game.turn].kind === 'human'
  const dests = useMemo(() => {
    if (!game || !live || !humanTurn) return {}
    const g = groupMoves(game.legalMoves)
    return Object.fromEntries(Object.entries(g).map(([f, t]) => [f, Object.keys(t)]))
  }, [game?.legalMoves, live, humanTurn]) // eslint-disable-line react-hooks/exhaustive-deps

  const lastIdx = live ? (game?.moves.length ?? 0) - 1 : (viewPly ?? 0) - 1
  const lastRec = game && lastIdx >= 0 ? game.moves[lastIdx] : null
  const lastMove = lastRec ? (() => { const p = parseUci(lastRec.uci); return p ? [p.from, p.to] as [string, string] : null })() : null
  const checkSq = useMemo(() => {
    if (!game || !live || !game.status.check) return null
    const kingCh = game.turn === 'white' ? 'K' : 'k'
    return Object.entries(board).find(([, ch]) => ch === kingCh)?.[0] ?? null
  }, [board, game, live])

  const renderPiece = useCallback((ch: string, cls: string) => (
    <PieceImage piece={pieceByLetter[ch.toLowerCase()]} white={ch === ch.toUpperCase()} letter={ch} className={cls} />
  ), [pieceByLetter])

  // ---------------------------------------------------------------- actions
  const submit = async (uci: string) => {
    if (!game) return
    try { setGame(await api.move(game.id, uci)) } catch (e) { toastError(e) }
  }
  const onMove = (from: string, to: string) => {
    if (!game) return
    const options = game.legalMoves.filter((m) => { const p = parseUci(m); return p && p.from === from && p.to === to })
    if (options.length > 1) setPromo({ moves: options, color: game.turn })
    else if (options.length === 1) submit(options[0])
  }
  const act = async (a: 'undo' | 'redo' | 'restart' | 'stop' | 'force') => {
    if (!game) return
    try { setGame(await api.gameAction(game.id, a)); setViewPly(null) } catch (e) { toastError(e) }
  }
  const patch = async (body: Parameters<typeof api.patchGame>[1]) => {
    if (!game) return
    try { setGame(await api.patchGame(game.id, body)) } catch (e) { toastError(e) }
  }

  // keyboard navigation through history
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!game || (e.target as HTMLElement)?.tagName === 'INPUT' || (e.target as HTMLElement)?.tagName === 'TEXTAREA') return
      const n = game.moves.length
      const cur = viewPly ?? n
      if (e.key === 'ArrowLeft') { setViewPly(Math.max(0, cur - 1)); e.preventDefault() }
      if (e.key === 'ArrowRight') { const v = Math.min(n, cur + 1); setViewPly(v >= n ? null : v); e.preventDefault() }
      if (e.key === 'f') setOrientation((o) => (o === 'white' ? 'black' : 'white'))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [game, viewPly])

  // ---------------------------------------------------------------- render helpers
  const statusText = (() => {
    if (!game) return 'Starting…'
    const s = game.status
    if (s.over) {
      const who = s.winner ? `${cap(s.winner)} wins` : 'Draw'
      return `${who} — ${s.reason} (${s.result})`
    }
    const turn = cap(game.turn)
    if (game.thinking) return `${turn} (engine) is thinking…`
    if (game.paused && game[game.turn].kind === 'engine') return `${turn} to move — engine paused`
    return `${turn} to move${s.check ? ' — check!' : ''}`
  })()

  const captured = (color: Color) => (game?.moves ?? []).slice(0, live ? undefined : viewPly ?? 0)
    .filter((m) => m.captured && m.color === color).map((m) => m.captured!)

  const strip = (color: Color) => {
    if (!game) return null
    const pl = game[color]
    const caps = captured(color)
    return (
      <div className="player-strip">
        <span className="dot" style={{ background: color === 'white' ? '#eee' : '#222', border: '1px solid #666' }} />
        <span className="name">{pl.kind === 'engine' ? 'Fairy-Stockfish' : 'Human'}</span>
        {game.review && game.accuracy?.[color] != null && (
          <span className="acc-pill" title={`Accuracy over ${game.accuracy.moves} analysed moves`}>{game.accuracy[color]!.toFixed(1)}</span>
        )}
        <span className="muted small">{cap(color)}</span>
        {game.turn === color && !game.status.over && <span className="badge accent">{game.thinking && pl.kind === 'engine' ? 'thinking' : 'to move'}</span>}
        <div className="captured">
          {caps.map((ch, i) => (
            <PieceImage key={i} piece={pieceByLetter[ch.toLowerCase()]} white={ch === ch.toUpperCase()} letter={ch} className="cp" />
          ))}
        </div>
      </div>
    )
  }

  const promoOverlay = promo && (
    <div className="promo-overlay" onClick={() => setPromo(null)}>
      <div className="promo-box" onClick={(e) => e.stopPropagation()}>
        {promo.moves.map((m) => {
          const suffix = parseUci(m)!.promo
          const ch = promo.color === 'white' ? suffix.toUpperCase() : suffix
          const pd: PieceDef | undefined = pieceByLetter[suffix]
          return (
            <button key={m} title={pd?.name ?? suffix} onClick={() => { setPromo(null); submit(m) }}>
              <PieceImage piece={pd} white={promo.color === 'white'} letter={ch} className="piece" />
            </button>
          )
        })}
      </div>
    </div>
  )

  const evalScore = game?.eval?.score ?? (lastRec?.eval ?? null)
  const bestArrow = game && live && game.analysis && game.eval?.pv?.[0] && !game.status.over
    && game.legalMoves.includes(game.eval.pv[0]) ? (() => {
    const p = parseUci(game.eval!.pv[0])
    return p ? [{ from: p.from, to: p.to }] : []
  })() : []

  return (
    <div className="page">
      <div className="page-grid">
        <div className="board-wrap">
          {game?.analysis !== false && <EvalBar score={evalScore} orientation={orientation} />}
          <div className="board-col" style={{ maxWidth: `min(100%, calc((100vh - 170px) * ${W / H}))` }}>
            {strip(orientation === 'white' ? 'black' : 'white')}
            <Board
              width={W} height={H} board={board} orientation={orientation}
              renderPiece={renderPiece} dests={dests} onMove={onMove} drawable
              lastMove={lastMove} check={checkSq} arrows={bestArrow} overlay={promoOverlay}
              badges={game?.review && lastRec?.classification && lastMove ? { [lastMove[1]]: <MoveClassIcon c={lastRec.classification} /> } : undefined}
            />
            {strip(orientation)}
          </div>
        </div>

        <div className="stack">
          <div className="panel">
            <div className="panel-body stack">
              <div className="status-line">{statusText}</div>
              {game?.error && <div className="banner error">{game.error}</div>}
              {game?.variant.warnings.map((w, i) => <div key={i} className="banner warn">{w}</div>)}
              <div className="row">
                <button className="btn" onClick={() => act('undo')} disabled={!game?.moves.length} title="Undo">↶ Undo</button>
                <button className="btn" onClick={() => act('redo')} disabled={!game?.redo} title="Redo">↷ Redo</button>
                <button className="btn" onClick={() => act('restart')} disabled={!game}>⟲ Restart</button>
                <button className="btn" onClick={() => setOrientation((o) => (o === 'white' ? 'black' : 'white'))} title="Flip board (f)">⇅ Flip</button>
              </div>
              {game && (game.white.kind === 'engine' || game.black.kind === 'engine') && !game.status.over && (
                <div className="row">
                  {game.paused
                    ? <button className="btn primary" onClick={() => patch({ paused: false })}>▶ Resume engine</button>
                    : <button className="btn" onClick={() => act('stop')} disabled={!game.thinking}>⏸ Stop / pause</button>}
                  <button className="btn" onClick={() => act('force')} disabled={!game.thinking}>⏭ Move now</button>
                </div>
              )}
              <label className="check small">
                <input type="checkbox" checked={game?.analysis ?? true} onChange={(e) => patch({ analysis: e.target.checked })} />
                Evaluation bar &amp; best-move arrow
              </label>
              <label className="check small">
                <input type="checkbox" checked={game?.review ?? reviewPref} onChange={(e) => {
                  const on = e.target.checked
                  setReviewPref(on)
                  try { localStorage.setItem('chesslab.review', on ? '1' : '0') } catch { /* ignore */ }
                  patch({ review: on })
                }} />
                Move classification (brilliant, best, blunder…)
                {game?.review && game.reviewPending > 0 && <span className="muted">· analysing {game.reviewPending} position{game.reviewPending > 1 ? 's' : ''}…</span>}
              </label>
              <div className="small muted">
                Draw arrows: right-click and drag, or double-click and drag. Right-click (or double-click) a square to highlight it.
                Hold Shift, Ctrl/⌘ or Alt for green, red or blue. Click the board to clear.
              </div>
              {game?.eval && (
                <div className="small muted mono">
                  {formatScore(game.eval.score)} · depth {game.eval.depth} · {(game.eval.nodes / 1000).toFixed(0)}k nodes
                  · {game.eval.source === 'player' ? 'engine player' : 'analysis'}
                  <div style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>pv {game.eval.pv.slice(0, 10).join(' ')}</div>
                </div>
              )}
            </div>
          </div>

          <div className="panel">
            <div className="panel-head"><h2>Moves</h2>
              {!live && <button className="btn small" onClick={() => setViewPly(null)}>Back to live</button>}
            </div>
            <MoveList game={game} viewPly={viewPly} onSelect={(p) => setViewPly(p >= (game?.moves.length ?? 0) ? null : p)} />
            {game?.review && game.moves.some((m) => m.classification) && <ClassSummary game={game} />}
          </div>

          <div className="panel">
            <div className="panel-head"><h2>New game</h2></div>
            <div className="panel-body stack">
              <label className="field">Variant / setup
                <select value={source} onChange={(e) => setSource(e.target.value)}>
                  <option value="__setup__">Board Editor setup: {setup.name}</option>
                  {variants.map((v) => <option key={v.id!} value={v.id!}>{v.name}</option>)}
                </select>
              </label>
              <div className="seg">
                {([['white', 'Play White'], ['black', 'Play Black'], ['pvp', 'Human vs Human'], ['eve', 'Engine vs Engine']] as [Mode, string][]).map(([m, l]) => (
                  <button key={m} className={mode === m ? 'on' : ''} onClick={() => setMode(m)}>{l}</button>
                ))}
              </div>
              {(mode === 'black' || mode === 'eve') && <div><h3 style={{ marginBottom: 6 }}>White engine</h3><EngineSettingsForm value={engW} onChange={setEngW} /></div>}
              {(mode === 'white' || mode === 'eve') && <div><h3 style={{ marginBottom: 6 }}>Black engine</h3><EngineSettingsForm value={engB} onChange={setEngB} /></div>}
              {setupError && <div className="banner error">{setupError}</div>}
              <button className="btn primary" disabled={busy} onClick={() => startGame()}>Start game</button>
              {game && (game.white.kind === 'engine' || game.black.kind === 'engine') && (
                <button className="btn" onClick={async () => {
                  await patch({ white: { ...game.white, engine: game.white.kind === 'engine' ? (mode === 'eve' || mode === 'black' ? engW : game.white.engine) : game.white.engine },
                    black: { ...game.black, engine: game.black.kind === 'engine' ? (mode === 'eve' || mode === 'white' ? engB : game.black.engine) : game.black.engine } })
                  toast('Engine settings applied to the current game', 'ok')
                }}>Apply engine settings to current game</button>
              )}
            </div>
          </div>

          <div className="panel">
            <div className="panel-head"><h2>FEN &amp; PGN</h2></div>
            <div className="panel-body stack">
              <div className="row nowrap">
                <input type="text" className="grow mono" readOnly value={shownFen} onFocus={(e) => e.target.select()} />
                <button className="btn" onClick={() => { navigator.clipboard?.writeText(shownFen); toast('FEN copied', 'ok') }}>Copy</button>
              </div>
              <div className="row nowrap">
                <input type="text" className="grow mono" placeholder="Paste a FEN to start from it…" value={fenInput} onChange={(e) => setFenInput(e.target.value)} />
                <button className="btn" disabled={!fenInput.trim() || !game} onClick={() => startGame({ fen: fenInput.trim(), keepPlayers: true })}>Load</button>
              </div>
              <div className="row">
                <button className="btn" disabled={!game} onClick={async () => {
                  try { const t = await api.pgn(game!.id); await navigator.clipboard?.writeText(t); toast('PGN copied', 'ok') } catch (e) { toastError(e) }
                }}>Copy PGN</button>
                <span className="small muted">FEN loads into the current variant with the current players.</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

function MoveList({ game, viewPly, onSelect }: { game: GameState | null; viewPly: number | null; onSelect: (ply: number) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const n = game?.moves.length ?? 0
  useEffect(() => { if (viewPly === null && ref.current) ref.current.scrollTop = ref.current.scrollHeight }, [n, viewPly])
  if (!game) return null
  const blackFirst = game.startFen.split(' ')[1] === 'b'
  const startNo = parseInt(game.startFen.split(' ')[5] ?? '1', 10) || 1
  const cells: (number | null)[] = blackFirst ? [null, ...game.moves.map((_, i) => i)] : game.moves.map((_, i) => i)
  const rows: (number | null)[][] = []
  for (let i = 0; i < cells.length; i += 2) rows.push([cells[i], cells[i + 1] ?? null])
  const cur = viewPly === null ? n : viewPly
  return (
    <div className="movelist" ref={ref}>
      {rows.length === 0 && <div className="empty small">No moves yet</div>}
      {rows.map((r, i) => (
        <div className="mrow" key={i}>
          <div className="mno">{startNo + i}.</div>
          {r.map((idx, j) => idx === null
            ? <div key={j} className="mv muted">{j === 0 ? '…' : ''}</div>
            : <div key={j} className={`mv ${cur === idx + 1 ? 'cur' : ''}`} onClick={() => onSelect(idx + 1)}>
              <span>{game.moves[idx].san}</span>
              {game.review && game.moves[idx].classification && <MoveClassIcon c={game.moves[idx].classification!} size={15} />}
            </div>)}
        </div>
      ))}
    </div>
  )
}

function ClassSummary({ game }: { game: GameState }) {
  const count = (color: 'white' | 'black', label: string) =>
    game.moves.filter((m) => m.color === color && m.classification?.label === label).length
  const shown = CLASS_ORDER.filter((l) => count('white', l) + count('black', l) > 0)
  return (
    <div className="panel-body" style={{ borderTop: '1px solid var(--border)' }}>
      {game.accuracy && (game.accuracy.white != null || game.accuracy.black != null) && (
        <div className="acc-row">
          {(['white', 'black'] as const).map((c) => (
            <div key={c} className={`acc-box ${c}`}>
              <div className="acc-val">{game.accuracy![c] != null ? game.accuracy![c]!.toFixed(1) : '–'}</div>
              <div className="small muted">{c === 'white' ? 'White' : 'Black'} accuracy</div>
            </div>
          ))}
        </div>
      )}
      {game.accuracy && !game.accuracy.complete && <p className="small muted" style={{ margin: '0 0 8px' }}>Updating as positions are analysed…</p>}
      <div className="class-summary">
        <span className="small muted">Move quality</span><span className="small muted">White</span><span className="small muted">Black</span>
        {shown.map((l) => (
          <div key={l} style={{ display: 'contents' }}>
            <span className="lbl"><MoveClassIcon c={{ label: l, loss: 0, best: null, wpBefore: 0, wpAfter: 0 }} size={16} title={CLASS_META[l].name} />{CLASS_META[l].name}</span>
            <span className="n">{count('white', l)}</span>
            <span className="n">{count('black', l)}</span>
          </div>
        ))}
      </div>
      <p className="small muted" style={{ margin: '8px 0 0' }}>
        Judged by the drop in winning chances versus the engine's best move (fixed-depth analysis, approximating chess.com's
        categories). Accuracy uses lichess's published formula: per-move accuracy from the win-chance drop, combined per side
        as the mean of a volatility-weighted average and a harmonic average, so blunders in quiet positions count heavily.
      </p>
    </div>
  )
}

function variantSpecFromGame(g: GameState, fallback: VariantSpec): VariantSpec {
  return {
    ...fallback,
    id: null,
    name: g.variant.name,
    width: g.variant.width,
    height: g.variant.height,
    fen: g.variant.fen,
    pieces: g.variant.letters,
    rules: g.variant.rules,
  }
}

function cap(s: string) { return s[0].toUpperCase() + s.slice(1) }
