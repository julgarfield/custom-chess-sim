import { useEffect, useRef, useState } from 'react'
import { api, errorText } from '../api'
import logo from '../assets/chatgpt-logo-white.svg'
import { useChatGPT } from '../lib/useChatGPT'
import { useApp } from '../store'

export const USAGE_URL = 'https://chatgpt.com/settings/usage'

/** The sign-in button, with the states around it. */
export function ContinueWithChatGPT() {
  const { status, signIn, set } = useChatGPT()
  const { toastError } = useApp()
  if (!status) return null
  const go = (other: boolean) => signIn(other).catch(toastError)
  if (status.pending) {
    return (
      <div className="stack tight">
        <p>Finish signing in on the ChatGPT page that just opened.</p>
        <div className="row"><button className="btn" onClick={() => api.chatgptCancel().then(set).catch(toastError)}>Cancel</button></div>
      </div>
    )
  }
  return (
    <div className="stack tight">
      {status.error && <div className="banner error" role="alert">{status.error}</div>}
      <button className="btn-chatgpt" data-oai-siwc-button="" onClick={() => go(false)}><img src={logo} alt="" width={20} height={20} />Continue with ChatGPT</button>
      {status.remembered && <button className="btn ghost small" onClick={() => go(true)}>Use a different account than {status.remembered}</button>}
    </div>
  )
}

/** Shown once, after the first sign-in, wherever it happened. */
export function ChatGPTWelcome() {
  const { status, set } = useChatGPT()
  const ref = useRef<HTMLDialogElement>(null)
  const show = !!status?.signedIn && status.planAllowed && !status.welcomed
  useEffect(() => { if (show) ref.current?.showModal() }, [show])
  if (!show) return null
  const ok = () => api.chatgptUpdate({ welcomed: true }).then(set).catch(() => set({ ...status!, welcomed: true }))
  return (
    <dialog ref={ref} className="dialog" onCancel={ok} aria-labelledby="cg-title">
      <img src={logo} alt="" width={36} height={36} />
      <h2 id="cg-title">You're using your ChatGPT plan</h2>
      <p>Your talks with the coach count toward your plan's usage. You can see and limit what Tempo uses in <a href={USAGE_URL} target="_blank" rel="noreferrer">ChatGPT settings</a>.</p>
      <button className="btn primary" autoFocus onClick={ok}>Got it</button>
    </dialog>
  )
}

export function ChatGPTSettings() {
  const { status, set, signIn } = useChatGPT()
  const { toast, toastError } = useApp()
  const [models, setModels] = useState<{ models: { id: string; name: string }[]; selected: string } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const ready = !!status?.signedIn && status.planAllowed
  useEffect(() => {
    setModels(null); setProblem(null)
    if (ready) api.chatgptModels().then(setModels).catch((e) => setProblem(errorText(e)))
  }, [ready, status?.email])
  if (!status) return null
  return (
    <section className="card stack" id="coach" style={{ maxWidth: 480 }}>
      <h2>AI coach</h2>
      {!status.signedIn ? (
        <>
          <p>Talk through your games with ChatGPT, using your own ChatGPT plan. There is nothing else to pay for and no API key.</p>
          <ContinueWithChatGPT />
          <p className="small muted">Tempo sends your messages, the game or position you're asking about, and your most common mistakes and habits. It can't see your ChatGPT chats.</p>
        </>
      ) : (
        <>
          <div><b>{status.email || 'Signed in'}</b><br /><span className="muted small">{ready ? 'Using ChatGPT plan' : 'Signed in, but not allowed to use your plan'}</span></div>
          {!ready && (status.pending || status.error ? <ContinueWithChatGPT /> : <button className="btn" onClick={() => signIn().catch(toastError)}>Allow plan use</button>)}
          {problem && <div className="banner error">{problem}</div>}
          {models && (
            <label className="field">Model
              <select value={models.selected} onChange={(e) => {
                const model = e.target.value
                setModels({ ...models, selected: model })
                api.chatgptUpdate({ model }).then(set).catch(toastError)
              }}>{models.models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
            </label>
          )}
          <div className="row">
            <a className="btn" href={USAGE_URL} target="_blank" rel="noreferrer">Manage usage</a>
            <button className="btn ghost" onClick={async () => {
              try {
                const r = await api.chatgptSignOut()
                set(r)
                if (r.confirmed) toast('Signed out of ChatGPT', 'ok')
                else toast("Signed out here, but ChatGPT couldn't confirm it. You can disconnect Tempo in ChatGPT settings.")
              } catch (e) { toastError(e) }
            }}>Sign out</button>
          </div>
        </>
      )}
    </section>
  )
}
