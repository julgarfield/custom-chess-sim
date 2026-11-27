import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, ErrorBar, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { api, errorText } from '../api'
import { Board } from '../components/Board'
import { defaultEngine } from '../components/EngineSettingsForm'
import { PieceImage } from '../components/PieceImage'
import { parseFen } from '../lib/fen'
import { useApp } from '../store'
import type { Experiment, MatchSettings, VariantSpec } from '../types'

// Categorical order validated for the dark surface (dataviz validator: all checks pass).
const SERIES = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#0ca30c', '#9085e9', '#e66767']
const WIN = '#0ca30c', DRAW = '#6b7380', LOSS = '#e66767'
const AXIS = { stroke: '#4a5160', tick: { fill: '#9099a6', fontSize: 12 } }

function defaultSettings(): MatchSettings {
  return {
    games: 100, swapColors: true, randomOpeningPlies: 4, maxPlies: 300,
    engine: { ...defaultEngine(), movetimeMs: 200, nodes: 20000, hashMb: 16 }, engineB: null,
    concurrency: Math.max(1, Math.floor((navigator.hardwareConcurrency || 4) / 2)),
    adjudicateMate: true, adjudicateResign: false, adjudicateDraw: true,
    resignCp: 1500, resignMoves: 8, drawCp: 15, drawMoves: 12, drawAfterPly: 80, seed: null,
  }
}

