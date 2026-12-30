import { useCallback, useEffect, useRef, useState } from 'react'
import { api, gameSocketUrl } from '../api'
import type { GameState } from '../types'

/** A server-side game kept in sync over a WebSocket (reconnects on its own). */
export function useLiveGame() {
  const [game, setGame] = useState<GameState | null>(null)
  const ws = useRef<WebSocket | null>(null)

  const disconnect = useCallback(() => {
    const s = ws.current
    ws.current = null
    s?.close()
  }, [])

  const connect = useCallback((id: string) => {
    disconnect()
    let retry = 0
    const open = () => {
      const s = new WebSocket(gameSocketUrl(id))
      ws.current = s
      s.onopen = () => { retry = 0 }
      s.onmessage = (ev) => {
        if (ws.current !== s) return
        const msg = JSON.parse(ev.data)
        if (msg.type === 'state') setGame(msg.game)
        else if (msg.type === 'eval') setGame((g) => (g && g.id === msg.id ? { ...g, eval: msg.eval, thinking: msg.thinking } : g))
      }
      s.onclose = () => {
        if (ws.current !== s) return // replaced or closed by us
        retry = Math.min(retry + 1, 6)
        setTimeout(() => { if (ws.current === s) open() }, 300 * 2 ** retry)
      }
    }
    open()
  }, [disconnect])

  useEffect(() => disconnect, [disconnect])

  const start = useCallback(async (body: Parameters<typeof api.newGame>[0]) => {
    const g = await api.newGame(body)
    setGame(g)
    connect(g.id)
    return g
  }, [connect])

  const resume = useCallback(async (id: string) => {
    const g = await api.game(id)
    setGame(g)
    connect(g.id)
    return g
  }, [connect])

  const leave = useCallback(() => { disconnect(); setGame(null) }, [disconnect])

  return { game, setGame, start, resume, leave }
}
