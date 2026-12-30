import { useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../store'
import type { AppVersion } from '../types'

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** Version, updating and quitting. */
export function AppSection() {
  const { toastError } = useApp()
  const [v, setV] = useState<AppVersion | null>(null)
  const [state, setState] = useState<'idle' | 'updating' | 'failed' | 'stopped'>('idle')
  useEffect(() => { api.version(true).then(setV).catch(toastError) }, [toastError])
  if (!v) return null

  const update = async () => {
    setState('updating')
    try { await api.update() } catch (e) { toastError(e); setState('idle'); return }
    let restarted = false
    for (let i = 0; i < 300; i++) { // the app restarts at the end, on the same address
      await wait(1000)
      const now = await api.version().catch(() => null)
      if (!now) restarted = true
      else if (now.version !== v.version) { location.reload(); return }
      else if (restarted) break // back with the old version: the update was undone
    }
    setState('failed')
  }
  return (
    <section className="card stack" style={{ maxWidth: 480 }}>
      <h2>App</h2>
      {state === 'stopped' ? <p>Tempo has stopped. You can close this tab.</p> : state === 'updating' ? (
        <><p>Updating to version {v.update}. This takes a minute or two, then the page reloads by itself.</p><div className="bar busy"><div /></div></>
      ) : (
        <>
          <p>Version {v.version}{v.update ? `. Version ${v.update} is available.` : ''}</p>
          {state === 'failed' && <div className="banner error">The update didn't finish. Your games are safe. Try again, or install Tempo again from <a href={v.releases} target="_blank" rel="noreferrer">GitHub</a>.</div>}
          {(v.update || v.canQuit) && (
            <div className="row">
              {v.update && (v.installed ? <button className="btn primary" onClick={update}>Update now</button>
                : <a className="btn" href={v.releases} target="_blank" rel="noreferrer">See what's new</a>)}
              {v.canQuit && <button className="btn ghost" onClick={() => api.quit().then(() => setState('stopped')).catch(toastError)}>Quit Tempo</button>}
            </div>
          )}
        </>
      )}
    </section>
  )
}
