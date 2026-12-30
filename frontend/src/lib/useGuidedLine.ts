import { useCallback, useEffect, useState } from 'react'
import type { Color, GuidedStep } from '../types'

/** Walks the user through a fixed line: they play one side, the other side answers by itself. */
export function useGuidedLine(steps: GuidedStep[], finalFen: string, side: Color, delay = 550) {
  const [at, setAt] = useState(0)
  const [wrong, setWrong] = useState<string | null>(null)
  const [misses, setMisses] = useState(0)
  const step: GuidedStep | null = steps[at] ?? null
  const mine = !!step && (step.fen.split(' ')[1] === 'w') === (side === 'white')

  useEffect(() => {
    if (!step || mine) return
    const t = setTimeout(() => setAt((i) => i + 1), delay)
    return () => clearTimeout(t)
  }, [step, mine, delay])

  const play = useCallback((uci: string) => {
    if (!step || !mine) return
    if (uci === step.uci) { setWrong(null); setAt((i) => i + 1) }
    else if (step.alsoOk?.includes(uci)) { setWrong(null); setAt(steps.length) }
    else { setWrong(uci); setMisses((m) => m + 1) }
  }, [step, mine, steps.length])

  const restart = useCallback(() => { setAt(0); setWrong(null); setMisses(0) }, [])
  return {
    at, step, mine, wrong, misses, finished: at >= steps.length, play, restart,
    fen: step?.fen ?? finalFen, previous: at > 0 ? steps[at - 1] : null, addMiss: () => setMisses((m) => m + 1),
  }
}
