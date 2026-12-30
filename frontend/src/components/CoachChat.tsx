import { useCallback, useEffect, useRef, useState } from 'react'
import { api, askTutor, errorText } from '../api'
import { blocks, spans } from '../lib/richText'
import { useChatGPT } from '../lib/useChatGPT'
import type { About, ChatMessage, Habit, TutorEvent } from '../types'
import { ContinueWithChatGPT, USAGE_URL } from './ChatGPT'
import { Icon } from './Icons'

export interface Starter { label: string; send?: string; draft?: string }

export function Rich({ text }: { text: string }) {
  const line = (l: string) => spans(l).map((s, i) => (s.b ? <b key={i}>{s.t}</b> : s.t))
  return <>{blocks(text).map((b, i) => (b.list ? <ul key={i}>{b.lines.map((l, k) => <li key={k}>{line(l)}</li>)}</ul> : <p key={i}>{line(b.lines[0])}</p>))}</>
}

/** A conversation with ChatGPT about whatever is on the board. */
export function CoachChat({ about, starters, placeholder = 'Ask, or explain your thinking' }: { about: About; starters: Starter[]; placeholder?: string }) {
  const { status, refresh } = useChatGPT()
  const [messages, setMessages] = useState<ChatMessage[] | null>(null)
  const [draft, setDraft] = useState('')
  const [asking, setAsking] = useState<{ question: string; text: string; step: string } | null>(null)
  const [error, setError] = useState<Extract<TutorEvent, { type: 'error' }> | null>(null)
  const [habit, setHabit] = useState<Habit | null>(null)
  const abort = useRef<AbortController | null>(null)
  const list = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const latest = useRef(about)
  latest.current = about

  // one conversation per game or position: stepping through moves keeps it
  const key = `${about.kind}:${about.id ?? ''}`
  const load = useCallback(() => api.tutorThread(latest.current).then((t) => setMessages(t.messages)), [])
  useEffect(() => {
    setMessages(null); setError(null); setHabit(null); setDraft('')
    load().catch(() => setMessages([]))
    return () => abort.current?.abort()
  }, [key, load])
  useEffect(() => { const el = list.current; if (el) el.scrollTop = el.scrollHeight }, [messages, asking?.text, asking?.step, error, habit])
  useEffect(() => {
    const el = input.current
    if (el) { el.style.height = 'auto'; el.style.height = `${Math.min(el.scrollHeight + 2, 150)}px` }
  }, [draft])

  const send = async (text: string) => {
    const question = text.trim()
    if (!question || asking) return
    setDraft(''); setError(null); setHabit(null)
    setAsking({ question, text: '', step: 'Checking the position' })
    const ctl = (abort.current = new AbortController())
    let failed: Extract<TutorEvent, { type: 'error' }> | null = null
    try {
      await askTutor(latest.current, question, (e) => {
        if (e.type === 'status') setAsking((a) => a && { ...a, step: e.text })
        else if (e.type === 'delta') setAsking((a) => a && { ...a, text: a.text + e.text })
        else if (e.type === 'done') { setHabit(e.habit); if (e.empty) failed = { type: 'error', code: 'retry', text: 'The coach had no answer. Try again.' } }
        else failed = e
      }, ctl.signal)
    } catch (e) {
      if (!ctl.signal.aborted) failed = { type: 'error', code: 'error', text: errorText(e) }
    }
    if (abort.current !== ctl) return
    if (ctl.signal.aborted) await new Promise((r) => setTimeout(r, 250)) // the server is still saving the partial answer
    const kept = await load().then(() => true, () => false)
    setAsking(null)
    if (failed) {
      setError(failed)
      if (failed.code !== 'retry' || !kept) refresh()
      setDraft((d) => d || question)
    }
  }

  if (!status || !messages) return <div className="chat" />
  if (!status.signedIn) {
    return (
      <div className="chat">
        <div className="coach">
          <div className="coach-head"><strong>Talk it through</strong></div>
          <p>Tell the coach what you were thinking and find out where it went wrong. It answers with ChatGPT, using your own ChatGPT plan, and checks every move with the engine.</p>
          <ContinueWithChatGPT />
        </div>
      </div>
    )
  }
  const empty = !messages.length && !asking
  return (
    <div className="chat">
      <div className="chat-list" ref={list} role="log" aria-label="Conversation with the coach">
        {empty && <p className="muted">Say what you were thinking, even if you're not sure. That's what helps most.</p>}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === 'user' && m.about && m.about !== messages[i - 2]?.about && <span className="msg-about">About {m.about}</span>}
            <div className="msg-body"><Rich text={m.text} /></div>
          </div>
        ))}
        {asking && (
          <>
            <div className="msg user"><div className="msg-body"><Rich text={asking.question} /></div></div>
            <div className="msg assistant"><div className="msg-body">{asking.text ? <Rich text={asking.text} /> : <p className="muted">{asking.step}…</p>}</div></div>
          </>
        )}
        {habit && <div className="habit"><b>Noted for Insights</b><p>{habit.text}</p></div>}
        {error && (
          <div className="banner error" role="alert">
            {error.code === 'limit' && <b>Usage limit reached</b>}
            <p>{error.text}</p>
            {error.code === 'limit' ? <a className="btn primary small" href={USAGE_URL} target="_blank" rel="noreferrer">Manage usage</a>
              : error.code === 'plan' ? <a className="btn small" href="/settings#coach">Open settings</a> : null}
          </div>
        )}
      </div>
      {!asking && !draft && !error && (
        <div className="chips">{starters.map((s) => (
          <button key={s.label} className="chip" onClick={() => {
            if (s.send) send(s.send)
            else { setDraft(s.draft ?? ''); requestAnimationFrame(() => { input.current?.focus(); input.current?.setSelectionRange(9999, 9999) }) }
          }}>{s.label}</button>
        ))}</div>
      )}
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(draft) }}>
        <textarea ref={input} rows={1} maxLength={4000} value={draft} placeholder={placeholder} aria-label="Message to the coach" onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(draft) } }} />
        {asking ? <button type="button" className="btn icon" aria-label="Stop" onClick={() => abort.current?.abort()}><Icon name="stop" size={18} /></button>
          : <button className="btn primary icon" aria-label="Send" disabled={!draft.trim()}><Icon name="send" size={18} /></button>}
      </form>
      <div className="chat-foot"><span>Using ChatGPT plan</span><a href={USAGE_URL} target="_blank" rel="noreferrer">Manage usage</a>
        {messages.length > 0 && !asking && <button onClick={async () => { await api.tutorClear(latest.current).catch(() => undefined); setHabit(null); load() }}>Clear chat</button>}
      </div>
    </div>
  )
}
