import { useEffect, useSyncExternalStore } from 'react'
import { api, askTutor, errorText } from '../api'
import { useChatGPT } from '../lib/useChatGPT'
import type { About, TutorEvent } from '../types'
import { ContinueWithChatGPT, USAGE_URL } from './ChatGPT'
import { Rich } from './CoachChat'
import { Icon } from './Icons'

interface Answer { text: string; step: string; busy: boolean; error: Extract<TutorEvent, { type: 'error' }> | null }

/* Answers live outside the component, so one keeps arriving while the user looks at other moves. */
const answers = new Map<string, Answer>()
const listeners = new Set<() => void>()
const put = (key: string, a: Answer | null) => { if (a) answers.set(key, a); else answers.delete(key); listeners.forEach((l) => l()) }

async function explain(key: string, about: About, question: string, again: boolean) {
  if (answers.get(key)?.busy) return
  let a: Answer = { text: '', step: 'Checking the position', busy: true, error: null }
  const set = (c: Partial<Answer>) => put(key, (a = { ...a, ...c }))
  set({})
  try {
    if (!again && !about.line) { // asked on an earlier visit: show that answer instead of using the plan again
      const { messages } = await api.tutorThread(about)
      const i = messages.map((m) => m.role === 'user' && m.text === question).lastIndexOf(true)
      if (i >= 0 && messages[i + 1]?.role === 'assistant') return set({ text: messages[i + 1].text, busy: false })
    }
    await askTutor(about, question, (e) => {
      if (e.type === 'status') set({ step: e.text })
      else if (e.type === 'delta') set({ text: a.text + e.text })
      else if (e.type === 'error') set({ error: e })
      else if (e.empty) set({ error: { type: 'error', code: 'retry', text: 'The coach had no answer. Try again.' } })
    }, new AbortController().signal)
  } catch (e) { set({ error: { type: 'error', code: 'error', text: errorText(e) } }) }
  set({ busy: false })
}

/** One button that has the coach explain the move on the board, right where the user is. */
export function CoachExplain({ about, question, onReply }: { about: About; question: string; onReply: () => void }) {
  const { status, refresh } = useChatGPT()
  const key = JSON.stringify([about, question])
  const a = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l) }, () => answers.get(key))
  const code = a?.error?.code
  useEffect(() => { if (code === 'signin' || code === 'plan') refresh() }, [code, refresh])
  // signing in from here answers the question that was asked
  const waiting = a?.step === 'signin'
  const signedIn = !!status?.signedIn
  useEffect(() => { if (waiting && signedIn) explain(key, about, question, false) }, [waiting, signedIn]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!status) return null
  if (!a) {
    return (
      <button className="btn" onClick={() => (signedIn ? explain(key, about, question, false) : put(key, { text: '', step: 'signin', busy: false, error: null }))}>
        <Icon name="chat" size={17} /> Explain with coach
      </button>
    )
  }
  if (!signedIn && !a.text) {
    return <div className="coach"><p>The coach answers with ChatGPT, using your own ChatGPT plan.</p><ContinueWithChatGPT /></div>
  }
  return (
    <div className="coach explain" aria-live="polite" aria-busy={a.busy}>
      <div className="explain-text">{a.text ? <Rich text={a.text} /> : !a.error && <p className="muted">{a.step}…</p>}</div>
      {a.error && <div className="banner error" role="alert">{a.error.text}</div>}
      {!a.busy && (
        <div className="row">
          {a.text && !a.error && <button className="btn small" onClick={onReply}>Reply</button>}
          {code === 'limit' ? <a className="btn small" href={USAGE_URL} target="_blank" rel="noreferrer">Manage usage</a>
            : code === 'plan' ? <a className="btn small" href="/settings#coach">Open settings</a>
              : <button className="btn ghost small" onClick={() => explain(key, about, question, true)}>{a.error ? 'Try again' : 'Explain again'}</button>}
          <button className="btn ghost small" onClick={() => put(key, null)}>Hide</button>
        </div>
      )}
    </div>
  )
}
