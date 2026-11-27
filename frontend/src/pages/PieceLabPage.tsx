import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, errorText } from '../api'
import { Board, type HintKind } from '../components/Board'
import { PieceImage } from '../components/PieceImage'
import { squareName } from '../lib/fen'
import { ATOMS, KINDS, PRESETS, allowedKinds, applyPreset, atomImages, newComponent, type DirPreset } from '../lib/movement'
import { useApp } from '../store'
import type { BetzaAnalysis, MoveComponent, PieceDef, PieceVisual } from '../types'

const RESERVED = new Set(['p', 'n', 'b', 'r', 'q', 'k'])
const STD_VALUES = [
  ['Pawn', 126, 208], ['Knight', 781, 854], ['Bishop', 825, 915], ['Rook', 1276, 1380], ['Queen', 2538, 2682],
] as const

interface Draft {
  id: string | null
  name: string
  letter: string
  betza: string
  description: string
  royal: boolean
  valueMg: number | null
  valueEg: number | null
  visual: PieceVisual
}

function emptyDraft(letter: string): Draft {
  return { id: null, name: 'New piece', letter, betza: 'W', description: '', royal: false, valueMg: null, valueEg: null,
    visual: { kind: 'letter', text: letter.toUpperCase(), color: '#5b9df0' } }
}

function fromPiece(p: PieceDef): Draft {
  return { id: p.builtin ? null : p.id, name: p.name, letter: p.letter, betza: p.previewBetza ?? p.betza, description: p.description,
    royal: p.royal, valueMg: p.valueMg ?? null, valueEg: p.valueEg ?? null, visual: { ...p.visual } }
}

