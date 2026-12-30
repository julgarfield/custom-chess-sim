import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useApp } from '../store'
import type { Evaluation, Judgement, Position } from '../types'

export interface Branch { baseFen: string; steps: Position[]; at: number }

/**
 * Free exploration from a position: play moves, step through them, ask the engine.
 * ``branch`` is null while the user is simply looking at ``baseFen``, which is only evaluated on request.
 */
export function useExplorer(baseFen: string, evaluateBase = false) {
  const { toastError } = useApp()
  const [branch, setBranch] = useState<Branch | null>(null)
  const [pos, setPos] = useState<Position | null>(null)
  const [verdict, setVerdict] = useState<Judgement | null>(null)
  const [ev, setEv] = useState<Evaluation | null>(null)
  const token = useRef(0)

  // moving through the game leaves the side line
  useEffect(() => { setBranch(null); setVerdict(null); token.current++ }, [baseFen])

  const step = branch && branch.at > 0 ? branch.steps[branch.at - 1] : null
  const fen = step?.fen ?? branch?.baseFen ?? baseFen

  useEffect(() => {
    let on = true
    setEv(null)
    api.position(fen).then((p) => { if (on) setPos(p) }).catch(toastError)
    return () => { on = false }
  }, [fen, toastError])

  // game positions already have a score, so they are evaluated only when the best move is wanted too
  const wanted = !!branch || evaluateBase
  useEffect(() => {
    if (!wanted) return
    let on = true
    api.evaluate(fen).then((e) => { if (on) setEv(e) }).catch(toastError)
    return () => { on = false }
  }, [fen, wanted, toastError])

  const play = useCallback(async (uci: string) => {
    const t = ++token.current
    setVerdict(null)
    try {
      const next = await api.position(fen, uci)
      if (t !== token.current) return
      setBranch((b) => {
        const kept = b ? b.steps.slice(0, b.at) : []
        return { baseFen: b?.baseFen ?? fen, steps: [...kept, next], at: kept.length + 1 }
      })
      const j = await api.judge(fen, uci)
      if (t === token.current) setVerdict(j)
    } catch (e) { toastError(e) }
  }, [fen, toastError])

  /** Load an engine line so the user can step through it. */
  const load = useCallback(async (from: string, moves: string[]) => {
    const t = ++token.current
    setVerdict(null)
    try {
      const steps: Position[] = []
      let f = from
      for (const m of moves) {
        const p = await api.position(f, m)
        steps.push(p)
        f = p.fen
      }
      if (t === token.current) setBranch({ baseFen: from, steps, at: Math.min(1, steps.length) })
    } catch (e) { toastError(e) }
  }, [toastError])

  const go = useCallback((at: number) => {
    token.current++
    setVerdict(null)
    setBranch((b) => (b ? { ...b, at: Math.max(0, Math.min(b.steps.length, at)) } : b))
  }, [])
  const reset = useCallback(() => { token.current++; setBranch(null); setVerdict(null) }, [])

  const position = pos?.fen === fen ? pos : null
  return { fen, position, branch, step, verdict, evaluation: ev?.fen === fen ? ev : null, play, load, go, reset }
}
