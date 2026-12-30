import { useEffect, useState } from 'react'
import { api } from '../api'
import { AppSection } from '../components/AppVersion'
import { ChatGPTSettings } from '../components/ChatGPT'
import { useApp } from '../store'
import type { Profile } from '../types'

export default function SettingsPage() {
  const { toast, toastError, health } = useApp()
  const [p, setP] = useState<Profile | null>(null)
  useEffect(() => { api.profile().then(setP).catch(toastError) }, [toastError])
  if (!p) return <div className="page narrow" />
  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    try { setP(await api.saveProfile(p)); toast('Settings saved', 'ok') } catch (err) { toastError(err) }
  }
  return (
    <div className="page narrow">
      <h1 className="page-title">Settings</h1>
      <form className="card stack" style={{ maxWidth: 480 }} onSubmit={save}>
        <label className="field">Your name<input type="text" maxLength={40} value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></label>
        <label className="field">chess.com username<input type="text" value={p.chesscom} onChange={(e) => setP({ ...p, chesscom: e.target.value })} /></label>
        <label className="field">Lichess username<input type="text" value={p.lichess} onChange={(e) => setP({ ...p, lichess: e.target.value })} /></label>
        <p className="small muted" style={{ margin: 0 }}>These names tell the app which side you played in imported games.</p>
        <label className="field" style={{ width: 180 }}>Positions per day
          <input type="number" min={1} max={200} value={p.dailyGoal} onChange={(e) => setP({ ...p, dailyGoal: Math.max(1, Math.min(200, +e.target.value || 1)) })} /></label>
        <button className="btn primary">Save</button>
      </form>
      <ChatGPTSettings />
      <AppSection />
      <p className="small muted">Engine: {health?.engine?.ok ? health.engine.name : 'not available'}. Your games and training are in {health?.dataDir ?? 'the data folder'}.</p>
    </div>
  )
}