export default function ExperimentsPage() {
  const { setup, pieces, piecesById, toast, toastError } = useApp()
  const [list, setList] = useState<Experiment[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [detail, setDetail] = useState<Experiment | null>(null)
  const [variants, setVariants] = useState<VariantSpec[]>([])
  const [source, setSource] = useState('__setup__')
  const [type, setType] = useState<'comparison' | 'match'>('comparison')
  const [name, setName] = useState('Piece comparison')
  const [replace, setReplace] = useState('bishop')
  const [candidates, setCandidates] = useState<string[]>([])
  const [baseline, setBaseline] = useState(true)
  const [settings, setSettings] = useState<MatchSettings>(defaultSettings)
  const [formError, setFormError] = useState<string[]>([])
  const [starting, setStarting] = useState(false)

  const refreshList = useCallback(() => api.experiments().then(setList).catch(toastError), [toastError])
  useEffect(() => { refreshList(); api.variants().then(setVariants).catch(toastError) }, [refreshList, toastError])

  const base: VariantSpec | undefined = source === '__setup__' ? setup : variants.find((v) => v.id === source)
  const baseBoard = useMemo(() => (base ? parseFen(base.fen, base.width, base.height).board : {}), [base])
  const whiteTypes = useMemo(() => {
    if (!base) return []
    const ids = new Set(Object.values(baseBoard).filter((c) => c === c.toUpperCase()).map((c) => base.pieces[c.toLowerCase()]))
    return pieces.filter((p) => ids.has(p.id) && !p.royal)
  }, [base, baseBoard, pieces])
  useEffect(() => { if (whiteTypes.length && !whiteTypes.some((p) => p.id === replace)) setReplace(whiteTypes[0].id) }, [whiteTypes, replace])

  // poll the selected experiment
  useEffect(() => {
    if (!selected) { setDetail(null); return }
    let stop = false
    const tick = async () => {
      try {
        const d = await api.experiment(selected, true)
        if (stop) return
        setDetail(d)
        if (d.status === 'running' || d.status === 'queued') setTimeout(tick, 2000)
        else refreshList()
      } catch (e) { if (!stop) toastError(e) }
    }
    tick()
    return () => { stop = true }
  }, [selected, refreshList, toastError])

  const start = async () => {
    if (!base) return
    setFormError([])
    setStarting(true)
    try {
      const exp = await api.startExperiment({ name, type, variant: base, replacePiece: type === 'comparison' ? replace : null,
        candidates: type === 'comparison' ? candidates : [], includeBaseline: baseline, settings })
      toast('Experiment started', 'ok')
      await refreshList()
      setSelected(exp.id)
    } catch (e: any) {
      setFormError(e?.errors?.length ? e.errors : [errorText(e)])
    } finally { setStarting(false) }
  }

  const entries = type === 'comparison' ? candidates.length + (baseline ? 1 : 0) : 1
  const perMoveMs = Math.min(settings.engine.movetimeMs, settings.engine.nodes ? settings.engine.nodes / 900 : Infinity) + 4
  const estSeconds = (settings.games * entries * 110 * perMoveMs) / 1000 / settings.concurrency
  const set = (patch: Partial<MatchSettings>) => setSettings((s) => ({ ...s, ...patch }))

  return (
    <div className="page">
      <div className="page-grid" style={{ gridTemplateColumns: '420px minmax(0, 1fr)' }}>
        <div className="stack">
          <div className="panel">
            <div className="panel-head"><h2>New experiment</h2></div>
            <div className="panel-body stack">
              <label className="field">Name<input type="text" value={name} onChange={(e) => setName(e.target.value)} /></label>
              <div className="seg">
                <button className={type === 'comparison' ? 'on' : ''} onClick={() => { setType('comparison'); if (name === 'Army match') setName('Piece comparison') }}>Piece comparison</button>
                <button className={type === 'match' ? 'on' : ''} onClick={() => { setType('match'); if (name === 'Piece comparison') setName('Army match') }}>Army vs army</button>
              </div>
              <p className="small muted" style={{ margin: 0 }}>
                {type === 'comparison'
                  ? "Replaces one of White's piece types (army A) with each candidate and plays it against Black's unchanged army (army B)."
                  : "Plays the setup as it is: White's army (A) against Black's army (B)."} Colours are swapped every other game by mirroring the position.
              </p>
              <label className="field">Starting setup
                <select value={source} onChange={(e) => setSource(e.target.value)}>
                  <option value="__setup__">Board Editor setup: {setup.name}</option>
                  {variants.map((v) => <option key={v.id!} value={v.id!}>{v.name}</option>)}
                </select>
              </label>
              {base && (
                <div style={{ width: 180 }}>
                  <Board width={base.width} height={base.height} board={baseBoard} coordinates={false}
                    renderPiece={(ch, cls) => <PieceImage piece={piecesById[base.pieces[ch.toLowerCase()]]} white={ch === ch.toUpperCase()} letter={ch} className={cls} />} />
                </div>
              )}
              {type === 'comparison' && (
                <>
                  <label className="field">Replace White's
                    <select value={replace} onChange={(e) => setReplace(e.target.value)}>
                      {whiteTypes.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                    </select>
                  </label>
                  <div>
                    <div className="small muted" style={{ marginBottom: 4 }}>with each candidate:</div>
                    <div className="row" style={{ gap: 4 }}>
                      {pieces.filter((p) => !p.royal && p.id !== replace).map((p) => {
                        const on = candidates.includes(p.id)
                        return (
                          <button key={p.id} className={`pal-item ${on ? 'on' : ''}`} style={{ width: 42, height: 42, cursor: 'pointer' }} title={`${p.name} (${p.betza})`}
                            onClick={() => setCandidates(on ? candidates.filter((c) => c !== p.id) : [...candidates, p.id])}>
                            <PieceImage piece={p} white className="piece" />
                          </button>
                        )
                      })}
                    </div>
                    <div className="small muted" style={{ marginTop: 4 }}>{candidates.map((c) => piecesById[c]?.name).join(', ') || 'none selected'}</div>
                  </div>
                  <label className="check small"><input type="checkbox" checked={baseline} onChange={(e) => setBaseline(e.target.checked)} />
                    Include the unchanged baseline (sanity check; should score ≈50%)</label>
                </>
              )}
              <div className="sep" />
              <div className="row">
                <label className="field" style={{ width: 100 }}>Games each<input type="number" min={2} max={100000} value={settings.games} onChange={(e) => set({ games: Math.max(1, +e.target.value) })} /></label>
                <label className="field" style={{ width: 110 }}>Nodes / move<input type="number" min={100} value={settings.engine.nodes ?? ''} onChange={(e) => set({ engine: { ...settings.engine, nodes: e.target.value ? +e.target.value : null } })} /></label>
                <label className="field" style={{ width: 100 }}>Max ms / move<input type="number" min={10} value={settings.engine.movetimeMs} onChange={(e) => set({ engine: { ...settings.engine, movetimeMs: Math.max(10, +e.target.value) } })} /></label>
                <label className="field" style={{ width: 80 }}>Parallel<input type="number" min={1} max={64} value={settings.concurrency} onChange={(e) => set({ concurrency: Math.max(1, +e.target.value) })} /></label>
              </div>
              <div className="row">
                <label className="check small"><input type="checkbox" checked={settings.swapColors} onChange={(e) => set({ swapColors: e.target.checked })} />Swap colours</label>
                <label className="field" style={{ width: 110 }}>Random opening plies<input type="number" min={0} max={20} value={settings.randomOpeningPlies} onChange={(e) => set({ randomOpeningPlies: Math.max(0, +e.target.value) })} /></label>
                <label className="field" style={{ width: 90 }}>Max plies<input type="number" min={10} max={2000} value={settings.maxPlies} onChange={(e) => set({ maxPlies: Math.max(10, +e.target.value) })} /></label>
              </div>
              <details>
                <summary className="small">Adjudication</summary>
                <div className="stack" style={{ gap: 6, marginTop: 6 }}>
                  <label className="check small"><input type="checkbox" checked={settings.adjudicateMate} onChange={(e) => set({ adjudicateMate: e.target.checked })} />End the game when the engine announces a forced mate</label>
                  <label className="check small"><input type="checkbox" checked={settings.adjudicateDraw} onChange={(e) => set({ adjudicateDraw: e.target.checked })} />
                    Draw after ply {settings.drawAfterPly} if |eval| ≤ {settings.drawCp} cp for {settings.drawMoves} plies</label>
                  <label className="check small"><input type="checkbox" checked={settings.adjudicateResign} onChange={(e) => set({ adjudicateResign: e.target.checked })} />
                    Resign at eval ≤ −{settings.resignCp} cp for {settings.resignMoves} moves</label>
                  {settings.adjudicateResign && <div className="banner warn small">Eval-based resignation is faster but biased: it decides games using the engine's own
                    formula-based value of the custom pieces, which is what you are trying to measure.</div>}
                </div>
              </details>
              <div className="small muted">Rough duration: {fmtDuration(estSeconds)} ({settings.games * entries} games).</div>
              {formError.length > 0 && <div className="banner error"><ul style={{ margin: 0 }}>{formError.map((e, i) => <li key={i}>{e}</li>)}</ul></div>}
              <button className="btn primary" disabled={starting || !base || (type === 'comparison' && entries === 0)} onClick={start}>{starting ? 'Validating…' : 'Start experiment'}</button>
            </div>
          </div>

          <div className="panel">
            <div className="panel-head"><h2>History</h2><button className="btn small" onClick={refreshList}>Refresh</button></div>
            <div className="panel-body" style={{ padding: 6 }}>
              {list.length === 0 && <div className="empty small">No experiments yet</div>}
              {list.map((x) => (
                <div key={x.id} className={`piece-item ${x.id === selected ? 'on' : ''}`} onClick={() => setSelected(x.id)}>
                  <div className="pi-text grow">
                    <div className="pi-name">{x.name}</div>
                    <div className="small muted">{new Date(x.createdAt * 1000).toLocaleString()} · {x.progress.done}/{x.progress.total} games</div>
                  </div>
                  <StatusBadge status={x.status} />
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="stack">
          {detail ? <ExperimentDetail exp={detail} onCancel={async () => { await api.cancelExperiment(detail.id).catch(toastError); setSelected(null); setTimeout(() => setSelected(detail.id), 50) }}
            onDelete={async () => { if (!confirm('Delete this experiment and its results?')) return; try { await api.deleteExperiment(detail.id); setSelected(null); refreshList() } catch (e) { toastError(e) } }} />
            : <div className="panel"><div className="empty">Select an experiment from the history, or start a new one.<br /><br />
              <MethodNote /></div></div>}
        </div>
      </div>
    </div>
  )
}

function StatusBadge({ status }: { status: Experiment['status'] }) {
  const cls = status === 'done' ? 'good' : status === 'error' ? 'bad' : status === 'running' || status === 'queued' ? 'accent' : ''
  return <span className={`badge ${cls}`}>{status}</span>
}

function fmtDuration(s: number): string {
  if (!isFinite(s)) return '?'
  if (s < 90) return `${Math.round(s)} s`
  if (s < 5400) return `${Math.round(s / 60)} min`
  return `${(s / 3600).toFixed(1)} h`
}

const pct = (x: number | null | undefined) => (x === null || x === undefined ? '–' : `${(x * 100).toFixed(1)}%`)
const elo = (x: number | null | undefined) => (x === null || x === undefined ? '–' : `${x > 0 ? '+' : ''}${Math.round(x)}`)

function ExperimentDetail({ exp, onCancel, onDelete }: { exp: Experiment; onCancel: () => void; onDelete: () => void }) {
  const running = exp.status === 'running' || exp.status === 'queued'
  const labels = exp.entries.map((e) => e.label)

  const eloData = exp.entries.filter((e) => e.summary.games > 0).map((e) => {
    const s = e.summary
    const v = s.elo ?? 0
    return { name: e.label, elo: Math.round(v), err: [Math.round(v - (s.eloLow ?? v - 400)), Math.round((s.eloHigh ?? v + 400) - v)], censored: s.eloCensored }
  })
  const wdlData = exp.entries.filter((e) => e.summary.games > 0).map((e) => ({
    name: e.label, Win: +(100 * (e.summary.winPct ?? 0)).toFixed(1), Draw: +(100 * (e.summary.drawPct ?? 0)).toFixed(1), Loss: +(100 * (e.summary.lossPct ?? 0)).toFixed(1),
  }))
  const running_score = useMemo(() => {
    const maxN = Math.max(0, ...exp.entries.map((e) => e.games?.length ?? 0))
    const rows: any[] = []
    const acc = exp.entries.map(() => ({ s: 0, n: 0 }))
    const ordered = exp.entries.map((e) => [...(e.games ?? [])].filter((g) => g.scoreA !== null).sort((a, b) => a.index - b.index))
    for (let i = 0; i < maxN; i++) {
      const row: any = { game: i + 1 }
      ordered.forEach((games, j) => {
        const g = games[i]
        if (g) { acc[j].s += g.scoreA!; acc[j].n += 1; row[labels[j]] = +(100 * acc[j].s / acc[j].n).toFixed(1) }
      })
      rows.push(row)
    }
    return rows
  }, [exp]) // eslint-disable-line react-hooks/exhaustive-deps

  const tooltipStyle = { background: '#23272f', border: '1px solid #323844', borderRadius: 6, color: '#e4e7eb', fontSize: 12 }

  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <div><h2>{exp.name}</h2><div className="small muted">{exp.type === 'comparison' ? 'Piece comparison' : 'Army match'} · {exp.config.settings.games} games per entry ·
            {exp.config.settings.engine.nodes ? ` ${exp.config.settings.engine.nodes} nodes/move` : ''} · max {exp.config.settings.engine.movetimeMs} ms/move</div></div>
          <div className="row">
            <StatusBadge status={exp.status} />
            {running && <button className="btn small danger" onClick={onCancel}>Cancel</button>}
            <a className="btn small" href={`/api/experiments/${exp.id}/csv?kind=summary`} download>Summary CSV</a>
            <a className="btn small" href={`/api/experiments/${exp.id}/csv?kind=games`} download>Games CSV</a>
            {!running && <button className="btn small danger" onClick={onDelete}>Delete</button>}
          </div>
        </div>
        <div className="panel-body stack">
          <div className="progress"><div style={{ width: `${(100 * exp.progress.done) / Math.max(1, exp.progress.total)}%` }} /></div>
          <div className="small muted">{exp.progress.done} / {exp.progress.total} games{exp.finishedAt && exp.startedAt ? ` · ${fmtDuration(exp.finishedAt - exp.startedAt)}` : ''}</div>
          {exp.error && <div className="banner error">{exp.error}</div>}
          <div style={{ overflowX: 'auto' }}>
            <table className="data">
              <thead><tr>
                <th>Army A uses</th><th className="num">Games</th><th className="num">W / D / L</th><th className="num">Score</th>
                <th className="num">Elo diff (95% CI)</th><th className="num">LOS</th><th className="num">As White</th><th className="num">As Black</th>
                <th className="num">Avg plies</th><th className="num">Engine value</th>
              </tr></thead>
              <tbody>
                {exp.entries.map((e, i) => {
                  const s = e.summary
                  return (
                    <tr key={i}>
                      <td><span className="dot" style={{ background: SERIES[i % SERIES.length], marginRight: 6 }} />{e.label}{e.status === 'running' && <span className="badge accent" style={{ marginLeft: 6 }}>running</span>}</td>
                      <td className="num">{s.games}</td>
                      <td className="num">{s.wins} / {s.draws} / {s.losses}</td>
                      <td className="num">{pct(s.score)}</td>
                      <td className="num">{s.eloCensored ? (s.score === 1 ? '> ' : '< ') : ''}{elo(s.elo)} <span className="muted">[{elo(s.eloLow)}, {elo(s.eloHigh)}]</span></td>
                      <td className="num">{pct(s.los)}</td>
                      <td className="num">{pct(s.asWhite?.score)}</td>
                      <td className="num">{pct(s.asBlack?.score)}</td>
                      <td className="num">{s.avgPlies?.toFixed(0) ?? '–'}</td>
                      <td className="num muted" title={e.valueEstimate?.builtin ? 'built-in value' : e.valueEstimate?.override ? 'manual override' : 'engine formula estimate'}>
                        {e.valueEstimate?.mg ? `${e.valueEstimate.mg}/${e.valueEstimate.eg}` : '–'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {exp.entries.some((e) => e.warnings.length) && exp.entries.flatMap((e) => e.warnings.map((w, i) => <div key={e.label + i} className="banner warn small">{e.label}: {w}</div>))}
        </div>
      </div>

      {eloData.length > 0 && (
        <div className="row" style={{ alignItems: 'stretch' }}>
          <div className="panel grow" style={{ minWidth: 320 }}>
            <div className="panel-head"><h2>Elo difference for army A (95% CI)</h2></div>
            <div className="panel-body chart-box">
              <ResponsiveContainer>
                <BarChart data={eloData} layout="vertical" margin={{ left: 20, right: 30 }}>
                  <CartesianGrid horizontal={false} stroke="#2a2f38" />
                  <XAxis type="number" {...AXIS} />
                  <YAxis type="category" dataKey="name" width={130} {...AXIS} />
                  <ReferenceLine x={0} stroke="#9099a6" />
                  <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(255,255,255,0.04)' }}
                    formatter={(v: any, _n, p: any) => [`${v > 0 ? '+' : ''}${v}${p.payload.censored ? ' (bound: all games won/lost)' : ''}`, 'Elo']} />
                  <Bar dataKey="elo" fill={SERIES[0]} radius={4} barSize={18} isAnimationActive={false}>
                    <ErrorBar dataKey="err" width={6} stroke="#e4e7eb" direction="x" />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="panel grow" style={{ minWidth: 320 }}>
            <div className="panel-head"><h2>Results for army A</h2></div>
            <div className="panel-body chart-box">
              <ResponsiveContainer>
                <BarChart data={wdlData} layout="vertical" margin={{ left: 20, right: 20 }}>
                  <CartesianGrid horizontal={false} stroke="#2a2f38" />
                  <XAxis type="number" domain={[0, 100]} unit="%" {...AXIS} />
                  <YAxis type="category" dataKey="name" width={130} {...AXIS} />
                  <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(255,255,255,0.04)' }} formatter={(v: any) => `${v}%`} />
                  <Legend wrapperStyle={{ fontSize: 12, color: '#9099a6' }} />
                  <Bar dataKey="Win" stackId="a" fill={WIN} stroke="#1b1e24" strokeWidth={2} barSize={18} isAnimationActive={false} />
                  <Bar dataKey="Draw" stackId="a" fill={DRAW} stroke="#1b1e24" strokeWidth={2} isAnimationActive={false} />
                  <Bar dataKey="Loss" stackId="a" fill={LOSS} stroke="#1b1e24" strokeWidth={2} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      )}

      {running_score.length > 1 && (
        <div className="panel">
          <div className="panel-head"><h2>Cumulative score of army A as games accumulate</h2></div>
          <div className="panel-body chart-box">
            <ResponsiveContainer>
              <LineChart data={running_score} margin={{ left: 0, right: 20 }}>
                <CartesianGrid vertical={false} stroke="#2a2f38" />
                <XAxis dataKey="game" {...AXIS} />
                <YAxis domain={[0, 100]} unit="%" {...AXIS} />
                <ReferenceLine y={50} stroke="#6b7380" strokeDasharray="4 4" />
                <Tooltip contentStyle={tooltipStyle} formatter={(v: any) => `${v}%`} labelFormatter={(l) => `after game ${l}`} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {labels.map((l, i) => <Line key={l} dataKey={l} stroke={SERIES[i % SERIES.length]} strokeWidth={2} dot={false} isAnimationActive={false} connectNulls />)}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="panel"><div className="panel-body"><MethodNote /></div></div>

      <div className="panel">
        <details className="panel-body">
          <summary>Individual games</summary>
          <div style={{ maxHeight: 360, overflowY: 'auto', marginTop: 8 }}>
            <table className="data">
              <thead><tr><th>Entry</th><th className="num">#</th><th>A plays</th><th>Result</th><th className="num">Plies</th><th>Termination</th><th>Random opening</th></tr></thead>
              <tbody>
                {exp.entries.flatMap((e) => (e.games ?? []).map((g) => (
                  <tr key={e.label + g.index}>
                    <td>{e.label}</td><td className="num">{g.index + 1}</td><td>{g.aColor}</td>
                    <td>{g.result} {g.scoreA === 1 ? <span className="badge good">A won</span> : g.scoreA === 0 ? <span className="badge bad">A lost</span> : g.scoreA === 0.5 ? <span className="badge">draw</span> : null}</td>
                    <td className="num">{g.plies}</td><td>{g.reason}</td><td className="mono small">{g.opening.join(' ')}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>
        </details>
      </div>
    </>
  )
}

function MethodNote() {
  return (
    <div className="small muted" style={{ textAlign: 'left', lineHeight: 1.6 }}>
      <strong style={{ color: 'var(--text)' }}>How strength is estimated.</strong> Each entry is a match between army A (White's setup,
      with the candidate piece) and army B (Black's setup), played by the same engine at the same fixed node budget. Every other game
      uses the colour-mirrored position (White still moves first), so army A moves first in half the games, and a few random opening
      plies diversify the games. The score <em>s</em> of army A is converted to an Elo difference, −400·log₁₀(1/s − 1), with a 95%
      confidence interval from the per-game score variance; LOS is the likelihood that army A is genuinely stronger.
      A piece whose entry scores higher than the baseline is stronger <em>in that role, in that position</em>.
      <br /><strong style={{ color: 'var(--text)' }}>Limitations.</strong> Results reflect engine play at low node counts, not human play, and
      the engine's play with a custom piece depends on its formula-based value estimate (which ignores range limits and other
      subtleties; set a manual value in the Piece Lab if needed). Elo differences are not material values: as a rough guide one
      pawn ≈ 100–200 Elo at fast engine settings, but this varies. Small samples have wide intervals; a few hundred games per entry
      are needed to resolve differences under ~50 Elo. Draw and mate adjudication shorten games; eval-based resignation (off by default) would bias results.
    </div>
  )
}
