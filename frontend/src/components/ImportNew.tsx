import { useState } from 'react'
import { api, errorText } from '../api'
import { plural } from '../lib/format'
import type { Profile } from '../types'
import { ImportForm } from './ImportForm'

/** The homepage title with a button that fetches every game played since the last import. */
export function ImportNew({ title, profile, onDone }: { title: string; profile: Profile | null; onDone: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false)
  const [msg, setMsg] = useState<{ kind: 'error' | 'ok' | 'warn' | 'info'; text: string } | null>(null)

  const run = async () => {
    // without a username there is nothing to look up yet: the full form asks for it, and saves it
    if (!profile?.chesscom && !profile?.lichess) { setAsking(!asking); return }
    setBusy(true)
    setMsg(null)
    try {
      const r = await api.importNewGames()
      const n = r.added.length
      const parts = [n ? `Added ${plural(n, 'new game')}. ${n === 1 ? 'Its review is' : 'Reviews are'} running.` : 'No new games since your last import.']
      if (r.more) parts.push('There are more: click again to get the rest.')
      if (r.skipped.length) parts.push(`Skipped ${r.skipped.length}: ${r.skipped.slice(0, 2).join('; ')}`)
      parts.push(...r.errors)
      setMsg({ kind: r.errors.length || r.skipped.length ? 'warn' : n ? 'ok' : 'info', text: parts.join(' ') })
      if (n) await onDone()
    } catch (e) {
      setMsg({ kind: 'error', text: errorText(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className="spread hero-row">
        <h1 className="hero">{title}</h1>
        <button className="btn" onClick={run} disabled={busy || !profile}>{busy ? 'Checking for games…' : 'Import new games'}</button>
      </div>
      {msg && <div className={`banner ${msg.kind}`} role="status">{msg.text}</div>}
      {asking && <section className="card" style={{ maxWidth: 560 }}><ImportForm onDone={() => { void onDone() }} /></section>}
    </>
  )
}
