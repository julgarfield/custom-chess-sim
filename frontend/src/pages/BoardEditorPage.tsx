import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorText } from '../api'
import { Board } from '../components/Board'
import { PieceImage } from '../components/PieceImage'
import { buildFen, parseFen, parseSquare, possibleCastling, squareName, type Board as BoardMap } from '../lib/fen'
import { STANDARD_FEN, STANDARD_MAP, defaultSpec, useApp } from '../store'
import type { CompiledVariant, PieceDef, SavedPosition, VariantSpec } from '../types'

const RESERVED = 'pnbrqk'
type Brush = { id: string; white: boolean } | 'erase' | null

/** Assign a FEN letter for a piece within this setup (stable once assigned). */
export function letterFor(piece: PieceDef, mapping: Record<string, string>): string | null {
  const existing = Object.entries(mapping).find(([, id]) => id === piece.id)
  if (existing) return existing[0]
  if (piece.builtin) return STANDARD_MAP_INV[piece.id]
  if (piece.royal) return mapping.k && mapping.k !== piece.id ? null : 'k'
  const used = new Set(Object.keys(mapping))
  if (!used.has(piece.letter) && !RESERVED.includes(piece.letter)) return piece.letter
  return 'acdefghijlmostuvwxyz'.split('').find((l) => !used.has(l)) ?? null
}
const STANDARD_MAP_INV: Record<string, string> = Object.fromEntries(Object.entries(STANDARD_MAP).map(([l, id]) => [id, l]))

