import { useEffect, useState } from 'react'
import { api, errorText } from '../api'
import { plural } from '../lib/format'
import type { Color } from '../types'

type Source = 'chesscom' | 'lichess' | 'pgn'

export function ImportForm({ onDone }: { onDone: (firstId: string, added: number) => void }) {
  const [source, setSource] = useState<Source>('chesscom')
  const [names, setNames] = useState({ chesscom: '', lichess: '' })
  const [count, setCount] = useState(10)
  const [pgn, setPgn] = useState('')
  const [color, setColor] = useState<'' | Color>('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ kind: 'error' | 'ok' | 'warn'; text: string } | null>(null)

  useEffect(() => { api.profile().then((p) => setNames({ chesscom: p.chesscom, lichess: p.lichess })).catch(() => { /* optional */ }) }, [])

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setMsg(null)
    try {
      const r = await api.importGames(source === 'pgn' ? { source, pgn, color: color || null } : { source, username: names[source], count })
      const parts = [r.added.length ? `Added ${plural(r.added.length, 'game')}. Reviews are running.` : 'Nothing new to add.']
      if (r.duplicates) parts.push(`${plural(r.duplicates, 'game was', 'games were')} already here.`)
      if (r.skipped.length) parts.push(`Skipped ${r.skipped.length}: ${r.skipped.slice(0, 2).join('; ')}`)
      setMsg({ kind: r.skipped.length ? 'warn' : 'ok', text: parts.join(' ') })
      setPgn('')
      onDone(r.first, r.added.length)
    } catch (err) {
      setMsg({ kind: 'error', text: errorText(err) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="stack" onSubmit={submit}>
      <div className="seg">
        {([['chesscom', 'chess.com'], ['lichess', 'Lichess'], ['pgn', 'Paste PGN']] as [Source, string][]).map(([s, l]) => (
          <button type="button" key={s} className={source === s ? 'on' : ''} aria-pressed={source === s} onClick={() => { setSource(s); setMsg(null) }}>{l}</button>
        ))}
      </div>
      {source !== 'pgn' ? (
        <div className="row nowrap">
          <label className="field grow">Username
            <input type="text" value={names[source]} autoComplete="off" spellCheck={false} onChange={(e) => setNames({ ...names, [source]: e.target.value })} />
          </label>
          <label className="field">Games
            <select value={count} onChange={(e) => setCount(+e.target.value)}>{[5, 10, 20, 50, 100].map((n) => <option key={n} value={n}>Last {n}</option>)}</select>
          </label>
        </div>
      ) : (
        <>
          <label className="field">PGN (one game or many)
            <textarea rows={6} value={pgn} onChange={(e) => setPgn(e.target.value)} />
          </label>
          <div className="row">
            <label className="field">You played
              <select value={color} onChange={(e) => setColor(e.target.value as '' | Color)}>
                <option value="">Match by my name</option><option value="white">White</option><option value="black">Black</option>
              </select>
            </label>
            <label className="field">Or open a file
              <input type="file" accept=".pgn,text/plain" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setPgn(await f.text()) }} />
            </label>
          </div>
        </>
      )}
      {msg && <div className={`banner ${msg.kind}`}>{msg.text}</div>}
      <button className="btn primary" disabled={busy || (source === 'pgn' ? !pgn.trim() : !names[source].trim())}>
        {busy ? 'Importing…' : 'Import and review'}
      </button>
      {source !== 'pgn' && <p className="small muted" style={{ margin: 0 }}>Reads public games only. No password needed.</p>}
    </form>
  )
}
