import { useCallback, useEffect, useSyncExternalStore } from 'react'
import { api } from '../api'
import type { ChatGPTStatus } from '../types'

/* One shared copy of the account status, so signing in anywhere updates every page. */
let status: ChatGPTStatus | null = null
let timer: ReturnType<typeof setTimeout> | null = null
const listeners = new Set<() => void>()

function set(s: ChatGPTStatus) {
  status = s
  listeners.forEach((l) => l())
  if (timer) clearTimeout(timer)
  timer = s.pending ? setTimeout(refresh, 1200) : null
}
async function refresh() {
  try { set(await api.chatgpt()) } catch { if (status?.pending) timer = setTimeout(refresh, 3000) }
}

export function useChatGPT() {
  const s = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l) }, () => status)
  useEffect(() => { refresh() }, [])
  const signIn = useCallback(async (otherAccount = false) => {
    const tab = window.open('about:blank') // opened right away, or the browser would block it
    try {
      const { url } = await api.chatgptSignIn(location.pathname + location.search, otherAccount)
      if (tab) { tab.opener = null; tab.location.href = url } else { location.href = url }
      await refresh()
    } catch (e) { tab?.close(); throw e }
  }, [])
  return { status: s, set, refresh, signIn }
}