export default function PieceLabPage() {
  const { pieces, reloadPieces, toast, toastError } = useApp()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [dirty, setDirty] = useState(false)
  const [mode, setMode] = useState<'visual' | 'betza'>('visual')
  const [betzaText, setBetzaText] = useState('')
  const [analysis, setAnalysis] = useState<BetzaAnalysis | null>(null)
  const [composeError, setComposeError] = useState<string | null>(null)
  const [saveErrors, setSaveErrors] = useState<string[]>([])
  // preview board
  const [pw, setPw] = useState(8)
  const [ph, setPh] = useState(8)
  const [origin, setOrigin] = useState('d4')
  const [blockers, setBlockers] = useState<Record<string, 'own' | 'enemy'>>({})
  const [pieceWhite, setPieceWhite] = useState(true)
  const [filter, setFilter] = useState('')

  const freeLetter = useCallback((exclude?: string | null) => {
    const used = new Set(pieces.filter((p) => !p.builtin && p.id !== exclude).map((p) => p.letter))
    return 'acdefghijlmostuvwxyz'.split('').find((l) => !used.has(l)) ?? 'z'
  }, [pieces])

  const select = (p: PieceDef | null) => {
    if (dirty && !confirm('Discard unsaved changes?')) return
    setSelectedId(p?.id ?? null)
    const d = p ? fromPiece(p) : emptyDraft(freeLetter())
    if (p?.builtin) { d.name = p.name; }
    setDraft(d)
    setBetzaText(d.betza)
    setDirty(false)
    setSaveErrors([])
    setComposeError(null)
  }

  useEffect(() => {
    if (!draft && pieces.length) {
      const first = pieces.find((p) => !p.builtin) ?? pieces[0]
      select(first)
    }
  }, [pieces]) // eslint-disable-line react-hooks/exhaustive-deps

  const selected = pieces.find((p) => p.id === selectedId) ?? null
  const readOnly = !!selected?.builtin

  const update = (patch: Partial<Draft>) => {
    setDraft((d) => (d ? { ...d, ...patch } : d))
    setDirty(true)
  }

  // ---------------------------------------------------------------- analysis (debounced)
  const reqId = useRef(0)
  useEffect(() => {
    if (!draft) return
    const id = ++reqId.current
    const t = setTimeout(async () => {
      try {
        const res = await api.analyze({ betza: draft.betza, width: pw, height: ph, origin, occupied: blockers, color: pieceWhite ? 'white' : 'black' })
        if (id === reqId.current) setAnalysis(res)
      } catch (e) { if (id === reqId.current) setAnalysis({ ok: false, errors: [errorText(e)] }) }
    }, 120)
    return () => clearTimeout(t)
  }, [draft?.betza, pw, ph, origin, blockers, pieceWhite]) // eslint-disable-line react-hooks/exhaustive-deps

  const lastGood = useRef<BetzaAnalysis | null>(null)
  if (analysis?.components) lastGood.current = analysis
  const components = analysis?.components ?? lastGood.current?.components ?? []

  const setComponents = async (comps: MoveComponent[]) => {
    if (comps.length === 0) { setComposeError('A piece needs at least one movement component'); return }
    if (comps.some((c) => c.vectors.length === 0)) { setComposeError('Every component needs at least one direction'); return }
    const r = await api.compose(comps).catch((e) => ({ ok: false, errors: [errorText(e)] } as const))
    if (r.ok && 'betza' in r && r.betza) {
      setComposeError(null)
      update({ betza: r.betza })
      setBetzaText(r.betza)
    } else setComposeError((r as any).errors?.join('; ') ?? 'invalid movement')
  }

  // ---------------------------------------------------------------- save / delete
  const save = async (asNew = false) => {
    if (!draft) return
    setSaveErrors([])
    const body = { name: draft.name, letter: draft.letter, betza: draft.betza, description: draft.description, royal: draft.royal,
      valueMg: draft.valueMg, valueEg: draft.valueEg, visual: draft.visual }
    try {
      const saved = draft.id && !asNew ? await api.updatePiece(draft.id, body) : await api.createPiece(body)
      await reloadPieces()
      setSelectedId(saved.id)
      setDraft(fromPiece(saved))
      setDirty(false)
      toast(`Saved “${saved.name}”`, 'ok')
    } catch (e: any) {
      setSaveErrors(e?.errors?.length ? e.errors : [errorText(e)])
    }
  }
  const remove = async () => {
    if (!draft?.id || !confirm(`Delete “${draft.name}”? Variants using it will no longer compile.`)) return
    try {
      const r = await api.deletePiece(draft.id)
      if (r.usedBy.length) toast(`Deleted. Note: used by ${r.usedBy.join(', ')}`, 'error')
      setDirty(false)
      await reloadPieces()
      setDraft(null)
      setSelectedId(null)
    } catch (e) { toastError(e) }
  }
  const duplicate = () => {
    if (!draft) return
    setSelectedId(null)
    setDraft({ ...draft, id: null, name: `${draft.name} copy`, letter: freeLetter(), royal: false,
      visual: draft.visual.kind === 'glyph' && !draft.visual.text ? { ...draft.visual, text: '+' } : draft.visual })
    setDirty(true)
  }

  // ---------------------------------------------------------------- preview board
  const previewBoard = useMemo(() => {
    const b: Record<string, string> = {}
    for (const [sq, k] of Object.entries(blockers)) b[sq] = (k === 'own') === pieceWhite ? 'P' : 'p'
    b[origin] = pieceWhite ? 'X' : 'x'
    return b
  }, [blockers, origin, pieceWhite])

  const hints = useMemo(() => {
    const h: Record<string, HintKind> = {}
    if (!analysis?.ok && !analysis?.moves) return h
    const moves = new Set(analysis?.moves ?? [])
    const reach = new Set(analysis?.captureReach ?? [])
    for (const sq of reach) h[sq] = blockers[sq] === 'enemy' ? 'cap-only' : moves.has(sq) ? 'both' : 'reach'
    for (const sq of moves) if (!h[sq]) h[sq] = 'move-only'
    for (const sq of analysis?.captures ?? []) h[sq] = 'cap-only'
    return h
  }, [analysis, blockers])

  const previewPiece: PieceDef | null = draft ? { id: 'preview', name: draft.name, letter: draft.letter, betza: draft.betza, description: '',
    builtin: false, royal: draft.royal, visual: draft.visual } : null
  const renderPiece = useCallback((ch: string, cls: string) => {
    if (ch === 'X' || ch === 'x') return <PieceImage piece={previewPiece} white={ch === 'X'} className={cls} />
    return <PieceImage piece={pieces.find((p) => p.id === 'pawn')} white={ch === 'P'} className={cls} />
  }, [previewPiece, pieces]) // eslint-disable-line react-hooks/exhaustive-deps

  const onSquareClick = (sq: string) => {
    if (sq === origin) return
    setBlockers((b) => {
      const n = { ...b }
      if (!n[sq]) n[sq] = 'enemy'
      else if (n[sq] === 'enemy') n[sq] = 'own'
      else delete n[sq]
      return n
    })
  }

  const filtered = pieces.filter((p) => !filter || p.name.toLowerCase().includes(filter.toLowerCase()) || p.betza.includes(filter))
  const est = analysis?.valueEstimate

  return (
    <div className="page">
      <div className="lab-grid">
        {/* ------------------------------------------------ library */}
        <div className="panel">
          <div className="panel-head">
            <h2>Piece library</h2>
            <button className="btn small primary" onClick={() => select(null)}>+ New</button>
          </div>
          <div className="panel-body" style={{ padding: 8 }}>
            <input type="text" placeholder="Filter…" value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: '100%', marginBottom: 6 }} />
            <div className="piece-list">
              {filtered.map((p) => (
                <div key={p.id} className={`piece-item ${p.id === selectedId ? 'on' : ''}`} onClick={() => select(p)}>
                  <PieceImage piece={p} white className="pi-img" />
                  <div className="pi-text">
                    <div className="pi-name">{p.name} {p.builtin && <span className="badge">std</span>} {p.royal && !p.builtin && <span className="badge">royal</span>}</div>
                    <div className="pi-betza">{p.letter} · {p.betza}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* ------------------------------------------------ editor */}
        {draft && (
          <div className="stack">
            <div className="panel">
              <div className="panel-head">
                <h2>{readOnly ? `${draft.name} (standard piece, read-only)` : draft.id ? `Edit: ${draft.name}` : 'New piece'}</h2>
                <div className="row">
                  {dirty && <span className="badge">unsaved</span>}
                  <button className="btn small" onClick={duplicate}>Duplicate</button>
                  {draft.id && <button className="btn small danger" onClick={remove}>Delete</button>}
                </div>
              </div>
              <div className="panel-body stack">
                <div className="row nowrap">
                  <label className="field grow">Name
                    <input type="text" value={draft.name} disabled={readOnly} onChange={(e) => update({ name: e.target.value })} />
                  </label>
                  <label className="field" style={{ width: 80 }}>FEN letter
                    <input type="text" maxLength={1} value={draft.letter} disabled={readOnly}
                      onChange={(e) => update({ letter: e.target.value.toLowerCase().replace(/[^a-z]/g, '') })} />
                  </label>
                </div>
                {!readOnly && RESERVED.has(draft.letter) && !(draft.royal && draft.letter === 'k') &&
                  <div className="banner warn">Letters p n b r q k are reserved for the standard pieces.</div>}
                <label className="field">Description
                  <input type="text" value={draft.description} disabled={readOnly} onChange={(e) => update({ description: e.target.value })} />
                </label>
                {!readOnly && (
                  <label className="check small">
                    <input type="checkbox" checked={draft.royal} onChange={(e) => update({ royal: e.target.checked, letter: e.target.checked ? 'k' : freeLetter(draft.id) })} />
                    Royal piece (replaces the king: must not be left in check; uses letter k)
                  </label>
                )}
              </div>
            </div>

            <div className="panel">
              <div className="panel-head">
                <h2>Movement</h2>
                <div className="seg">
                  <button className={mode === 'visual' ? 'on' : ''} onClick={() => setMode('visual')}>Visual builder</button>
                  <button className={mode === 'betza' ? 'on' : ''} onClick={() => setMode('betza')}>Betza notation</button>
                </div>
              </div>
              <div className="panel-body stack">
                <div className="row">
                  <span className="muted small">Betza:</span>
                  <code style={{ fontSize: 15 }}>{draft.betza}</code>
                  {analysis && (analysis.ok
                    ? <span className="badge good">✓ verified against engine move generation</span>
                    : <span className="badge bad">not usable</span>)}
                </div>
                {analysis && !analysis.ok && (
                  <div className="banner error"><strong>Unsupported definition</strong>
                    <ul>{analysis.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
                  </div>
                )}
                {composeError && <div className="banner error">{composeError}</div>}

                {mode === 'betza' ? (
                  <div className="stack">
                    <div className="row nowrap">
                      <input type="text" className="grow mono" value={betzaText} disabled={readOnly}
                        onChange={(e) => setBetzaText(e.target.value)}
                        onKeyDown={(e) => { if (e.key === 'Enter') update({ betza: betzaText.replace(/\s/g, '') }) }} />
                      <button className="btn" disabled={readOnly} onClick={() => update({ betza: betzaText.replace(/\s/g, '') })}>Apply</button>
                    </div>
                    <BetzaHelp />
                  </div>
                ) : (
                  <div className="stack">
                    {components.map((c, i) => (
                      <ComponentEditor key={i} comp={c} disabled={readOnly}
                        onChange={(nc) => setComponents(components.map((x, j) => (j === i ? nc : x)))}
                        onRemove={() => setComponents(components.filter((_, j) => j !== i))} />
                    ))}
                    {!readOnly && (
                      <div className="row">
                        <button className="btn small" onClick={() => setComponents([...components, newComponent([1, 0])])}>+ Add component</button>
                        <span className="small muted">Add preset:</span>
                        {PRESETS.map((p) => (
                          <button key={p.label} className="btn small ghost" onClick={() => setComponents([...components, ...p.comps])}>{p.label}</button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>

            <div className="panel">
              <div className="panel-head"><h2>Appearance &amp; value</h2></div>
              <div className="panel-body stack">
                <VisualEditor visual={draft.visual} disabled={readOnly} onChange={(v) => update({ visual: v })} />
                <div className="sep" />
                <div className="row">
                  <label className="check"><input type="radio" checked={draft.valueMg === null} disabled={readOnly}
                    onChange={() => update({ valueMg: null, valueEg: null })} /> Engine estimate</label>
                  <label className="check"><input type="radio" checked={draft.valueMg !== null} disabled={readOnly}
                    onChange={() => update({ valueMg: est?.mg ?? 800, valueEg: est?.eg ?? 900 })} /> Manual value</label>
                  {draft.valueMg !== null && (
                    <>
                      <label className="field" style={{ width: 110 }}>Middlegame
                        <input type="number" min={1} max={20000} value={draft.valueMg} disabled={readOnly} onChange={(e) => update({ valueMg: +e.target.value || 1 })} />
                      </label>
                      <label className="field" style={{ width: 110 }}>Endgame
                        <input type="number" min={1} max={20000} value={draft.valueEg ?? 0} disabled={readOnly} onChange={(e) => update({ valueEg: +e.target.value || 1 })} />
                      </label>
                    </>
                  )}
                </div>
                {est && (
                  <div className="small muted">
                    Engine's automatic estimate (classical eval, from move counts): <strong>{est.mg}</strong> mg / <strong>{est.eg}</strong> eg.
                    Reference: {STD_VALUES.map(([n, m, e]) => `${n} ${m}/${e}`).join(' · ')}.
                    {analysis?.hasRangeLimit && <span style={{ color: 'var(--warn)' }}> This piece has a range limit, which the engine's formula ignores — consider a manual value.</span>}
                  </div>
                )}
              </div>
            </div>

            {!readOnly && (
              <div className="row">
                <button className="btn primary" onClick={() => save(false)} disabled={!analysis?.ok}>{draft.id ? 'Save changes' : 'Save piece'}</button>
                {draft.id && <button className="btn" onClick={() => save(true)} disabled={!analysis?.ok}>Save as new</button>}
                {saveErrors.length > 0 && <div className="banner error grow">{saveErrors.join(' • ')}</div>}
              </div>
            )}
          </div>
        )}

        {/* ------------------------------------------------ preview */}
        {draft && (
          <div className="panel">
            <div className="panel-head">
              <h2>Preview</h2>
              <div className="seg">
                <button className={pieceWhite ? 'on' : ''} onClick={() => setPieceWhite(true)}>White</button>
                <button className={!pieceWhite ? 'on' : ''} onClick={() => setPieceWhite(false)}>Black</button>
              </div>
            </div>
            <div className="panel-body stack">
              <Board width={pw} height={ph} board={previewBoard} renderPiece={renderPiece} hints={hints}
                freeEdit onEditMove={(from, to) => {
                  if (from === origin && to) { setOrigin(to); setBlockers((b) => { const n = { ...b }; delete n[to]; return n }) }
                  else if (from !== origin) setBlockers((b) => { const n = { ...b }; const k = n[from]; delete n[from]; if (to && to !== origin) n[to] = k; return n })
                }}
                onSquareClick={onSquareClick} />
              <div className="legend">
                <span><i style={{ background: 'rgba(91,157,240,.75)', borderRadius: '50%' }} />move &amp; capture</span>
                <span><i style={{ background: 'rgba(46,140,80,.7)', borderRadius: '50%' }} />move only</span>
                <span><i style={{ background: 'rgba(214,60,52,.25)' }} />capture only</span>
                <span><i style={{ boxShadow: 'inset 0 0 0 2px rgba(214,60,52,.9)' }} />capturable now</span>
              </div>
              <div className="small muted">
                Drag the piece to move it. Click squares to cycle: enemy pawn → own pawn → empty. Moves shown are for the
                {pieceWhite ? ' White' : ' Black'} side ({pieceWhite ? 'forward = up' : 'forward = down'}).
              </div>
              <div className="row">
                <label className="field" style={{ width: 80 }}>Files
                  <input type="number" min={4} max={12} value={pw} onChange={(e) => { const v = Math.min(12, Math.max(4, +e.target.value)); setPw(v); setOrigin(squareName(Math.floor((v - 1) / 2), Math.floor((ph - 1) / 2))); setBlockers({}) }} />
                </label>
                <label className="field" style={{ width: 80 }}>Ranks
                  <input type="number" min={4} max={10} value={ph} onChange={(e) => { const v = Math.min(10, Math.max(4, +e.target.value)); setPh(v); setOrigin(squareName(Math.floor((pw - 1) / 2), Math.floor((v - 1) / 2))); setBlockers({}) }} />
                </label>
                <button className="btn small right" onClick={() => setBlockers({})}>Clear blockers</button>
              </div>
              {analysis?.moves && (
                <div className="small muted">
                  From {analysis.origin}: {analysis.moves.length} quiet moves, {analysis.captureReach?.length ?? 0} capture squares
                  {analysis.canCapture === false && <span style={{ color: 'var(--warn)' }}> · this piece can never capture</span>}
                  {analysis.canMove === false && <span style={{ color: 'var(--warn)' }}> · this piece can only move by capturing</span>}
                </div>
              )}
              {analysis?.segments && (
                <table className="data">
                  <thead><tr><th>Part</th><th>Atom</th><th>Type</th><th>Does</th><th>Range</th></tr></thead>
                  <tbody>
                    {analysis.segments.map((s, i) => (
                      <tr key={i}><td className="mono">{s.text}</td><td>{s.atomName}</td><td>{s.kind}</td>
                        <td>{s.modalities.length === 2 ? 'move+capture' : s.modalities[0]}</td><td>{s.range ?? (s.kind === 'ride' || s.kind === 'hop' ? '∞' : '–')}</td></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function ComponentEditor({ comp, onChange, onRemove, disabled }: { comp: MoveComponent; onChange: (c: MoveComponent) => void; onRemove: () => void; disabled: boolean }) {
  const imgs = atomImages(comp.atom)
  const on = new Set(comp.vectors.map((v) => `${v[0]},${v[1]}`))
  const kinds = allowedKinds(comp.atom)
  const R = 3
  const cells = []
  for (let dr = R; dr >= -R; dr--) {
    for (let df = -R; df <= R; df++) {
      const k = `${dr},${df}`
      const avail = imgs.some((v) => v[0] === dr && v[1] === df)
      const cls = dr === 0 && df === 0 ? 'center' : on.has(k) ? 'on' : avail ? 'avail' : ''
      cells.push(
        <button key={k} className={`vec-cell ${cls}`} disabled={disabled || !avail}
          title={avail ? `${dr > 0 ? `${dr} forward` : dr < 0 ? `${-dr} back` : ''} ${df > 0 ? `${df} right` : df < 0 ? `${-df} left` : ''}` : ''}
          onClick={() => {
            if (!avail) return
            const vecs = on.has(k) ? comp.vectors.filter((v) => `${v[0]},${v[1]}` !== k) : [...comp.vectors, [dr, df] as [number, number]]
            onChange({ ...comp, vectors: vecs })
          }} />,
      )
    }
  }
  const presets: [DirPreset, string][] = [['all', 'All'], ['forward', 'Forward'], ['backward', 'Back'], ['sideways', 'Sideways'], ['vertical', 'Vertical'], ['noBack', 'No backward']]
  return (
    <div className="comp row nowrap" style={{ alignItems: 'flex-start', gap: 14 }}>
      <div className="vec-grid" style={{ gridTemplateColumns: `repeat(${2 * R + 1}, 22px)` }}>{cells}</div>
      <div className="stack grow" style={{ gap: 8 }}>
        <div className="row">
          <select value={`${comp.atom[0]},${comp.atom[1]}`} disabled={disabled} onChange={(e) => {
            const a = e.target.value.split(',').map(Number) as [number, number]
            const k = allowedKinds(a).includes(comp.kind) ? comp.kind : 'leap'
            onChange({ ...comp, atom: a, kind: k, vectors: atomImages(a), range: k === 'ride' ? comp.range : null })
          }}>
            {ATOMS.map((a) => <option key={a.letter} value={`${a.atom[0]},${a.atom[1]}`}>{a.letter} · {a.name}</option>)}
          </select>
          <select value={comp.kind} disabled={disabled} onChange={(e) => onChange({ ...comp, kind: e.target.value as MoveComponent['kind'], range: null })}
            title={KINDS.find((k) => k.kind === comp.kind)?.help}>
            {KINDS.filter((k) => kinds.includes(k.kind)).map((k) => <option key={k.kind} value={k.kind}>{k.label}</option>)}
          </select>
          {comp.kind === 'ride' && (
            <select value={comp.range ?? 0} disabled={disabled} onChange={(e) => onChange({ ...comp, range: +e.target.value || null })}>
              <option value={0}>Unlimited range</option>
              {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => <option key={n} value={n}>Max {n} {n === 1 ? 'step' : 'steps'}</option>)}
            </select>
          )}
          <select value={comp.modality} disabled={disabled} onChange={(e) => onChange({ ...comp, modality: e.target.value as MoveComponent['modality'] })}>
            <option value="both">Move &amp; capture</option>
            <option value="move">Move only</option>
            <option value="capture">Capture only</option>
          </select>
          {!disabled && <button className="btn small ghost right" onClick={onRemove} title="Remove component">✕</button>}
        </div>
        <div className="row">
          <span className="small muted">Directions:</span>
          {presets.map(([p, l]) => {
            const vecs = applyPreset(comp.atom, p)
            return <button key={p} className="btn small ghost" disabled={disabled || vecs.length === 0} onClick={() => onChange({ ...comp, vectors: vecs })}>{l}</button>
          })}
        </div>
        <div className="small muted">{KINDS.find((k) => k.kind === comp.kind)?.help} Click the grid to toggle individual directions (up = forward for the piece's owner).</div>
      </div>
    </div>
  )
}

function VisualEditor({ visual, onChange, disabled }: { visual: PieceVisual; onChange: (v: PieceVisual) => void; disabled: boolean }) {
  const upload = (which: 'image' | 'imageBlack') => (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    if (f.size > 300_000) { alert('Image too large (max 300 KB)'); return }
    const r = new FileReader()
    r.onload = () => onChange({ ...visual, kind: 'image', [which]: String(r.result) })
    r.readAsDataURL(f)
  }
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="row">
        <div className="seg">
          {(['glyph', 'letter', 'image'] as const).map((k) => (
            <button key={k} disabled={disabled} className={visual.kind === k ? 'on' : ''} onClick={() => onChange({ ...visual, kind: k, base: visual.base ?? 'n' })}>
              {k === 'glyph' ? 'Chess glyph + badge' : k === 'letter' ? 'Letter disc' : 'Image'}
            </button>
          ))}
        </div>
        <div className="row right" style={{ gap: 4 }}>
          <PieceImage piece={{ id: 'v', name: '', letter: 'x', betza: '', description: '', builtin: false, royal: false, visual }} white className="pi-img" style={{ width: 40, height: 40 }} />
          <PieceImage piece={{ id: 'v', name: '', letter: 'x', betza: '', description: '', builtin: false, royal: false, visual }} white={false} className="pi-img" style={{ width: 40, height: 40 }} />
        </div>
      </div>
      <div className="row">
        {visual.kind === 'glyph' && (
          <label className="field">Base shape
            <select value={visual.base ?? 'n'} disabled={disabled} onChange={(e) => onChange({ ...visual, base: e.target.value })}>
              {[['p', 'Pawn'], ['n', 'Knight'], ['b', 'Bishop'], ['r', 'Rook'], ['q', 'Queen'], ['k', 'King']].map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
        )}
        {visual.kind !== 'image' && (
          <label className="field" style={{ width: 90 }}>{visual.kind === 'glyph' ? 'Badge' : 'Text'}
            <input type="text" maxLength={3} value={visual.text ?? ''} disabled={disabled} onChange={(e) => onChange({ ...visual, text: e.target.value || null })} />
          </label>
        )}
        {visual.kind !== 'image' && (
          <label className="field" style={{ width: 70 }}>Colour
            <input type="color" value={visual.color ?? '#5b9df0'} disabled={disabled} onChange={(e) => onChange({ ...visual, color: e.target.value })}
              style={{ height: 32, padding: 2, background: 'var(--panel-2)', border: '1px solid var(--border)', borderRadius: 6 }} />
          </label>
        )}
        {visual.kind === 'image' && (
          <>
            <label className="field">Image (SVG/PNG, white or both)<input type="file" accept="image/svg+xml,image/png,image/webp" disabled={disabled} onChange={upload('image')} /></label>
            <label className="field">Optional black image<input type="file" accept="image/svg+xml,image/png,image/webp" disabled={disabled} onChange={upload('imageBlack')} /></label>
          </>
        )}
      </div>
    </div>
  )
}

function BetzaHelp() {
  return (
    <details>
      <summary className="small">Betza quick reference (Fairy-Stockfish subset)</summary>
      <div className="small muted" style={{ marginTop: 6, lineHeight: 1.7 }}>
        <div><b>Atoms</b> (leaps): W (1,0) · F (1,1) · D (2,0) · N (2,1) · A (2,2) · H (3,0) · C (3,1) · Z (3,2) · G (3,3) · K = WF</div>
        <div><b>Sliders</b>: R, B, Q, or a doubled/numbered atom: WW = R, NN = nightrider, R3 = rook up to 3 squares, N2 …</div>
        <div><b>Directions</b>: f forward · b back · l left · r right · v vertical (f+b) · s sideways (l+r); combine: fr, fl, bs, ff (narrow for N)…</div>
        <div><b>Modality</b>: m = move only · c = capture only (default both)</div>
        <div><b>Special</b>: p = cannon hop (pR, pB) · g = grasshopper (gR, gB, gQ) · n = lame leaper (nN, nA, nZ, nD)</div>
        <div><b>Examples</b>: mQcN (queen moves, knight captures) · BN (archbishop) · R3 · C · fRfBsW (never backwards) · mRcpR (cannon)</div>
        <div><b>Not supported</b> (rejected, never approximated): riders other than W/F/N lines (e.g. CC, AA), initial-move i, en passant e,
          multi-leg a, compound/bracket syntax, limited hoppers.</div>
      </div>
    </details>
  )
}
