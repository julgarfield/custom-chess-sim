import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { useApp } from '../store'
import type { GameSummary } from '../types'

/** The game list, refreshed while reviews are running. */
export function useLibrary() {
  const { toastError } = useApp()
  const [games, setGames] = useState<GameSummary[] | null>(null)
  const reload = useCallback(() => api.library().then(setGames), [])
  useEffect(() => { reload().catch(toastError) }, [reload, toastError])
  const busy = !!games?.some((g) => g.analysisState === 'queued' || g.analysisState === 'running')
  useEffect(() => {
    if (!busy) return
    const t = setInterval(() => { reload().catch(() => { /* keep trying */ }) }, 1500)
    return () => clearInterval(t)
  }, [busy, reload])
  return { games, reload, busy }
}