export default function BoardEditorPage() {
  const { pieces, piecesById, setup, setSetup, toast, toastError } = useApp()
  const navigate = useNavigate()
  const spec = setup
  const fen = useMemo(() => parseFen(spec.fen, spec.width, spec.height), [spec.fen, spec.width, spec.height])
  const [brush, setBrush] = useState<Brush>(null)
  const [wantCastling, setWantCastling] = useState('KQkq')
  const [compiled, setCompiled] = useState<CompiledVariant | null>(null)
  const [errors, setErrors] = useState<string[]>([])
  const [positions, setPositions] = useState<SavedPosition[]>([])
  const [variants, setVariants] = useState<VariantSpec[]>([])
  const [orientation, setOrientation] = useState<'white' | 'black'>('white')
  const [replaceFrom, setReplaceFrom] = useState('knight')
  const [replaceTo, setReplaceTo] = useState('')
  const [replaceSide, setReplaceSide] = useState<'white' | 'black' | 'both'>('white')

  const reloadLists = useCallback(() => {
    api.positions().then(setPositions).catch(toastError)
    api.variants().then(setVariants).catch(toastError)
  }, [toastError])
  useEffect(reloadLists, [reloadLists])

  // ---------------------------------------------------------------- updating the setup
  const commit = useCallback((board: BoardMap, patch: Partial<VariantSpec> = {}, turn?: 'w' | 'b', castleWanted = wantCastling) => {
    const width = patch.width ?? spec.width
    const height = patch.height ?? spec.height
    let mapping = { ...(patch.pieces ?? spec.pieces) }
    // keep only letters on the board (promotion pieces are mapped automatically by the compiler)
    const present = new Set(Object.values(board).map((c) => c.toLowerCase()))
    mapping = Object.fromEntries(Object.entries(mapping).filter(([l]) => present.has(l)))
    const rules = patch.rules ?? spec.rules
    const possible = rules.castling ? possibleCastling(board, width, height) : ''
    const castling = possible.split('').filter((c) => castleWanted.includes(c)).join('') || '-'
    const newFen = buildFen({ board, turn: turn ?? fen.turn, castling, ep: '-', halfmove: 0, fullmove: 1 }, width, height)
    setSetup({ ...spec, ...patch, pieces: mapping, fen: newFen, id: patch.id !== undefined ? patch.id : spec.id })
  }, [spec, fen.turn, setSetup, wantCastling])

  const placePiece = (sq: string, pieceId: string, white: boolean) => {
    const piece = piecesById[pieceId]
    if (!piece) return
    const letter = letterFor(piece, spec.pieces)
    if (!letter) { toast(piece.royal ? 'Only one royal piece type per variant' : 'No free piece letters left (max ~20 custom types)', 'error'); return }
    const board = { ...fen.board, [sq]: white ? letter.toUpperCase() : letter }
    commit(board, { pieces: { ...spec.pieces, [letter]: piece.id } })
  }

  const onSquareClick = (sq: string) => {
    if (brush === 'erase') {
      const b = { ...fen.board }; delete b[sq]; commit(b)
    } else if (brush) placePiece(sq, brush.id, brush.white)
  }

  // live validation
  const vReq = useRef(0)
  useEffect(() => {
    const id = ++vReq.current
    const t = setTimeout(async () => {
      try {
        const cv = await api.compileVariant(spec)
        if (id === vReq.current) { setCompiled(cv); setErrors([]) }
      } catch (e: any) {
        if (id === vReq.current) { setCompiled(null); setErrors(e?.errors?.length ? e.errors : [errorText(e)]) }
      }
    }, 250)
    return () => clearTimeout(t)
  }, [spec])

  const renderPiece = useCallback((ch: string, cls: string) => {
    const id = spec.pieces[ch.toLowerCase()]
    return <PieceImage piece={id ? piecesById[id] : null} white={ch === ch.toUpperCase()} letter={ch} className={cls} />
  }, [spec.pieces, piecesById])

  // ---------------------------------------------------------------- tools
  const resize = (w: number, h: number) => {
    w = Math.min(12, Math.max(4, w)); h = Math.min(10, Math.max(4, h))
    const board: BoardMap = {}
    for (const [sq, ch] of Object.entries(fen.board)) {
      const [f, r] = parseSquare(sq)
      if (f < w && r < h) board[sq] = ch
    }
    commit(board, { width: w, height: h })
  }

  const replacePieces = () => {
    const target = piecesById[replaceTo]
    if (!target) return
    const fromLetters = Object.entries(spec.pieces).filter(([, id]) => id === replaceFrom).map(([l]) => l)
    const letter = letterFor(target, spec.pieces)
    if (!letter) { toast('Cannot assign a letter to that piece', 'error'); return }
    let n = 0
    const board = { ...fen.board }
    for (const [sq, ch] of Object.entries(board)) {
      const white = ch === ch.toUpperCase()
      if (!fromLetters.includes(ch.toLowerCase())) continue
      if (replaceSide !== 'both' && (replaceSide === 'white') !== white) continue
      board[sq] = white ? letter.toUpperCase() : letter
      n++
    }
    commit(board, { pieces: { ...spec.pieces, [letter]: target.id } })
    toast(n ? `Replaced ${n} piece${n > 1 ? 's' : ''}` : 'Nothing to replace', n ? 'ok' : 'error')
  }

  const mirrorArmy = (from: 'white' | 'black') => {
    const board: BoardMap = {}
    for (const [sq, ch] of Object.entries(fen.board)) {
      const white = ch === ch.toUpperCase()
      if ((from === 'white') === white) {
        board[sq] = ch
        const [f, r] = parseSquare(sq)
        board[squareName(f, spec.height - 1 - r)] = from === 'white' ? ch.toLowerCase() : ch.toUpperCase()
      }
    }
    commit(board)
  }

  const setRules = (patch: Partial<VariantSpec['rules']>) => commit(fen.board, { rules: { ...spec.rules, ...patch } })

  const promoCandidates = pieces.filter((p) => !p.royal && p.id !== 'pawn')
  const togglePromo = (side: 'promotionWhite' | 'promotionBlack', id: string) => {
    const cur = spec.rules[side]
    setRules({ [side]: cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id] } as any)
  }

  const possible = spec.rules.castling ? possibleCastling(fen.board, spec.width, spec.height) : ''
  const usedIds = new Set(Object.values(spec.pieces))

  const savePosition = async () => {
    const name = prompt('Position name', spec.name)
    if (!name) return
    try { await api.savePosition({ name, width: spec.width, height: spec.height, fen: spec.fen, pieces: spec.pieces }); reloadLists(); toast('Position saved', 'ok') }
    catch (e) { toastError(e) }
  }
  const saveVariant = async (asNew: boolean) => {
    let name = spec.name
    if (asNew || !spec.id) { const n = prompt('Variant name', spec.name); if (!n) return; name = n }
    try {
      const saved = await api.saveVariant({ ...spec, name, id: asNew ? null : spec.id })
      setSetup(saved); reloadLists(); toast(`Variant “${saved.name}” saved`, 'ok')
    } catch (e) { toastError(e) }
  }

  const loadVariant = (v: VariantSpec) => { setSetup({ ...defaultSpec(), ...v }); setWantCastling('KQkq') }
  const loadPosition = (p: SavedPosition) => setSetup({ ...spec, id: null, width: p.width, height: p.height, fen: p.fen, pieces: p.pieces })

  return (
    <div className="page">
      <div className="lab-grid" style={{ gridTemplateColumns: '280px minmax(0, 1fr) 360px' }}>
        {/* ------------------------------------------------ palette */}
        <div className="panel">
          <div className="panel-head"><h2>Piece library</h2>
            <button className={`btn small ${brush === 'erase' ? 'active' : ''}`} onClick={() => setBrush(brush === 'erase' ? null : 'erase')}>Eraser</button>
          </div>
          <div className="panel-body stack" style={{ maxHeight: 'calc(100vh - 140px)', overflowY: 'auto' }}>
            {(['white', 'black'] as const).map((side) => (
              <div key={side}>
                <h3 style={{ marginBottom: 6 }}>{side}</h3>
                <div className="palette">
                  {pieces.map((p) => {
                    const on = brush !== 'erase' && brush?.id === p.id && brush.white === (side === 'white')
                    return (
                      <div key={p.id} className={`pal-item ${on ? 'on' : ''}`} title={`${p.name} (${p.betza}) — click to select brush, or drag onto the board`}
                        draggable onDragStart={(e) => e.dataTransfer.setData('text/plain', `${p.id}|${side}`)}
                        onClick={() => setBrush(on ? null : { id: p.id, white: side === 'white' })}>
                        <PieceImage piece={p} white={side === 'white'} className="piece" />
                        <span className="pal-letter">{letterFor(p, spec.pieces) ?? '–'}</span>
                      </div>
                    )
                  })}
                </div>
              </div>
            ))}
            <p className="small muted" style={{ margin: 0 }}>
              Click a piece to use it as a brush, then click squares. Or drag pieces onto the board. Drag pieces on the
              board to move them, drag them off the board or right-click to remove.
            </p>
          </div>
        </div>

        {/* ------------------------------------------------ board */}
        <div className="stack">
          <div className="row">
            <input type="text" value={spec.name} onChange={(e) => setSetup({ ...spec, name: e.target.value })} style={{ fontWeight: 600, minWidth: 260 }} />
            {spec.id && <span className="badge">saved as {spec.id}</span>}
            <div className="right row">
              <button className="btn primary" disabled={!compiled} onClick={() => navigate('/lab/play?new=1')}>▶ Play this setup</button>
              <button className="btn" disabled={!compiled} onClick={() => navigate('/lab/experiments?setup=1')}>Experiment…</button>
            </div>
          </div>
          <div style={{ maxWidth: `min(100%, calc((100vh - 220px) * ${spec.width / spec.height}))`, margin: '0 auto', width: '100%' }}>
            <Board width={spec.width} height={spec.height} board={fen.board} orientation={orientation} renderPiece={renderPiece}
              freeEdit onEditMove={(from, to) => {
                const b = { ...fen.board }; const ch = b[from]; delete b[from]
                if (to) b[to] = ch
                commit(b)
              }}
              onSquareClick={onSquareClick}
              onSquareContext={(sq) => { const b = { ...fen.board }; delete b[sq]; commit(b) }}
              onExternalDrop={(sq, data) => { const [id, side] = data.split('|'); placePiece(sq, id, side === 'white') }} />
          </div>
          <div className="row">
            <button className="btn" onClick={() => commit({})}>Clear board</button>
            <button className="btn" onClick={() => { setWantCastling('KQkq'); setSetup({ ...spec, width: 8, height: 8, fen: STANDARD_FEN, pieces: { ...STANDARD_MAP } }) }}>Standard position</button>
            <button className="btn" onClick={() => mirrorArmy('white')} title="Copy White's army to Black (mirrored)">White army → Black</button>
            <button className="btn" onClick={() => mirrorArmy('black')} title="Copy Black's army to White (mirrored)">Black army → White</button>
            <button className="btn" onClick={() => setOrientation((o) => (o === 'white' ? 'black' : 'white'))}>⇅ Flip</button>
          </div>
          <div className="panel">
            <div className="panel-body row">
              <span className="small muted">Replace</span>
              <select value={replaceSide} onChange={(e) => setReplaceSide(e.target.value as any)}>
                <option value="white">White's</option><option value="black">Black's</option><option value="both">both sides'</option>
              </select>
              <select value={replaceFrom} onChange={(e) => setReplaceFrom(e.target.value)}>
                {pieces.filter((p) => usedIds.has(p.id)).map((p) => <option key={p.id} value={p.id}>{p.name}s</option>)}
              </select>
              <span className="small muted">with</span>
              <select value={replaceTo} onChange={(e) => setReplaceTo(e.target.value)}>
                <option value="">choose piece…</option>
                {pieces.filter((p) => !p.royal).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
              <button className="btn" disabled={!replaceTo} onClick={replacePieces}>Replace</button>
            </div>
          </div>
        </div>

        {/* ------------------------------------------------ rules & persistence */}
        <div className="stack">
          <div className="panel">
            <div className="panel-head"><h2>Validation</h2>
              {compiled ? <span className="badge good">✓ valid</span> : errors.length ? <span className="badge bad">invalid</span> : <span className="badge">checking…</span>}
            </div>
            <div className="panel-body stack">
              {errors.length > 0 && <div className="banner error"><ul style={{ margin: 0 }}>{errors.map((e, i) => <li key={i}>{e}</li>)}</ul></div>}
              {compiled?.warnings.map((w, i) => <div key={i} className="banner warn">{w}</div>)}
              <div className="mono small" style={{ wordBreak: 'break-all' }}>{spec.fen}</div>
              {compiled && (
                <details>
                  <summary className="small">Engine configuration ({compiled.builtin ? 'built-in chess' : compiled.key})</summary>
                  <pre className="ini" style={{ marginTop: 6 }}>{compiled.builtin ? '(uses Fairy-Stockfish built-in "chess")' : compiled.ini}</pre>
                </details>
              )}
            </div>
          </div>

          <div className="panel">
            <div className="panel-head"><h2>Board &amp; rules</h2></div>
            <div className="panel-body stack">
              <div className="row">
                <label className="field" style={{ width: 70 }}>Files<input type="number" min={4} max={12} value={spec.width} onChange={(e) => resize(+e.target.value, spec.height)} /></label>
                <label className="field" style={{ width: 70 }}>Ranks<input type="number" min={4} max={10} value={spec.height} onChange={(e) => resize(spec.width, +e.target.value)} /></label>
                <label className="field">First to move
                  <div className="seg">
                    <button className={fen.turn === 'w' ? 'on' : ''} onClick={() => commit(fen.board, {}, 'w')}>White</button>
                    <button className={fen.turn === 'b' ? 'on' : ''} onClick={() => commit(fen.board, {}, 'b')}>Black</button>
                  </div>
                </label>
              </div>
              <div className="row">
                <label className="check"><input type="checkbox" checked={spec.rules.castling} onChange={(e) => setRules({ castling: e.target.checked })} />Castling</label>
                {spec.rules.castling && ['K', 'Q', 'k', 'q'].map((c) => (
                  <label key={c} className="check small" title={possible.includes(c) ? '' : 'king/rook not on the castling squares'}>
                    <input type="checkbox" disabled={!possible.includes(c)} checked={possible.includes(c) && wantCastling.includes(c)}
                      onChange={(e) => { const w = e.target.checked ? wantCastling + c : wantCastling.replace(c, ''); setWantCastling(w); commit(fen.board, {}, undefined, w) }} />
                    {c === 'K' ? 'W O-O' : c === 'Q' ? 'W O-O-O' : c === 'k' ? 'B O-O' : 'B O-O-O'}
                  </label>
                ))}
              </div>
              <div className="row">
                <label className="check"><input type="checkbox" checked={spec.rules.doubleStep} onChange={(e) => setRules({ doubleStep: e.target.checked })} />Pawn double step</label>
                <label className="check"><input type="checkbox" checked={spec.rules.enPassant} onChange={(e) => setRules({ enPassant: e.target.checked })} />En passant</label>
                <label className="check"><input type="checkbox" checked={spec.rules.mustCapture} onChange={(e) => setRules({ mustCapture: e.target.checked })} />Captures mandatory</label>
              </div>
              <div className="row">
                <label className="field" style={{ width: 95 }}>N-move rule<input type="number" min={0} max={1000} value={spec.rules.nMoveRule} onChange={(e) => setRules({ nMoveRule: Math.max(0, +e.target.value) })} /></label>
                <label className="field" style={{ width: 95 }}>Repetitions<input type="number" min={2} max={10} value={spec.rules.nFoldRule} onChange={(e) => setRules({ nFoldRule: Math.max(2, +e.target.value) })} /></label>
                <label className="field">Stalemated side
                  <select value={spec.rules.stalemate} onChange={(e) => setRules({ stalemate: e.target.value as any })}>
                    <option value="draw">draws</option><option value="loss">loses</option><option value="win">wins</option>
                  </select>
                </label>
              </div>
              {(['promotionWhite', 'promotionBlack'] as const).map((side) => (
                <div key={side}>
                  <div className="row" style={{ marginBottom: 4 }}>
                    <span className="small muted">{side === 'promotionWhite' ? 'White' : 'Black'} pawns promote to</span>
                    <label className="field right" style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>on rank
                      <input type="number" min={1} max={spec.height} style={{ width: 60 }}
                        value={(side === 'promotionWhite' ? spec.rules.promotionRankWhite : spec.rules.promotionRankBlack) ?? (side === 'promotionWhite' ? spec.height : 1)}
                        onChange={(e) => setRules(side === 'promotionWhite' ? { promotionRankWhite: +e.target.value } : { promotionRankBlack: +e.target.value })} />
                    </label>
                  </div>
                  <div className="row" style={{ gap: 4 }}>
                    {promoCandidates.map((p) => {
                      const on = spec.rules[side].includes(p.id)
                      return (
                        <button key={p.id} className={`pal-item ${on ? 'on' : ''}`} style={{ width: 38, height: 38, cursor: 'pointer' }} title={p.name} onClick={() => togglePromo(side, p.id)}>
                          <PieceImage piece={p} white={side === 'promotionWhite'} className="piece" />
                        </button>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="panel">
            <div className="panel-head"><h2>Save &amp; load</h2></div>
            <div className="panel-body stack">
              <div className="row">
                <button className="btn primary" onClick={() => saveVariant(false)} disabled={!compiled}>{spec.id ? 'Save variant' : 'Save as variant…'}</button>
                {spec.id && <button className="btn" onClick={() => saveVariant(true)} disabled={!compiled}>Save as new…</button>}
                <button className="btn" onClick={savePosition}>Save position…</button>
              </div>
              <h3>Variants</h3>
              <div className="stack" style={{ gap: 4 }}>
                {variants.map((v) => (
                  <div key={v.id!} className="row nowrap">
                    <span className="grow" title={v.description} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{v.name} <span className="muted small">{v.width}×{v.height}</span></span>
                    <button className="btn small" onClick={() => loadVariant(v)}>Load</button>
                    <button className="btn small danger" onClick={async () => { if (confirm(`Delete variant “${v.name}”?`)) { await api.deleteVariant(v.id!).catch(toastError); reloadLists() } }}>✕</button>
                  </div>
                ))}
              </div>
              <h3>Positions</h3>
              <div className="stack" style={{ gap: 4 }}>
                {positions.length === 0 && <span className="small muted">No saved positions yet.</span>}
                {positions.map((p) => (
                  <div key={p.id!} className="row nowrap">
                    <span className="grow">{p.name} <span className="muted small">{p.width}×{p.height}</span></span>
                    <button className="btn small" onClick={() => loadPosition(p)}>Load</button>
                    <button className="btn small danger" onClick={async () => { if (confirm(`Delete position “${p.name}”?`)) { await api.deletePosition(p.id!).catch(toastError); reloadLists() } }}>✕</button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
